"""Staff leave (docs/LEAVES.md). Needs a migrated Postgres (DATABASE_URL); skipped when none answers. Runs the real API
with TestClient, exactly like tests/test_modifier_apply_group.py."""
import os
import uuid
from datetime import date, timedelta

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402


def _client():
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:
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
    owner_email = f"leave-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Leave Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Leave Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    waiter_email = f"leave-waiter-{uuid.uuid4().hex[:8]}@example.in"
    waiter_pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/users", headers=owner_h,
              json={"email": waiter_email, "full_name": "A Waiter", "password": waiter_pw, "role": "waiter"})
    assert r.status_code == 201, r.text
    r = c.post("/api/v1/auth/login", json={"email": waiter_email, "password": waiter_pw})
    assert r.status_code == 200, r.text
    waiter_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return c, owner_h, waiter_h


def _leave_type(c, owner_h, name="Casual", paid=True, quota=12):
    r = c.post("/api/v1/leaves/types", headers=owner_h, json={"name": name, "paid": paid, "annual_quota": quota})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_apply_approve_updates_balance_and_cancel_reverses_it(shop):
    c, owner_h, waiter_h = shop
    tid = _leave_type(c, owner_h, "Casual", True, 12)
    start = date.today() + timedelta(days=10)
    r = c.post("/api/v1/leaves/requests", headers=waiter_h,
              json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start + timedelta(days=2)), "reason": "Family function"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "pending" and req["days"] == 3

    bal = c.get("/api/v1/leaves/balance/mine", headers=waiter_h).json()
    casual = next(b for b in bal if b["leave_type_id"] == tid)
    assert casual == {"leave_type_id": tid, "leave_type_name": "Casual", "paid": True, "year": start.year, "total": 12, "used": 0, "available": 12}

    r = c.post(f"/api/v1/leaves/requests/{req['id']}/approve", headers=owner_h, json={"note": "Enjoy"})
    assert r.status_code == 200 and r.json()["status"] == "approved"

    bal = c.get("/api/v1/leaves/balance/mine", headers=waiter_h).json()
    casual = next(b for b in bal if b["leave_type_id"] == tid)
    assert (casual["used"], casual["available"]) == (3, 9)

    r = c.post(f"/api/v1/leaves/requests/{req['id']}/cancel", headers=waiter_h, json={})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    bal = c.get("/api/v1/leaves/balance/mine", headers=waiter_h).json()
    casual = next(b for b in bal if b["leave_type_id"] == tid)
    assert (casual["used"], casual["available"]) == (0, 12)  # reversed


def test_overlapping_dates_across_types_are_refused(shop):
    c, owner_h, waiter_h = shop
    casual = _leave_type(c, owner_h, "Casual")
    sick = _leave_type(c, owner_h, "Sick", True, 6)
    start = date.today() + timedelta(days=20)
    r1 = c.post("/api/v1/leaves/requests", headers=waiter_h,
               json={"leave_type_id": casual, "start_date": str(start), "end_date": str(start), "reason": "x"})
    assert r1.status_code == 201, r1.text
    r2 = c.post("/api/v1/leaves/requests", headers=waiter_h,
               json={"leave_type_id": sick, "start_date": str(start), "end_date": str(start + timedelta(days=1)), "reason": "y"})
    assert r2.status_code == 409 and r2.json()["error"]["code"] == "leave_overlap"


def test_reject_leaves_balance_untouched_and_cannot_be_decided_again(shop):
    c, owner_h, waiter_h = shop
    tid = _leave_type(c, owner_h, "Casual")
    start = date.today() + timedelta(days=40)
    req = c.post("/api/v1/leaves/requests", headers=waiter_h,
                json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start), "reason": "x"}).json()
    r = c.post(f"/api/v1/leaves/requests/{req['id']}/reject", headers=owner_h, json={"note": "Short-staffed that day"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    bal = c.get("/api/v1/leaves/balance/mine", headers=waiter_h).json()
    assert next(b for b in bal if b["leave_type_id"] == tid)["used"] == 0
    again = c.post(f"/api/v1/leaves/requests/{req['id']}/approve", headers=owner_h, json={})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"


def test_end_before_start_and_too_many_days_are_rejected(shop):
    c, owner_h, waiter_h = shop
    tid = _leave_type(c, owner_h)
    start = date.today() + timedelta(days=60)
    bad_order = c.post("/api/v1/leaves/requests", headers=waiter_h,
                       json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start - timedelta(days=1)), "reason": "x"})
    assert bad_order.status_code == 422
    too_long = c.post("/api/v1/leaves/requests", headers=waiter_h,
                      json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start + timedelta(days=95)), "reason": "x"})
    assert too_long.status_code == 422


def test_waiter_cannot_manage_leave_types_or_see_everyone_elses_requests(shop):
    c, owner_h, waiter_h = shop
    assert c.post("/api/v1/leaves/types", headers=waiter_h, json={"name": "Casual"}).status_code == 403
    assert c.get("/api/v1/leaves/requests", headers=waiter_h).status_code == 403


def test_unpaid_leave_type_still_tracks_days_but_is_flagged_unpaid(shop):
    c, owner_h, waiter_h = shop
    tid = _leave_type(c, owner_h, "Unpaid", paid=False, quota=None)
    start = date.today() + timedelta(days=70)
    req = c.post("/api/v1/leaves/requests", headers=waiter_h,
                json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start), "reason": "x"}).json()
    c.post(f"/api/v1/leaves/requests/{req['id']}/approve", headers=owner_h, json={})
    # the balance lives under the YEAR OF THE LEAVE (start.year), not today's year: +70 days can cross into January
    bal = c.get("/api/v1/leaves/balance/mine", headers=waiter_h, params={"year": start.year}).json()
    row = next(b for b in bal if b["leave_type_id"] == tid)
    assert row["paid"] is False and row["total"] == 0 and row["used"] == 1 and row["available"] == -1


def test_retired_leave_type_refuses_new_applications(shop):
    c, owner_h, waiter_h = shop
    tid = _leave_type(c, owner_h)
    c.patch(f"/api/v1/leaves/types/{tid}", headers=owner_h, json={"is_active": False})
    start = date.today() + timedelta(days=80)
    r = c.post("/api/v1/leaves/requests", headers=waiter_h,
              json={"leave_type_id": tid, "start_date": str(start), "end_date": str(start), "reason": "x"})
    assert r.status_code == 422
