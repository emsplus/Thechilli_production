"""Voice ordering is its own switchable feature (voice.order), independent of Ask AI (ai.copilot). Needs a migrated Postgres
(DATABASE_URL); skipped when none answers. Real API through TestClient, like tests/test_table_qr_order.py."""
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
    c = TestClient(app)
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Voice Gate", "country": "IN",
              "owner_email": f"voicegate-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    return c, {"Authorization": f"Bearer {r.json()['access_token']}"}


def _voice(c, h):
    return c.post("/api/v1/ai/voice-order", headers=h, data={"text": "do chai"})


def test_voice_feature_is_listed_for_the_owner_and_defaults_on(shop):
    c, h = shop
    rows = {f["code"]: f for f in c.get("/api/v1/restaurant/features", headers=h).json()}
    assert rows["voice.order"]["available"] is True
    assert rows["ai.copilot"]["label"] == "Ask AI"
    assert c.get("/api/v1/auth/me", headers=h).json()["features"]["voice.order"] is True


def test_voice_order_stops_when_switched_off_and_ask_ai_is_unaffected(shop):
    c, h = shop
    assert _voice(c, h).status_code != 403
    r = c.put("/api/v1/restaurant/features", headers=h, json={"features": {"voice.order": False}})
    assert r.status_code == 200, r.text
    blocked = _voice(c, h)
    assert blocked.status_code == 403 and "feature_switched_off" in blocked.text
    commit = c.post("/api/v1/ai/voice-order/commit", headers=h, json={})
    assert commit.status_code == 403
    assert c.get("/api/v1/auth/me", headers=h).json()["features"]["voice.order"] is False
    assert c.get("/api/v1/ai/status", headers=h).status_code != 403  # Ask AI keeps working
    c.put("/api/v1/restaurant/features", headers=h, json={"features": {"voice.order": True}})
    assert _voice(c, h).status_code != 403
