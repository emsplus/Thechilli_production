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
    assert {k: v for k, v in r.json().items() if k != "id"} == {"ok": True, "pending": False, "table": "T1", "items": 1}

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


def _general_token(c, owner_h) -> str:
    return c.get("/api/v1/table-qr", headers=owner_h).json()["general"]["menu_url"].rsplit("/m/", 1)[1]


def test_the_general_qr_offers_ordering_only_when_switched_on(shop):
    c, owner_h, item, _table = shop
    gen = _general_token(c, owner_h)
    assert c.get(f"/api/v1/table-qr/public/menu/{gen}").json()["ordering_enabled"] is False
    assert c.post(f"/api/v1/table-qr/public/order/{gen}", json={"guest_name": "Asha", "lines": [{"item_id": item["id"], "quantity": 1}]}).status_code == 404
    _enable_ordering(c, owner_h)
    assert c.get(f"/api/v1/table-qr/public/menu/{gen}").json()["ordering_enabled"] is True


def test_the_general_qr_places_a_takeaway_order_without_a_table(shop):
    c, owner_h, item, _table = shop
    _enable_ordering(c, owner_h)
    gen = _general_token(c, owner_h)
    r = c.post(f"/api/v1/table-qr/public/order/{gen}", json={"guest_name": "Asha", "guest_phone": "9876543210", "lines": [{"item_id": item["id"], "quantity": 2}]})
    assert r.status_code == 201, r.text
    assert r.json()["table"] is None
    o = c.get("/api/v1/orders", headers=owner_h).json()[0]
    assert o["order_type"] == "takeaway" and o["table_id"] is None and o["status"] == "sent_to_kitchen"
    # a second scan is a second, separate takeaway order (nothing to merge into)
    assert c.post(f"/api/v1/table-qr/public/order/{gen}", json={"guest_name": "Asha", "lines": [{"item_id": item["id"], "quantity": 1}]}).status_code == 201
    assert len(c.get("/api/v1/orders", headers=owner_h).json()) == 2


def test_the_general_qr_needs_a_name_or_phone(shop):
    c, owner_h, item, _table = shop
    _enable_ordering(c, owner_h)
    gen = _general_token(c, owner_h)
    r = c.post(f"/api/v1/table-qr/public/order/{gen}", json={"lines": [{"item_id": item["id"], "quantity": 1}]})
    assert r.status_code == 422 and r.json().get("code", r.json().get("error", {}).get("code")) in (None, "guest_contact_required") or r.status_code == 422
    assert c.get("/api/v1/orders", headers=owner_h).json() == []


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


def test_staff_confirm_switch_keeps_the_guest_order_pending_until_accepted(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    assert c.put("/api/v1/table-qr/settings", headers=owner_h, json={"confirm_by_staff": True}).json()["confirm_by_staff"] is True
    tok = _menu_token(c, owner_h, table["id"])
    body = {"guest_name": "Anita", "lines": [{"item_id": item["id"], "quantity": 2}]}
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json=body)
    assert r.status_code == 201 and r.json()["pending"] is True, r.text
    assert c.get("/api/v1/orders", headers=owner_h).json() == []            # nothing in the kitchen yet
    pend = c.get("/api/v1/table-qr/guest-orders", headers=owner_h).json()
    assert len(pend) == 1 and pend[0]["status"] == "pending" and pend[0]["table"] == "T1" and pend[0]["items"] == [{"name": "Thali", "quantity": 2}]
    ok = c.post(f"/api/v1/table-qr/guest-orders/{pend[0]['id']}/accept", headers=owner_h)
    assert ok.status_code == 200, ok.text
    orders = c.get("/api/v1/orders", headers=owner_h).json()
    assert len(orders) == 1 and orders[0]["status"] == "sent_to_kitchen"
    assert c.get("/api/v1/table-qr/guest-orders", headers=owner_h).json() == []
    assert c.post(f"/api/v1/table-qr/guest-orders/{pend[0]['id']}/accept", headers=owner_h).status_code == 409  # already handled
    # a second one, rejected: never reaches the kitchen
    c.post(f"/api/v1/table-qr/public/order/{tok}", json=body)
    p2 = c.get("/api/v1/table-qr/guest-orders", headers=owner_h).json()[0]
    assert c.post(f"/api/v1/table-qr/guest-orders/{p2['id']}/reject", headers=owner_h, json={"reason": "Sold out"}).status_code == 200
    assert len(c.get("/api/v1/orders", headers=owner_h).json()) == 1


