"""Manage > Order history: the owner deletes paid sales by payment method and dates; reports fall, other methods stay."""
import os
import uuid
from datetime import date, timedelta

import pytest

os.environ.setdefault("ENV", "development")
from fastapi.testclient import TestClient
from sqlalchemy import text

PW = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"


@pytest.fixture()
def shop(monkeypatch):
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    from app.core.config import settings
    from app.main import app
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    c = TestClient(app)
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "History Cafe", "country": "IN",
               "owner_email": f"h-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": PW})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cat = c.post("/api/v1/menu/categories", headers=h, json={"name": "Mains", "sort_order": 0}).json()
    item = c.post("/api/v1/menu/items", headers=h, json={"category_id": cat["id"], "name": "Thali", "price": "100.00", "variants": []}).json()
    return c, h, item


def _sell(c, h, item, *methods):
    """One takeaway order of one Thali per method; each method pays an equal part (two methods = a split bill)."""
    o = c.post("/api/v1/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway",
               "lines": [{"item_id": item["id"], "quantity": 1}]}).json()
    b = c.post(f"/api/v1/orders/{o['id']}/bill", headers=h).json()
    total = float(b["total"])
    for i, m in enumerate(methods):
        amt = round(total / len(methods), 2) if i < len(methods) - 1 else round(total - round(total / len(methods), 2) * (len(methods) - 1), 2)
        r = c.post(f"/api/v1/bills/{b['id']}/payments", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": m, "amount": f"{amt:.2f}"})
        assert r.status_code == 201, r.text
    return o["id"]


def _range():
    return {"from_date": (date.today() - timedelta(days=2)).isoformat(), "to_date": (date.today() + timedelta(days=1)).isoformat()}


def test_only_the_chosen_method_goes_and_split_bills_stay(shop):
    c, h, item = shop
    cash, upi, split = _sell(c, h, item, "cash"), _sell(c, h, item, "upi"), _sell(c, h, item, "cash", "upi")
    pv = c.post("/api/v1/restaurant/order-history/preview", headers=h, json={**_range(), "methods": ["upi"]}).json()
    assert pv["orders"] == 1 and pv["mixed_skipped"] == 1 and pv["in_closed_z"] == 0
    # wrong password: nothing happens
    bad = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["upi"], "password": "nope"})
    assert bad.status_code == 403
    assert c.get("/api/v1/orders", headers=h).status_code == 200
    ok = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["upi"], "password": PW})
    assert ok.status_code == 200, ok.text
    assert ok.json()["deleted_orders"] == 1
    left = {o["id"] for o in c.get("/api/v1/orders", headers=h).json()}
    assert upi not in left and cash in left and split in left
    # nothing left to delete for UPI-only; cash + split remain and a cash-only delete takes just the cash one
    assert c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["upi"], "password": PW}).status_code == 404
    d = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["cash"], "password": PW})
    assert d.status_code == 200 and d.json()["deleted_orders"] == 1
    left = {o["id"] for o in c.get("/api/v1/orders", headers=h).json()}
    assert left == {split}
    # both methods chosen: the split bill goes too
    e = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["cash", "upi"], "password": PW})
    assert e.status_code == 200 and e.json()["deleted_orders"] == 1
    assert c.get("/api/v1/orders", headers=h).json() == []


def _month_gross(c, h):
    rng = {"from": _range()["from_date"], "to": _range()["to_date"], "group_by": "month"}
    r = c.get("/api/v1/reports/sales-summary", params=rng, headers=h)
    assert r.status_code == 200, r.text
    return sum(float(x["gross_total"]) for x in r.json()["periods"])


def test_monthly_sales_fall_with_the_delete(shop):
    c, h, item = shop
    _sell(c, h, item, "cash"), _sell(c, h, item, "upi")
    assert _month_gross(c, h) == 200.0
    c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["upi"], "password": PW})
    assert _month_gross(c, h) == 100.0
    c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["cash"], "password": PW})
    assert _month_gross(c, h) == 0.0


def test_closed_z_days_need_the_extra_tick(shop):
    c, h, item = shop
    _sell(c, h, item, "cash")
    z = c.post("/api/v1/reports/z-report", headers=h, json={"idempotency_key": str(uuid.uuid4())})
    if z.status_code != 201:
        pytest.skip(f"cannot close a day here: {z.status_code} {z.text[:120]}")
    body = {**_range(), "methods": ["cash"], "password": PW}
    assert c.post("/api/v1/restaurant/order-history/preview", headers=h, json=body).json()["in_closed_z"] == 1
    refused = c.post("/api/v1/restaurant/order-history/delete", headers=h, json=body)
    assert refused.status_code == 409 and c.get("/api/v1/orders", headers=h).json() != []
    done = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**body, "include_closed_days": True})
    assert done.status_code == 200 and c.get("/api/v1/orders", headers=h).json() == []
    assert c.get("/api/v1/reports/z-reports", headers=h).json()  # the saved Z report is still there


