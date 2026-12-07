"""Menu item favourite / POS quick-code ordering (docs/MENU_QUICK_CODES.md). Needs a migrated Postgres (DATABASE_URL);
skipped when none answers. Runs the real API with TestClient, like tests/test_leave.py."""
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
    owner_email = f"menufav-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Menu Fav Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return c, owner_h


def _category(c, owner_h, name="Starters"):
    r = c.post("/api/v1/menu/categories", headers=owner_h, json={"name": name, "sort_order": 0})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _item(c, owner_h, cat_id, name, price="100.00", favorite=False):
    r = c.post("/api/v1/menu/items", headers=owner_h, json={"category_id": cat_id, "name": name, "price": price, "variants": [], "is_favorite": favorite})
    assert r.status_code == 201, r.text
    return r.json()


def test_favorite_items_sort_before_the_rest_alphabetically_within_each_group(shop):
    c, owner_h = shop
    cat = _category(c, owner_h)
    zebra = _item(c, owner_h, cat, "Zebra Starter")
    aardvark = _item(c, owner_h, cat, "Aardvark Starter")
    fav = _item(c, owner_h, cat, "Momos", favorite=True)
    names = [i["name"] for i in c.get("/api/v1/menu/items", headers=owner_h).json()]
    assert names.index(fav["name"]) < names.index(aardvark["name"]) < names.index(zebra["name"])


def test_patch_toggles_favorite(shop):
    c, owner_h = shop
    cat = _category(c, owner_h)
    item = _item(c, owner_h, cat, "Dish")
    assert item["is_favorite"] is False
    r = c.patch(f"/api/v1/menu/items/{item['id']}", headers=owner_h, json={"is_favorite": True})
    assert r.status_code == 200 and r.json()["is_favorite"] is True
    # omitted = unchanged
    r = c.patch(f"/api/v1/menu/items/{item['id']}", headers=owner_h, json={"description": "spicy"})
    assert r.status_code == 200 and r.json()["is_favorite"] is True


def test_put_update_can_also_change_favorite(shop):
    c, owner_h = shop
    cat = _category(c, owner_h)
    item = _item(c, owner_h, cat, "Dish", favorite=True)
    r = c.put(f"/api/v1/menu/items/{item['id']}", headers=owner_h, json={"category_id": cat, "name": "Dish", "price": "100.00", "variants": [], "is_favorite": False})
    assert r.status_code == 200 and r.json()["is_favorite"] is False


def test_owner_menu_order_sets_the_pos_numbers_and_favourites_still_come_first(shop):
    """sort_order (1, 2, 3...) overrides A-Z; items without a place follow A-Z; favourites stay in front."""
    c, h = shop
    cat = _category(c, h)
    ids = {n: _item(c, h, cat, n)["id"] for n in ("Apple", "Banana", "Cherry", "Date")}
    names = lambda: [i["name"] for i in c.get("/api/v1/menu/items", headers=h).json()]
    assert names() == ["Apple", "Banana", "Cherry", "Date"]
    r = c.put("/api/v1/menu/item-order", headers=h, json={"item_ids": [ids["Date"], ids["Cherry"], ids["Banana"]]})
    assert r.status_code == 200 and r.json() == {"ordered": 3, "changed": 3}, r.text
    assert names() == ["Date", "Cherry", "Banana", "Apple"]                    # Apple has no place: after the numbered ones
    assert [i["sort_order"] for i in c.get("/api/v1/menu/items", headers=h).json()] == [1, 2, 3, None]
    assert c.patch(f"/api/v1/menu/items/{ids['Apple']}", headers=h, json={"is_favorite": True}).status_code == 200
    assert names()[0] == "Apple"                                               # a favourite is still first
    r = c.patch(f"/api/v1/menu/items/{ids['Banana']}", headers=h, json={"sort_order": 1})
    assert r.status_code == 200 and r.json()["sort_order"] == 1
    assert names()[1:3] == ["Banana", "Date"]                                  # tie on 1: A-Z decides
    assert c.patch(f"/api/v1/menu/items/{ids['Banana']}", headers=h, json={"sort_order": None}).json()["sort_order"] is None
    assert c.put("/api/v1/menu/item-order", headers=h, json={"item_ids": [str(uuid.uuid4())]}).status_code == 404
    assert c.put("/api/v1/menu/item-order", headers=h, json={"item_ids": []}).status_code == 422