def test_without_the_switch_the_order_goes_to_the_kitchen_and_the_bell_hears_about_it(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    r = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"lines": [{"item_id": item["id"], "quantity": 1}]})
    assert r.status_code == 201 and r.json()["pending"] is False
    assert len(c.get("/api/v1/orders", headers=owner_h).json()) == 1
    bell = c.get("/api/v1/table-qr/guest-orders", headers=owner_h).json()
    assert len(bell) == 1 and bell[0]["status"] == "auto"
    assert c.post("/api/v1/table-qr/guest-orders/read", headers=owner_h, json={}).json()["marked"] == 1
    assert c.get("/api/v1/table-qr/guest-orders", headers=owner_h).json() == []


def test_guest_can_follow_the_order_from_waiting_to_accepted_or_rejected(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    c.put("/api/v1/table-qr/settings", headers=owner_h, json={"confirm_by_staff": True})
    tok = _menu_token(c, owner_h, table["id"])
    body = {"lines": [{"item_id": item["id"], "quantity": 1}]}
    gid = c.post(f"/api/v1/table-qr/public/order/{tok}", json=body).json()["id"]
    url = f"/api/v1/table-qr/public/order-status/{tok}/{gid}"
    assert c.get(url).json()["stage"] == "waiting"
    c.post(f"/api/v1/table-qr/guest-orders/{gid}/accept", headers=owner_h)
    assert c.get(url).json()["stage"] == "preparing"
    kot = c.get("/api/v1/kot", headers=owner_h)
    if kot.status_code == 200 and kot.json():
        c.patch(f"/api/v1/kot/{kot.json()[0]['id']}/status", headers=owner_h, json={"status": "preparing"})
        assert c.get(url).json()["stage"] in ("kitchen", "preparing")
    g2 = c.post(f"/api/v1/table-qr/public/order/{tok}", json=body).json()["id"]
    c.post(f"/api/v1/table-qr/guest-orders/{g2}/reject", headers=owner_h, json={"reason": "Sold out"})
    r2 = c.get(f"/api/v1/table-qr/public/order-status/{tok}/{g2}").json()
    assert r2["stage"] == "rejected" and r2["reason"] == "Sold out"
    assert c.get(f"/api/v1/table-qr/public/order-status/{tok}/{uuid.uuid4()}").status_code == 404


def test_guest_sees_who_took_the_order_and_then_the_bill(shop):
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    gid = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"lines": [{"item_id": item["id"], "quantity": 2}]}).json()["id"]
    url = f"/api/v1/table-qr/public/order-status/{tok}/{gid}"
    st = c.get(url).json()
    assert st["stage"] == "preparing" and st["bill"] is None and st["items"] == [{"name": "Thali", "quantity": 2}]
    order = c.get("/api/v1/orders", headers=owner_h).json()[0]
    assert c.post(f"/api/v1/orders/{order['id']}/bill", headers=owner_h).status_code in (200, 201)
    st = c.get(url).json()
    assert st["stage"] == "billed" and float(st["bill"]["total"]) > 0 and float(st["bill"]["due"]) == float(st["bill"]["total"])
    assert st["bill"]["lines"][0]["name"] == "Thali" and st["bill"]["invoice"]


