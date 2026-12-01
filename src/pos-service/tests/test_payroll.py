"""Payroll v1 (docs/PAYROLL.md). Needs a migrated Postgres (DATABASE_URL); skipped when none answers. Runs the real API
with TestClient, exactly like tests/test_modifier_apply_group.py / tests/test_leave.py."""
import os
import uuid
from decimal import Decimal

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402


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
    owner_email = f"pay-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Payroll Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Pay Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    manager_email = f"pay-manager-{uuid.uuid4().hex[:8]}@example.in"
    manager_pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/users", headers=owner_h,
              json={"email": manager_email, "full_name": "A Manager", "password": manager_pw, "role": "manager"})
    assert r.status_code == 201, r.text
    manager_id = r.json()["id"]
    r = c.post("/api/v1/auth/login", json={"email": manager_email, "password": manager_pw})
    assert r.status_code == 200, r.text
    manager_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    waiter_email = f"pay-waiter-{uuid.uuid4().hex[:8]}@example.in"
    waiter_pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/users", headers=owner_h,
              json={"email": waiter_email, "full_name": "A Waiter", "password": waiter_pw, "role": "waiter"})
    assert r.status_code == 201, r.text
    waiter_id = r.json()["id"]
    r = c.post("/api/v1/auth/login", json={"email": waiter_email, "password": waiter_pw})
    assert r.status_code == 200, r.text
    waiter_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return c, owner_h, manager_h, waiter_h, waiter_id, manager_id


def test_payslip_with_no_leave_is_full_salary(shop):
    c, owner_h, _manager_h, waiter_h, waiter_id, _ = shop
    r = c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=owner_h, json={"monthly_gross": "30000.00", "effective_from": "2026-01-01"})
    assert r.status_code == 201, r.text

    r = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 4})
    assert r.status_code == 201, r.text
    slip = r.json()
    assert slip["monthly_gross"] == "30000.00"
    assert slip["basis_days"] == 30  # April
    assert Decimal(slip["lop_days"]) == 0
    assert Decimal(slip["lop_amount"]) == 0
    assert slip["net_pay"] == "30000.00"
    assert slip["status"] == "draft"

    mine = c.get("/api/v1/payroll/payslips/mine", headers=waiter_h).json()
    assert any(s["id"] == slip["id"] for s in mine)


def test_unpaid_leave_clipped_to_the_month_reduces_net_pay(shop):
    c, owner_h, _manager_h, waiter_h, waiter_id, _ = shop
    c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=owner_h, json={"monthly_gross": "30000.00", "effective_from": "2026-01-01"})
    tid = c.post("/api/v1/leaves/types", headers=owner_h, json={"name": "Unpaid", "paid": False, "annual_quota": None}).json()["id"]
    # 3 days inside May, 2 days spilling into June: only the May part must count against May's payslip
    req = c.post("/api/v1/leaves/requests", headers=waiter_h,
                json={"leave_type_id": tid, "start_date": "2026-05-29", "end_date": "2026-06-02", "reason": "x"}).json()
    c.post(f"/api/v1/leaves/requests/{req['id']}/approve", headers=owner_h, json={})

    r = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 5})
    assert r.status_code == 201, r.text
    slip = r.json()
    assert slip["basis_days"] == 31  # May
    assert Decimal(slip["lop_days"]) == 3  # 29, 30, 31 May only
    per_day = Decimal("30000.00") / 31
    assert Decimal(slip["lop_amount"]) == (per_day * 3).quantize(Decimal("0.01"))
    assert Decimal(slip["net_pay"]) == Decimal("30000.00") - Decimal(slip["lop_amount"])


def test_no_salary_set_up_refuses_generation(shop):
    c, owner_h, _manager_h, _waiter_h, waiter_id, _ = shop
    r = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 3})
    assert r.status_code == 422


