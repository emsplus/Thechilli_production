"""Payroll deductions: rules the owner enters (no rate in the code). Unit tests of the arithmetic, then the real API on Postgres
(DATABASE_URL; skipped when none answers)."""
import os
import uuid
from decimal import Decimal as D

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.schemas.payroll import DeductionRule, PayrollSettingsIn
from app.services.payroll import apply_deductions

API = "/api/v1"


def rule(code="pf", kind="percent", value="12", cap=None, max_gross=None, label=None):
    return DeductionRule(code=code, label=label or code.upper(), kind=kind, value=D(value), base_cap=None if cap is None else D(cap),
                         max_gross=None if max_gross is None else D(max_gross))


# ---------------------------------------------------------------- arithmetic
def test_percent_of_the_pay_after_unpaid_leave_with_a_wage_cap():
    out = apply_deductions(D("30000"), D("27000"), [rule("pf", "percent", "12", cap="15000")])
    assert out == [{"code": "pf", "label": "PF", "amount": "1800.00"}]            # 12% of the 15,000 cap, not of 27,000
    assert apply_deductions(D("10000"), D("10000"), [rule("pf", "percent", "12", cap="15000")])[0]["amount"] == "1200.00"


def test_eligibility_limit_skips_a_rule_above_it():
    r = [rule("esi", "percent", "0.75", max_gross="21000")]
    assert apply_deductions(D("20000"), D("20000"), r)[0]["amount"] == "150.00"
    assert apply_deductions(D("21000"), D("21000"), r)[0]["amount"] == "157.50"   # exactly at the limit still applies
    assert apply_deductions(D("21001"), D("21001"), r) == []


def test_fixed_amount_rounding_and_order():
    out = apply_deductions(D("25000"), D("25000"), [rule("a", "fixed", "200"), rule("b", "percent", "0.33", label="B")])
    assert [(d["code"], d["amount"]) for d in out] == [("a", "200.00"), ("b", "82.50")]


def test_deductions_never_take_more_than_the_pay_and_zero_rules_are_left_out():
    out = apply_deductions(D("1000"), D("1000"), [rule("a", "fixed", "800"), rule("b", "fixed", "800"), rule("c", "percent", "50")])
    assert [(d["code"], d["amount"]) for d in out] == [("a", "800.00"), ("b", "200.00")]   # b is cut to what is left, c has nothing left
    assert apply_deductions(D("1000"), D("0"), [rule("a", "fixed", "50")]) == []              # a month of full unpaid leave


@pytest.mark.parametrize("bad", [
    {"code": "PF", "label": "x", "kind": "percent", "value": "5"},                # code must be lower case
    {"code": "pf", "label": "x", "kind": "percent", "value": "101"},              # more than 100 %
    {"code": "pf", "label": "x", "kind": "fixed", "value": "100", "base_cap": "5"},  # a cap is for a percentage
    {"code": "pf", "label": "  ", "kind": "fixed", "value": "100"},
    {"code": "pf", "label": "x", "kind": "weekly", "value": "1"},
    {"code": "pf", "label": "x", "kind": "fixed", "value": "-1"},
])
def test_invalid_rules_are_refused(bad):
    with pytest.raises(ValueError):
        DeductionRule.model_validate(bad)


def test_duplicate_codes_are_refused():
    with pytest.raises(ValueError):
        PayrollSettingsIn(deductions=[rule("pf"), rule("pf", "fixed", "5")])