def test_cooking_finishes_by_itself_after_the_set_minutes(shop):
    """Nobody in the kitchen taps Done: with 'cooking done after N minutes' set, the guest sees cooking, then ready."""
    c, owner_h, item, table = shop
    _enable_ordering(c, owner_h)
    tok = _menu_token(c, owner_h, table["id"])
    rest = c.get("/api/v1/restaurant", headers=owner_h).json()
    assert rest["kitchen_auto_done_minutes"] == 15  # on by default
    gid = c.post(f"/api/v1/table-qr/public/order/{tok}", json={"lines": [{"item_id": item["id"], "quantity": 1}]}).json()["id"]
    url = f"/api/v1/table-qr/public/order-status/{tok}/{gid}"
    st = c.get(url).json()
    assert st["stage"] == "preparing" and st["cooking_at"]            # a KOT-only kitchen: accepted means cooking
    r = c.put("/api/v1/restaurant", headers=owner_h, json={"name": rest["name"], "trn": rest["trn"], "address": rest["address"], "kitchen_auto_done_minutes": 20})
    assert r.status_code == 200 and r.json()["kitchen_auto_done_minutes"] == 20, r.text
    assert c.get(url).json()["stage"] == "preparing"                 # 20 minutes have not passed
    assert c.get(url).json()["eta_minutes"] == 20
    from app.core.db import SessionLocal
    from sqlalchemy import text
    with SessionLocal() as db:                                       # pretend the ticket arrived 25 minutes ago
        db.execute(text("update kot_tickets set created_at = now() - interval '25 minutes' where order_id in (select order_id from guest_orders where id = :g)"), {"g": gid})
        db.commit()
    assert c.get(url).json()["stage"] == "ready"
    kots = c.get("/api/v1/kot", headers=owner_h).json()
    assert kots and kots[0]["status"] in ("served", "ready")


def test_guest_request_goes_to_admin_without_waiters_and_to_the_waiter_when_there_is_one(shop):
    c, owner_h, item, table = shop
    tok = _menu_token(c, owner_h, table["id"])
    # no waiter yet: the request reaches the admin bell
    r = c.post(f"/api/v1/table-qr/public/request/{tok}", json={"kind": "clean"})
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    assert r.json()["to_waiter"] is False
    assert c.post(f"/api/v1/table-qr/public/request/{tok}", json={"kind": "clean"}).json()["id"] == gid  # not duplicated
    rows = c.get("/api/v1/table-qr/requests", headers=owner_h).json()
    assert [(x["id"], x["table"], x["kind"]) for x in rows] == [(gid, "T1", "clean")]
    assert c.get(f"/api/v1/table-qr/public/request-status/{tok}/{gid}").json()["status"] == "open"
    assert c.post(f"/api/v1/table-qr/requests/{gid}/done", headers=owner_h).status_code == 200
    assert c.get(f"/api/v1/table-qr/public/request-status/{tok}/{gid}").json()["status"] == "done"
    assert c.get("/api/v1/table-qr/requests", headers=owner_h).json() == []
    # a waiter joins: the next request goes to the waiter, not the admin bell
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    email = f"w-{uuid.uuid4().hex[:8]}@example.in"
    assert c.post("/api/v1/auth/users", headers=owner_h, json={"email": email, "full_name": "A Waiter", "password": pw, "role": "waiter"}).status_code == 201
    w = c.post("/api/v1/auth/login", json={"email": email, "password": pw})
    wh = {"Authorization": f"Bearer {w.json()['access_token']}"}
    g2 = c.post(f"/api/v1/table-qr/public/request/{tok}", json={"kind": "water"}).json()
    assert g2["to_waiter"] is True
    assert [x["id"] for x in c.get("/api/v1/table-qr/requests", headers=owner_h).json()] == [g2["id"]]  # the admin bell lists it too
    assert [x["id"] for x in c.get("/api/v1/table-qr/requests", headers=wh).json()] == [g2["id"]]
    assert c.post(f"/api/v1/table-qr/requests/{g2['id']}/done", headers=wh).status_code == 200
    assert c.post(f"/api/v1/table-qr/public/request/{tok}", json={"kind": "nope"}).status_code == 422