def test_only_the_owner_and_bad_input(shop):
    c, h, item = shop
    assert c.post("/api/v1/restaurant/order-history/preview", headers=h, json={**_range(), "methods": ["gold"]}).status_code == 422
    assert c.post("/api/v1/restaurant/order-history/preview", headers=h, json={"from_date": "2026-12-05", "to_date": "2026-12-01", "methods": ["cash"]}).status_code == 422
    assert c.post("/api/v1/restaurant/order-history/preview", json={**_range(), "methods": ["cash"]}).status_code == 401


def test_the_list_shows_each_order_and_unticked_ones_stay(shop):
    c, h, item = shop
    a, b, d = _sell(c, h, item, "cash"), _sell(c, h, item, "cash"), _sell(c, h, item, "upi")
    pv = c.post("/api/v1/restaurant/order-history/preview", headers=h, json={**_range(), "methods": ["cash"]}).json()
    assert {x["order_id"] for x in pv["items"]} == {a, b}
    assert all(x["where"] and x["amount"] == "100.00" and x["methods"] == ["cash"] and x["invoice"] for x in pv["items"])
    # keep order `a` (unticked): only `b` goes; an id that is not in the choice (the UPI one) is ignored
    r = c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["cash"], "password": PW, "order_ids": [b, d]})
    assert r.status_code == 200 and r.json()["deleted_orders"] == 1 and r.json()["total"] == "100.00"
    assert {o["id"] for o in c.get("/api/v1/orders", headers=h).json()} == {a, d}
    # nothing ticked that matches: nothing is deleted
    assert c.post("/api/v1/restaurant/order-history/delete", headers=h, json={**_range(), "methods": ["cash"], "password": PW, "order_ids": [d]}).status_code == 404


def test_super_admin_grant_gates_the_feature(shop, monkeypatch):
    """Order history is a Super-Admin-granted feature (platform-core order_history): without the grant the endpoints answer 403."""
    from types import SimpleNamespace
    from app.services import entitlements
    c, h, item = shop
    body = {"from_date": str(date.today()), "to_date": str(date.today()), "methods": ["cash"]}
    granted = {"on": False}
    ent = SimpleNamespace(suspended=False, warning=None, source="x", feature_enabled=lambda code: granted["on"] if code == "order_history" else True)
    monkeypatch.setattr(entitlements, "mode", lambda: "on")
    monkeypatch.setattr(entitlements, "cache", lambda: SimpleNamespace(get=lambda rid: ent))
    r = c.post("/api/v1/restaurant/order-history/preview", headers=h, json=body)
    assert r.status_code == 403, r.text
    granted["on"] = True
    assert c.post("/api/v1/restaurant/order-history/preview", headers=h, json=body).status_code == 200


def test_a_listed_order_can_be_opened(shop):
    c, h, item = shop
    _sell(c, h, item, "upi")
    t = c.post("/api/v1/restaurant/order-history/preview", headers=h, json={"from_date": str(date.today() - timedelta(days=1)), "to_date": str(date.today() + timedelta(days=1)), "methods": ["upi"]}).json()
    assert t["orders"] == 1
    d = c.get(f"/api/v1/restaurant/order-history/{t['items'][0]['order_id']}", headers=h)
    assert d.status_code == 200, d.text
    d = d.json()
    assert d["lines"][0]["name"] == "Thali" and d["payments"][0]["method"] == "upi" and d["invoice"] == t["items"][0]["invoice"]
    assert c.get(f"/api/v1/restaurant/order-history/{uuid.uuid4()}", headers=h).status_code == 404


def test_marketplace_payment_is_a_labelled_other(shop):
    """Paid by Swiggy / Zomato: method other + a label (shown on the bill); a label on any other method is refused."""
    c, h, item = shop
    o = c.post("/api/v1/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway", "lines": [{"item_id": item["id"], "quantity": 1}]}).json()
    b = c.post(f"/api/v1/orders/{o['id']}/bill", headers=h).json()
    bad = c.post(f"/api/v1/bills/{b['id']}/payments", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "cash", "amount": b["total"], "label": "Swiggy"})
    assert bad.status_code == 422
    junk = c.post(f"/api/v1/bills/{b['id']}/payments", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "other", "amount": b["total"], "label": "Nope"})
    assert junk.status_code == 422
    ok = c.post(f"/api/v1/bills/{b['id']}/payments", headers=h, json={"idempotency_key": str(uuid.uuid4()), "method": "other", "amount": b["total"], "label": "Swiggy"})
    assert ok.status_code == 201 and ok.json()["label"] == "Swiggy" and ok.json()["method"] == "other"
    pdf = c.get(f"/api/v1/bills/{b['id']}/receipt.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