# ---------------------------------------------------------------- the real API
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
    r = c.post(f"{API}/auth/register-restaurant", json={"restaurant_name": "Deduction Test", "country": "IN", "owner_email": f"ded-{uuid.uuid4().hex[:8]}@example.in",
                                                       "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def staff(role, name):
        email, spw = f"ded-{role}-{uuid.uuid4().hex[:8]}@example.in", "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
        u = c.post(f"{API}/auth/users", headers=owner, json={"email": email, "full_name": name, "password": spw, "role": role}).json()
        h = {"Authorization": f"Bearer {c.post(f'{API}/auth/login', json={'email': email, 'password': spw}).json()['access_token']}"}
        return u["id"], h

    mgr_id, mgr = staff("manager", "A Manager")
    w1_id, w1 = staff("waiter", "Waiter One")
    w2_id, _ = staff("waiter", "Waiter Two")
    for uid, gross in ((w1_id, "30000.00"), (w2_id, "20000.00")):
        assert c.post(f"{API}/payroll/salaries/{uid}", headers=owner, json={"monthly_gross": gross, "effective_from": "2026-01-01"}).status_code == 201
    return c, owner, mgr, w1, w1_id, w2_id


RULES = {"deductions": [
    {"code": "pf", "label": "PF", "kind": "percent", "value": "12", "base_cap": "15000"},
    {"code": "esi", "label": "ESI", "kind": "percent", "value": "0.75", "max_gross": "21000"},
    {"code": "levy", "label": "Professional levy", "kind": "fixed", "value": "200"},
]}


def _gen(c, owner, uid, month=3):
    r = c.post(f"{API}/payroll/payslips/generate", headers=owner, json={"user_id": uid, "year": 2026, "month": month})
    assert r.status_code == 201, r.text
    return r.json()


def test_without_rules_nothing_changes(shop):
    c, owner, _m, _w, w1_id, _ = shop
    p = _gen(c, owner, w1_id)
    assert p["deductions"] == [] and D(p["deductions_total"]) == 0 and D(p["net_pay"]) == D("30000.00")


def test_rules_are_applied_per_person_and_stored_on_the_payslip(shop):
    c, owner, _m, _w, w1_id, w2_id = shop
    assert c.put(f"{API}/payroll/settings", headers=owner, json=RULES).status_code == 200
    saved = c.get(f"{API}/payroll/settings", headers=owner).json()["deductions"]
    assert [(d["code"], d["kind"], D(d["value"])) for d in saved] == [("pf", "percent", 12), ("esi", "percent", D("0.75")), ("levy", "fixed", 200)]
    high = _gen(c, owner, w1_id)       # 30,000: PF on the 15,000 cap = 1,800; ESI not eligible (above 21,000); levy 200
    assert [(d["code"], D(d["amount"])) for d in high["deductions"]] == [("pf", D("1800")), ("levy", D("200"))]
    assert D(high["deductions_total"]) == 2000 and D(high["net_pay"]) == 28000
    low = _gen(c, owner, w2_id)        # 20,000: PF 1,800, ESI 0.75% = 150, levy 200
    assert [(d["code"], D(d["amount"])) for d in low["deductions"]] == [("pf", D("1800")), ("esi", D("150")), ("levy", D("200"))]
    assert D(low["net_pay"]) == D("20000") - 2150


def test_a_draft_picks_up_new_rules_but_a_finalized_payslip_never_changes(shop):
    c, owner, _m, _w, w1_id, _ = shop
    c.put(f"{API}/payroll/settings", headers=owner, json={"deductions": [RULES["deductions"][2]]})
    first = _gen(c, owner, w1_id, month=4)
    assert D(first["net_pay"]) == 29800
    c.put(f"{API}/payroll/settings", headers=owner, json={"deductions": []})
    assert D(c.get(f"{API}/payroll/payslips/{first['id']}", headers=owner).json()["net_pay"]) == 29800   # settings changed, payslip did not
    assert D(_gen(c, owner, w1_id, month=4)["net_pay"]) == 30000                                          # a draft regenerates with the new rules
    c.put(f"{API}/payroll/settings", headers=owner, json={"deductions": [RULES["deductions"][2]]})
    assert c.post(f"{API}/payroll/payslips/{first['id']}/finalize", headers=owner).status_code == 200
    again = c.post(f"{API}/payroll/payslips/generate", headers=owner, json={"user_id": w1_id, "year": 2026, "month": 4})
    assert again.status_code == 409                                                                       # finalized = locked


def test_staff_see_their_own_deductions_and_only_the_owner_sets_the_rules(shop):
    c, owner, mgr, w1, w1_id, _ = shop
    c.put(f"{API}/payroll/settings", headers=owner, json={"deductions": [RULES["deductions"][0]]})
    _gen(c, owner, w1_id, month=5)
    mine = c.get(f"{API}/payroll/payslips/mine", headers=w1).json()
    assert mine and mine[0]["deductions"][0]["code"] == "pf" and D(mine[0]["net_pay"]) == 28200
    assert c.get(f"{API}/payroll/settings", headers=mgr).status_code == 403
    assert c.put(f"{API}/payroll/settings", headers=mgr, json=RULES).status_code == 403
    assert c.put(f"{API}/payroll/settings", headers=w1, json=RULES).status_code == 403


def test_invalid_settings_are_refused_over_the_api(shop):
    c, owner, *_ = shop
    bad = [{"deductions": [{"code": "pf", "label": "PF", "kind": "percent", "value": "150"}]},
           {"deductions": [RULES["deductions"][0], RULES["deductions"][0]]},
           {"deductions": [{"code": "x" + str(i), "label": "L", "kind": "fixed", "value": "1"} for i in range(11)]}]
    for body in bad:
        assert c.put(f"{API}/payroll/settings", headers=owner, json=body).status_code == 422
    assert c.get(f"{API}/payroll/settings", headers=owner).json() == {"deductions": []}      # nothing was saved
