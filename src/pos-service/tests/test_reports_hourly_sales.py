"""Hourly sales-summary (app/services/mis.py period_sales, GET /reports/sales-summary?group_by=hour): the dashboard's
"today so far" chart. Needs a migrated Postgres (DATABASE_URL); skipped when none answers. Runs the real API with
TestClient, like tests/test_leave.py, through the real order -> KOT -> bill flow (not a hand-inserted Bill row --
Bill has several other NOT NULL FKs a direct insert would need to fake)."""
import os
import uuid
from datetime import date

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
def billed_shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    owner_email = f"hourly-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Hourly Sales Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    cat = c.post("/api/v1/menu/categories", headers=owner_h, json={"name": "Mains", "sort_order": 0}).json()
    item = c.post("/api/v1/menu/items", headers=owner_h, json={"category_id": cat["id"], "name": "Thali", "price": "199.00", "variants": []}).json()
    table = c.post("/api/v1/tables", headers=owner_h, json={"label": "T1", "seats": 4, "area": "indoor"}).json()
    order = c.post("/api/v1/orders", headers=owner_h, json={
        "client_uuid": str(uuid.uuid4()), "order_type": "indoor", "table_id": table["id"],
        "lines": [{"item_id": item["id"], "quantity": 1}]}).json()
    assert c.post(f"/api/v1/orders/{order['id']}/kot", headers=owner_h).status_code == 201
    bill = c.post(f"/api/v1/orders/{order['id']}/bill", headers=owner_h, json={})
    assert bill.status_code == 201, bill.text
    return c, owner_h, bill.json()


def test_hourly_group_by_buckets_a_real_bill_into_the_current_hour(billed_shop):
    c, owner_h, bill = billed_shop
    today = date.today().isoformat()
    r = c.get(f"/api/v1/reports/sales-summary?from={today}&to={today}&group_by=hour", headers=owner_h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["group_by"] == "hour"
    assert len(body["periods"]) == 1  # one bill, one hour bucket
    period = body["periods"][0]
    assert period["period"].startswith(today) and period["period"].endswith(":00")
    assert period["bills"] == 1
    assert period["gross_total"] == bill["total"]
    assert body["totals"]["bills"] == 1


def test_hourly_and_daily_agree_on_the_same_single_bill(billed_shop):
    """Grouping by hour must not lose or double anything daily grouping already reports correctly."""
    c, owner_h, bill = billed_shop
    today = date.today().isoformat()
    hourly = c.get(f"/api/v1/reports/sales-summary?from={today}&to={today}&group_by=hour", headers=owner_h).json()
    daily = c.get(f"/api/v1/reports/sales-summary?from={today}&to={today}&group_by=day", headers=owner_h).json()
    assert hourly["totals"]["gross_total"] == daily["totals"]["gross_total"] == bill["total"]
    assert hourly["totals"]["bills"] == daily["totals"]["bills"] == 1


def test_group_by_rejects_anything_else(billed_shop):
    c, owner_h, _bill = billed_shop
    today = date.today().isoformat()
    r = c.get(f"/api/v1/reports/sales-summary?from={today}&to={today}&group_by=week", headers=owner_h)
    assert r.status_code == 422
