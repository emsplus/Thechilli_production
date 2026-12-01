"""Customer self-ordering via table QR (docs/TABLE_QR_ORDERING.md). Needs a migrated Postgres (DATABASE_URL); skipped
when none answers. Runs the real API with TestClient, like tests/test_leave.py."""
import os
import uuid

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text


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
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    owner_email = f"qrorder-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "QR Order Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    cat = c.post("/api/v1/menu/categories", headers=owner_h, json={"name": "Mains", "sort_order": 0}).json()
    item = c.post("/api/v1/menu/items", headers=owner_h, json={"category_id": cat["id"], "name": "Thali", "price": "199.00", "variants": []}).json()
    table = c.post("/api/v1/tables", headers=owner_h, json={"label": "T1", "seats": 4, "area": "indoor"}).json()
    return c, owner_h, item, table


def _menu_token(c, owner_h, table_id: str) -> str:
    overview = c.get("/api/v1/table-qr", headers=owner_h).json()
    row = next(t for t in overview["tables"] if t["table_id"] == table_id)
    return row["menu_url"].rsplit("/m/", 1)[1]


def _enable_ordering(c, owner_h) -> None:
    r = c.put("/api/v1/table-qr/settings", headers=owner_h, json={"ordering_enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["ordering_enabled"] is True


def test_public_menu_carries_item_ids_and_ordering_flag(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    body = c.get(f"/api/v1/table-qr/public/menu/{tok}").json()
    assert body["ordering_enabled"] is True
    assert body["items"][0]["id"] == item["id"]


def test_ordering_is_off_by_default(shop):
    c, owner_h, item, table = shop
    tok = _menu_token(c, owner_h, table["id"])
    body = c.get(f"/api/v1/table-qr/public/menu/{tok}").json()
    assert body["ordering_enabled"] is False
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"lines": [{"item_id": item["id"], "quantity": 1}]})
    assert r.status_code == 404


def test_guest_can_place_an_order_that_reaches_the_kitchen(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json={
        "guest_name": "Rahul", "guest_phone": "9876543210", "lines": [{"item_id": item["id"], "quantity": 2}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"ok": True, "table": "T1", "items": 1}

    orders = c.get("/api/v1/orders", headers=owner_h).json()
    assert len(orders) == 1
    order = orders[0]
    assert order["table_id"] == table["id"]
    assert order["status"] == "sent_to_kitchen"  # KOT sent in the same step, no separate send
    assert order["lines"][0]["quantity"] == 2

    customers = c.get("/api/v1/customers?q=9876543210", headers=owner_h).json()
    assert any(cu["phone"] == "+919876543210" and cu["name"] == "Rahul" for cu in customers)


def test_without_a_phone_the_name_lands_in_the_order_note_not_crm(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"guest_name": "Priya", "lines": [{"item_id": item["id"], "quantity": 1}]})
    assert r.status_code == 201, r.text
    orders = c.get("/api/v1/orders", headers=owner_h).json()
    assert "Priya" in (orders[0]["note"] or "")


def test_the_general_restaurant_wide_qr_never_offers_ordering(shop):
    c, owner_h, item, _table = shop
    _enable_ordering(c, owner_h)
    overview = c.get("/api/v1/table-qr", headers=owner_h).json()
    gen_tok = overview["general"]["menu_url"].rsplit("/m/", 1)[1]
    body = c.get(f"/api/v1/table-qr/public/menu/{gen_tok}").json()
    assert body["ordering_enabled"] is False
    r = c.post(f"/api/v1/table-qr/public/order/{gen_tok}", json={"lines": [{"item_id": item["id"], "quantity": 1}]})
    assert r.status_code == 404


def test_an_item_from_nowhere_is_refused_not_silently_dropped(shop):
    c, owner_h, _item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"lines": [{"item_id": str(uuid.uuid4()), "quantity": 1}]})
    assert r.status_code == 404


def test_order_flood_from_one_table_is_throttled(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "table_qr_order_per_table_per_hour", 2)
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    body = {"lines": [{"item_id": item["id"], "quantity": 1}]}
    for _ in range(2):
        assert c.post(f"/api/v1/table-qr/public/order/{tok}", json=body).status_code == 201
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json=body)
    assert r.status_code == 429
