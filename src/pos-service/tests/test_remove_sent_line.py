"""A line the kitchen already has can be removed (no reason asked): it leaves the order and its KOT ticket."""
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
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "KOT Remove Cafe", "country": "IN",
               "owner_email": f"k-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cat = c.post("/api/v1/menu/categories", headers=h, json={"name": "Mains", "sort_order": 0}).json()
    items = [c.post("/api/v1/menu/items", headers=h, json={"category_id": cat["id"], "name": n, "price": "100.00", "variants": []}).json()
             for n in ("Dal", "Roti", "Rice")]
    return c, h, items


def _order(c, h, items, n):
    return c.post("/api/v1/orders", headers=h, json={"client_uuid": str(uuid.uuid4()), "order_type": "takeaway",
                  "lines": [{"item_id": i["id"], "quantity": 1} for i in items[:n]]}).json()


def test_sent_line_leaves_order_and_ticket_and_later_kot_still_lines_up(shop):
    c, h, items = shop
    o = _order(c, h, items, 3)
    assert c.post(f"/api/v1/orders/{o['id']}/kot", headers=h).status_code in (200, 201)
    mid = o["lines"][1]["id"]  # Roti, already on the ticket
    r = c.delete(f"/api/v1/orders/{o['id']}/lines/{mid}", headers=h)
    assert r.status_code == 200, r.text
    assert [l["item_name"] for l in r.json()["lines"]] == ["Dal", "Rice"]
    # nothing new to send: the remaining two are still on the ticket (the counts stayed in step)
    assert c.post(f"/api/v1/orders/{o['id']}/kot", headers=h).status_code == 409
    # a new dish after the removal makes a ticket with just that dish
    extra = c.post(f"/api/v1/orders/{o['id']}/lines", headers=h, json={"batch_uuid": str(uuid.uuid4()), "lines": [{"item_id": items[1]["id"], "quantity": 2}]})
    assert extra.status_code in (200, 201), extra.text
    k = c.post(f"/api/v1/orders/{o['id']}/kot", headers=h)
    assert k.status_code in (200, 201), k.text
    assert [e["item"] for e in k.json()["payload"]] == ["Roti"]


def test_removing_the_only_item_after_the_kot_cancels_the_order(shop):
    c, h, items = shop
    o = _order(c, h, items, 1)
    assert c.post(f"/api/v1/orders/{o['id']}/kot", headers=h).status_code == 201
    r = c.delete(f"/api/v1/orders/{o['id']}/lines/{o['lines'][0]['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"
    assert all(k["status"] == "cancelled" for k in c.get("/api/v1/kot", headers=h).json() if k["order_id"] == o["id"])
    assert c.delete(f"/api/v1/orders/{o['id']}/lines/{o['lines'][0]['id']}", headers=h).status_code == 409  # a cancelled order cannot change
