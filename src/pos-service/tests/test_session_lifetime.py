"""Owners and managers are signed out after 12 idle hours; counter staff keep the 30 days (a shared till stays signed in)."""
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("ENV", "development")

from app.core.config import settings  # noqa: E402
from app.models.core import Role  # noqa: E402
from app.services import tokens  # noqa: E402


def _user(role):
    return SimpleNamespace(id="00000000-0000-0000-0000-000000000001", restaurant_id="00000000-0000-0000-0000-000000000002", role=role)


def _issue(role):
    db = MagicMock()
    rt, _ = tokens.issue_pair(db, _user(role), "test", family_id="00000000-0000-0000-0000-000000000003")
    return rt.expires_at - datetime.now(timezone.utc)


def test_owner_and_manager_sessions_expire_after_the_admin_hours():
    for role in (Role.owner, Role.manager):
        left = _issue(role)
        assert timedelta(hours=settings.refresh_token_admin_hours) - timedelta(minutes=1) < left <= timedelta(hours=settings.refresh_token_admin_hours)


def test_counter_staff_keep_the_long_session():
    for role in (Role.cashier, Role.waiter, Role.kitchen):
        left = _issue(role)
        assert timedelta(days=settings.refresh_token_days) - timedelta(minutes=1) < left <= timedelta(days=settings.refresh_token_days)


def test_admin_hours_default_is_twelve_and_zero_turns_it_off(monkeypatch):
    assert settings.refresh_token_admin_hours == 12
    monkeypatch.setattr(settings, "refresh_token_admin_hours", 0)
    assert _issue(Role.owner) > timedelta(days=29)


def test_the_role_may_be_a_plain_string_too():
    assert tokens.refresh_lifetime(SimpleNamespace(role="owner")) == timedelta(hours=12)
    assert tokens.refresh_lifetime(SimpleNamespace(role="waiter")) == timedelta(days=settings.refresh_token_days)
