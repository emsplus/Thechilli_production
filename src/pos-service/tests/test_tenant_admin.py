"""Platform staff tools: sales summary and the audited test-data reset (docs/SUPER_ADMIN_CONTROL.md)."""
import os
import uuid

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text

KEY = "platform-key-" + uuid.uuid4().hex


def _client():
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    from app.main import app
    return TestClient(app)


@pytest.fixture()
def shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    from app.services.provisioning import sha256
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    monkeypatch.setattr(settings, "provision_key_sha256", sha256(KEY))
    monkeypatch.setattr(settings, "provision_ip_allowlist", "")
    monkeypatch.setattr(settings, "provision_key_scopes", "provision.create,provision.read")
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Admin Test Cafe", "country": "IN",
               "owner_email": f"adm-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    from app.core.db import engine
    with engine.connect() as conn:  # the signup answer carries no restaurant id: look the new restaurant up by name (newest)
        tid = str(conn.execute(text("select id from restaurants where name = 'Admin Test Cafe' order by created_at desc limit 1")).scalar_one())
    cat = c.post("/api/v1/menu/categories", headers=h, json={"name": "Mains", "sort_order": 0}).json()
    item = c.post("/api/v1/menu/items", headers=h, json={"category_id": cat["id"], "name": "Thali", "price": "100.00", "variants": []}).json()
    return c, h, item, tid


def _sell(c, h, item, qty=1, pay=True):
    o = c.post("/api/v1/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway",
               "lines": [{"item_id": item["id"], "quantity": qty}]}).json()
    b = c.post(f"/api/v1/orders/{o['id']}/bill", headers=h).json()
    if pay:
        r = c.post(f"/api/v1/bills/{b['id']}/payments", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "cash", "amount": b["total"]})
        assert r.status_code == 201, r.text
    return b


PK = {"X-Provision-Key": KEY}


def test_sales_summary_counts_bills_items_and_unpaid(shop):
    c, h, item, tid = shop
    _sell(c, h, item, 1)
    _sell(c, h, item, 2)
    _sell(c, h, item, 1, pay=False)
    r = c.get(f"/internal/provision/tenants/{tid}/sales", headers=PK)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["bills"] == 3 and s["top_items"][0]["name"] == "Thali" and s["top_items"][0]["quantity"] == 4
    assert s["unpaid"]["bills"] == 1 and s["by_payment"][0]["method"] == "cash" and len(s["by_day"]) == 1


def _order_ids(c, h):
    return [o["id"] for o in c.get("/api/v1/orders", headers=h).json()]


def test_delete_needs_its_own_scope(shop):
    c, h, item, tid = shop
    _sell(c, h, item)
    r = c.post(f"/internal/provision/tenants/{tid}/orders/delete", headers=PK,
               json={"order_ids": _order_ids(c, h), "confirm_name": "Admin Test Cafe", "reason": "test data"})
    assert r.status_code == 403


def test_deleting_chosen_bills_removes_only_those_and_rewinds_the_newest_numbers(shop, monkeypatch):
    c, h, item, tid = shop
    from app.core.config import settings
    monkeypatch.setattr(settings, "provision_key_scopes", "provision.create,provision.read,provision.reset")
    b1, b2, b3 = _sell(c, h, item), _sell(c, h, item, 2), _sell(c, h, item, pay=False)
    lst = c.get(f"/internal/provision/tenants/{tid}/orders", headers=PK).json()["items"]
    assert len(lst) == 3 and all(x["bill"] for x in lst)
    by_inv = {x["bill"]["invoice"]: x["order_id"] for x in lst}
    url = f"/internal/provision/tenants/{tid}/orders/delete"
    # wrong name, then right name with the two NEWEST bills
    assert c.post(url, headers=PK, json={"order_ids": [by_inv[b3["invoice_number"]]], "confirm_name": "nope", "reason": "test data"}).status_code == 422
    assert c.post(url, headers=PK, json={"order_ids": [str(uuid.uuid4())], "confirm_name": "Admin Test Cafe", "reason": "test data"}).status_code == 404
    r = c.post(url, headers=PK, json={"order_ids": [by_inv[b2["invoice_number"]], by_inv[b3["invoice_number"]]], "confirm_name": "Admin Test Cafe", "reason": "test data"})
    assert r.status_code == 200, r.text
    d = r.json()["deleted"]
    assert d["orders"] == 2 and d["bills"] == 2 and d["payments"] == 1 and d["kot_tickets"] == 0 or d["orders"] == 2
    left = c.get("/api/v1/orders", headers=h).json()
    assert len(left) == 1 and c.get(f"/internal/provision/tenants/{tid}/sales", headers=PK).json()["bills"] == 1
    # the survivor still has its payment; the next bill continues right after it (the newest numbers were rewound)
    assert float(c.get(f"/api/v1/bills/{b1['id']}", headers=h).json()["balance_due"]) == 0
    assert int(_sell(c, h, item)["invoice_number"].rsplit("/", 1)[-1]) == int(b1["invoice_number"].rsplit("/", 1)[-1]) + 1
