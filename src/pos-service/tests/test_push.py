"""Web Push (docs/BILL_NOTIFICATIONS.md). API tests need a migrated Postgres (DATABASE_URL); skipped when none
answers -- same pattern as tests/test_leave.py. `notify_restaurant`'s delivery logic is tested standalone (no DB
needed beyond the subscription rows, which these tests create through the real API)."""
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
    owner_email = f"push-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Push Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Push Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    waiter_email = f"push-waiter-{uuid.uuid4().hex[:8]}@example.in"
    waiter_pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/users", headers=owner_h,
              json={"email": waiter_email, "full_name": "A Waiter", "password": waiter_pw, "role": "waiter"})
    assert r.status_code == 201, r.text
    r = c.post("/api/v1/auth/login", json={"email": waiter_email, "password": waiter_pw})
    assert r.status_code == 200, r.text
    waiter_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models.core import User
    db = SessionLocal()
    try:
        restaurant_id = db.scalar(select(User.restaurant_id).where(User.email == owner_email))
    finally:
        db.close()
    return c, owner_h, waiter_h, restaurant_id


def _sub(n=1):
    return {"endpoint": f"https://push.example/ep/{uuid.uuid4().hex}", "keys": {"p256dh": f"p{n}", "auth": f"a{n}"}, "user_agent": "pytest"}


def test_waiter_cannot_subscribe_only_owner_manager_can(shop):
    c, owner_h, waiter_h, _restaurant_id = shop
    assert c.get("/api/v1/push/vapid-public-key", headers=waiter_h).status_code == 403
    assert c.post("/api/v1/push/subscribe", headers=waiter_h, json=_sub()).status_code == 403
    assert c.get("/api/v1/push/vapid-public-key", headers=owner_h).status_code == 200


def test_public_key_is_empty_when_vapid_is_not_configured(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "vapid_public_key", "")
    c, owner_h, _waiter_h, _restaurant_id = shop
    assert c.get("/api/v1/push/vapid-public-key", headers=owner_h).json() == {"public_key": ""}


def test_public_key_is_returned_when_configured(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "vapid_public_key", "a-test-public-key")
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "vapid_private_key_pem", SecretStr("a-test-private-key"))
    c, owner_h, _waiter_h, _restaurant_id = shop
    assert c.get("/api/v1/push/vapid-public-key", headers=owner_h).json() == {"public_key": "a-test-public-key"}


def test_subscribe_then_unsubscribe_round_trips(shop):
    c, owner_h, _waiter_h, _restaurant_id = shop
    sub = _sub()
    assert c.post("/api/v1/push/subscribe", headers=owner_h, json=sub).status_code == 204
    # the same endpoint again is an update, not a duplicate error
    assert c.post("/api/v1/push/subscribe", headers=owner_h, json=sub).status_code == 204
    assert c.post("/api/v1/push/unsubscribe", headers=owner_h, json={"endpoint": sub["endpoint"]}).status_code == 204
    # unsubscribing something not there is a no-op, not an error
    assert c.post("/api/v1/push/unsubscribe", headers=owner_h, json={"endpoint": sub["endpoint"]}).status_code == 204


def test_notify_restaurant_sends_to_every_subscription_and_is_a_noop_without_vapid_keys(shop, monkeypatch):
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.services import push

    c, owner_h, _waiter_h, restaurant_id = shop

    # not configured: the real webpush() must never be called
    calls = []
    monkeypatch.setattr(push, "webpush", lambda **kw: calls.append(kw))
    monkeypatch.setattr(settings, "vapid_public_key", "")
    db = SessionLocal()
    try:
        push.notify_restaurant(db, restaurant_id, "Bill cut", "Table 4 · ₹500.00", {"bill_id": "x"})
        assert calls == []

        from pydantic import SecretStr
        monkeypatch.setattr(settings, "vapid_public_key", "pub")
        monkeypatch.setattr(settings, "vapid_private_key_pem", SecretStr("priv"))
        assert c.post("/api/v1/push/subscribe", headers=owner_h, json=_sub(1)).status_code == 204
        assert c.post("/api/v1/push/subscribe", headers=owner_h, json=_sub(2)).status_code == 204
        push.notify_restaurant(db, restaurant_id, "Bill cut", "Table 4 · ₹500.00", {"bill_id": "x"})
        assert len(calls) == 2
        assert all("Bill cut" in kw["data"] for kw in calls)
        assert all(kw["vapid_claims"]["sub"] == settings.vapid_subject for kw in calls)
    finally:
        db.close()


def test_a_dead_subscription_is_deleted_not_retried_forever(shop, monkeypatch):
    from types import SimpleNamespace

    from pywebpush import WebPushException

    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.services import push

    c, owner_h, _waiter_h, restaurant_id = shop

    from pydantic import SecretStr
    monkeypatch.setattr(settings, "vapid_public_key", "pub")
    monkeypatch.setattr(settings, "vapid_private_key_pem", SecretStr("priv"))
    sub = _sub()
    assert c.post("/api/v1/push/subscribe", headers=owner_h, json=sub).status_code == 204

    def _dead(**kw):
        raise WebPushException("gone", response=SimpleNamespace(status_code=410))
    monkeypatch.setattr(push, "webpush", _dead)

    db = SessionLocal()
    try:
        push.notify_restaurant(db, restaurant_id, "Bill cut", "x", {})
        from sqlalchemy import select

        from app.models.push import PushSubscription
        left = db.scalars(select(PushSubscription).where(PushSubscription.endpoint == sub["endpoint"])).all()
        assert left == []
    finally:
        db.close()