def test_finalize_then_pay_then_cannot_regenerate_or_pay_again(shop):
    c, owner_h, _manager_h, _waiter_h, waiter_id, _ = shop
    c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=owner_h, json={"monthly_gross": "25000.00", "effective_from": "2026-01-01"})
    slip = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 6}).json()

    cannot_pay_yet = c.post(f"/api/v1/payroll/payslips/{slip['id']}/mark-paid", headers=owner_h, json={})
    assert cannot_pay_yet.status_code == 409 and cannot_pay_yet.json()["error"]["code"] == "not_finalized"

    r = c.post(f"/api/v1/payroll/payslips/{slip['id']}/finalize", headers=owner_h)
    assert r.status_code == 200 and r.json()["status"] == "finalized"

    regen = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 6})
    assert regen.status_code == 409 and regen.json()["error"]["code"] == "already_finalized"

    paid = c.post(f"/api/v1/payroll/payslips/{slip['id']}/mark-paid", headers=owner_h, json={"reference": "UTR123456"})
    assert paid.status_code == 200 and paid.json()["status"] == "paid" and paid.json()["paid_reference"] == "UTR123456"

    pay_again = c.post(f"/api/v1/payroll/payslips/{slip['id']}/mark-paid", headers=owner_h, json={})
    assert pay_again.status_code == 409 and pay_again.json()["error"]["code"] == "not_finalized"


def test_draft_payslip_may_be_regenerated_after_a_late_approval(shop):
    c, owner_h, _manager_h, waiter_h, waiter_id, _ = shop
    c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=owner_h, json={"monthly_gross": "31000.00", "effective_from": "2026-01-01"})
    first = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 7}).json()
    assert Decimal(first["lop_days"]) == 0

    tid = c.post("/api/v1/leaves/types", headers=owner_h, json={"name": "LWP", "paid": False, "annual_quota": None}).json()["id"]
    req = c.post("/api/v1/leaves/requests", headers=waiter_h,
                json={"leave_type_id": tid, "start_date": "2026-07-10", "end_date": "2026-07-10", "reason": "x"}).json()
    c.post(f"/api/v1/leaves/requests/{req['id']}/approve", headers=owner_h, json={})

    again = c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": waiter_id, "year": 2026, "month": 7})
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first["id"]  # same payslip, recomputed
    assert Decimal(again.json()["lop_days"]) == 1


def test_manager_cannot_manage_payroll_only_owner_can(shop):
    c, owner_h, manager_h, _waiter_h, waiter_id, manager_id = shop
    r = c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=manager_h, json={"monthly_gross": "20000.00", "effective_from": "2026-01-01"})
    assert r.status_code == 403
    assert c.get("/api/v1/payroll/payslips", headers=manager_h).status_code == 403
    # a manager still sees their OWN payslips if the owner generates one for them
    c.post(f"/api/v1/payroll/salaries/{manager_id}", headers=owner_h, json={"monthly_gross": "40000.00", "effective_from": "2026-01-01"})
    c.post("/api/v1/payroll/payslips/generate", headers=owner_h, json={"user_id": manager_id, "year": 2026, "month": 8})
    mine = c.get("/api/v1/payroll/payslips/mine", headers=manager_h).json()
    assert len(mine) == 1 and mine[0]["net_pay"] == "40000.00"


def test_generate_month_skips_staff_without_a_salary(shop):
    c, owner_h, _manager_h, _waiter_h, waiter_id, manager_id = shop
    c.post(f"/api/v1/payroll/salaries/{waiter_id}", headers=owner_h, json={"monthly_gross": "22000.00", "effective_from": "2026-01-01"})
    r = c.post("/api/v1/payroll/payslips/generate-month", headers=owner_h, json={"year": 2026, "month": 9})
    assert r.status_code == 201, r.text
    out = r.json()
    created_user_ids = {row["user_id"] for row in out["created"]}
    skipped_user_ids = {row["user_id"] for row in out["skipped"]}
    assert waiter_id in created_user_ids
    assert manager_id in skipped_user_ids  # manager has no salary set up -> skipped, not errored

    again = c.post("/api/v1/payroll/payslips/generate-month", headers=owner_h, json={"year": 2026, "month": 9})
    assert waiter_id not in {row["user_id"] for row in again.json()["created"]}  # already exists this time -> skipped
