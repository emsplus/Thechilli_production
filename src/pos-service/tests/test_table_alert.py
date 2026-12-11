"""Manage > Restaurant: the table timing limit (restaurants.table_alert_minutes)."""
import os
import uuid

import pytest

os.environ.setdefault("ENV", "development")
from fastapi.testclient import TestClient
from sqlalchemy import text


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
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Table Alert Cafe", "country": "IN",
               "owner_email": f"t-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    return c, {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_default_is_60_and_the_owner_can_change_it(shop):
    c, h = shop
    r = c.get("/api/v1/restaurant", headers=h).json()
    assert r["table_alert_minutes"] == 60
    assert c.get("/api/v1/auth/me", headers=h).json()["order_rules"]["table_alert_minutes"] == 60
    put = c.put("/api/v1/restaurant", headers=h, json={"name": r["name"], "trn": r["trn"], "address": r["address"], "table_alert_minutes": 90})
    assert put.status_code == 200, put.text
    assert c.get("/api/v1/restaurant", headers=h).json()["table_alert_minutes"] == 90
    assert c.get("/api/v1/auth/me", headers=h).json()["order_rules"]["table_alert_minutes"] == 90
    for bad in (5, 481):
        assert c.put("/api/v1/restaurant", headers=h, json={"name": r["name"], "trn": r["trn"], "address": r["address"], "table_alert_minutes": bad}).status_code == 422


def test_default_counter_design_is_modern_and_the_owner_can_set_it(shop):
    c, h = shop
    r = c.get("/api/v1/restaurant", headers=h).json()
    assert r["pos_design"] == "modern"
    base = {"name": r["name"], "trn": r["trn"], "address": r["address"]}
    assert c.put("/api/v1/restaurant", headers=h, json={**base, "pos_design": "traditional"}).status_code == 200
    assert c.get("/api/v1/restaurant", headers=h).json()["pos_design"] == "traditional"
    assert c.put("/api/v1/restaurant", headers=h, json={**base, "pos_design": "fancy"}).status_code == 422
    assert c.put("/api/v1/restaurant", headers=h, json=base).status_code == 200  # omitted = unchanged
    assert c.get("/api/v1/restaurant", headers=h).json()["pos_design"] == "traditional"
