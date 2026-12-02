"""Payroll v1 (docs/PAYROLL.md).

A payslip's gross is the SalaryStructure effective on the LAST day of that month (so a salary change mid-month applies
to the whole month -- it is not pro-rated by date of change, only by LOP days). Its first deduction is LOP (loss of pay), then the
restaurant's own deduction rules (restaurants.payroll_config, set by the owner: percent or fixed, optional wage cap and gross
limit; no rate is built into the code) are taken from the pay after LOP and stored on the payslip as a snapshot:
the days of that month covered by an APPROVED request of an UNPAID leave type, clipped to the month. Attendance-based
absence (nobody filed leave, they just did not show up) is NOT counted; that needs attendance_records cross-referenced
against attendance_schedules, which v1 does not do yet.

A payslip is generated once per user per month (unique); generating again while it is still "draft" recomputes it (the
owner may have just entered a late leave approval); once "finalized" it is locked -- regenerate is refused (409
already_finalized): a signed-off figure never silently changes under the owner.
"""
import calendar
import uuid
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import Restaurant, User
from app.models.leave import LeaveRequest, LeaveType
from app.models.payroll import Payslip, SalaryStructure
from app.schemas.payroll import (
    DeductionOut,
    DeductionRule,
    GenerateMonthOut,
    PayrollSettingsIn,
    PayrollSettingsOut,
    PayslipOut,
    SalaryIn,
    SalaryOut,
)
from app.services import audit
from app.services.reservations import coded

PAISA = Decimal("0.01")
ENTITY = "payslip"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _round(x: Decimal) -> Decimal:
    return x.quantize(PAISA, rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------------------------------------------------- salary
def salary_out(s: SalaryStructure) -> SalaryOut:
    return SalaryOut(id=s.id, user_id=s.user_id, effective_from=s.effective_from, monthly_gross=s.monthly_gross,
                     created_at=s.created_at)


def set_salary(db: Session, p, user_id: uuid.UUID, data: SalaryIn) -> SalaryOut:
    if db.scalar(select(User.id).where(User.id == user_id, User.restaurant_id == p.restaurant_id)) is None:
        raise HTTPException(404, "Staff member not found")
    existing = db.scalar(select(SalaryStructure).where(SalaryStructure.user_id == user_id,
                                                       SalaryStructure.effective_from == data.effective_from))
    if existing:
        before = existing.monthly_gross
        existing.monthly_gross = data.monthly_gross
        audit.record(db, p, "payroll.salary_edit", "salary_structure", existing.id,
                    {"user_id": str(user_id), "effective_from": str(data.effective_from), "before": str(before), "after": str(data.monthly_gross)})
        db.commit()
        return salary_out(existing)
    s = SalaryStructure(restaurant_id=p.restaurant_id, user_id=user_id, effective_from=data.effective_from,
                        monthly_gross=data.monthly_gross, created_by=p.user_id)
    db.add(s)
    db.flush()
    audit.record(db, p, "payroll.salary_set", "salary_structure", s.id,
                {"user_id": str(user_id), "effective_from": str(data.effective_from), "monthly_gross": str(data.monthly_gross)})
    db.commit()
    return salary_out(s)


def salary_history(db: Session, p, user_id: uuid.UUID) -> list[SalaryOut]:
    rows = db.scalars(select(SalaryStructure).where(SalaryStructure.restaurant_id == p.restaurant_id,
                                                    SalaryStructure.user_id == user_id)
                      .order_by(SalaryStructure.effective_from.desc())).all()
    return [salary_out(s) for s in rows]


def current_salary(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, as_of: date) -> SalaryStructure | None:
    return db.scalar(select(SalaryStructure).where(SalaryStructure.restaurant_id == restaurant_id, SalaryStructure.user_id == user_id,
                                                   SalaryStructure.effective_from <= as_of)
                     .order_by(SalaryStructure.effective_from.desc()).limit(1))


# ------------------------------------------------------------------------------------------------------------ payslip
def _lop_days(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, month_start: date, month_end: date) -> Decimal:
    """Whole days of APPROVED, UNPAID leave in [month_start, month_end], clipped to the month on both ends."""
    rows = db.execute(
        select(LeaveRequest.start_date, LeaveRequest.end_date)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .where(LeaveRequest.restaurant_id == restaurant_id, LeaveRequest.user_id == user_id,
              LeaveRequest.status == "approved", LeaveType.paid.is_(False),
              LeaveRequest.start_date <= month_end, LeaveRequest.end_date >= month_start)
    ).all()
    total = 0
    for start, end in rows:
        clipped_start, clipped_end = max(start, month_start), min(end, month_end)
        total += (clipped_end - clipped_start).days + 1
    return Decimal(total)


# ------------------------------------------------------------------------------------------------------ deduction rules
def load_rules(db: Session, restaurant_id: uuid.UUID) -> list[DeductionRule]:
    cfg = db.get(Restaurant, restaurant_id).payroll_config or {}
    return [DeductionRule.model_validate(d) for d in cfg.get("deductions", [])]


def get_settings(db: Session, p) -> PayrollSettingsOut:
    return PayrollSettingsOut(deductions=load_rules(db, p.restaurant_id))


def set_settings(db: Session, p, data: PayrollSettingsIn) -> PayrollSettingsOut:
    rest = db.get(Restaurant, p.restaurant_id, with_for_update=True)
    before = (rest.payroll_config or {}).get("deductions", [])
    rest.payroll_config = {"deductions": [d.model_dump(mode="json") for d in data.deductions]}
    audit.record(db, p, "payroll.settings", "restaurant", rest.id, {"before": before, "after": rest.payroll_config["deductions"]})
    db.commit()
    return get_settings(db, p)


def apply_deductions(gross: Decimal, earned: Decimal, rules: list[DeductionRule]) -> list[dict]:
    """The deductions of one payslip. `gross` = the monthly gross (for each rule's eligibility limit), `earned` = the pay after unpaid
    leave (what the rules are taken from). A rule never takes more than what is left, so the net pay cannot go below zero."""
    out: list[dict] = []
    left = earned
    for r in rules:
        if r.max_gross is not None and gross > r.max_gross:
            continue  # not eligible this month (e.g. above the limit the scheme covers)
        if r.kind == "percent":
            base = min(earned, r.base_cap) if r.base_cap is not None else earned
            amount = _round(base * r.value / 100)
        else:
            amount = _round(r.value)
        amount = min(amount, left)
        if amount <= 0:
            continue
        left -= amount
        out.append({"code": r.code, "label": r.label, "amount": str(amount)})
    return out


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def _payslip_out(db: Session, r: Payslip, names: dict[uuid.UUID, str] | None = None) -> PayslipOut:
    names = names if names is not None else _names(db, {r.user_id})
    return PayslipOut(id=r.id, user_id=r.user_id, user_name=names.get(r.user_id, ""), year=r.year, month=r.month,
                      monthly_gross=r.monthly_gross, basis_days=r.basis_days, lop_days=r.lop_days, lop_amount=r.lop_amount,
                      deductions=[DeductionOut.model_validate(d) for d in (r.deductions or [])], deductions_total=r.deductions_total or Decimal(0),
                      net_pay=r.net_pay, status=r.status, notes=r.notes, generated_by=r.generated_by, generated_at=r.generated_at,
                      finalized_by=r.finalized_by, finalized_at=r.finalized_at, paid_by=r.paid_by, paid_at=r.paid_at,
                      paid_reference=r.paid_reference)


def _compute(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, year: int, month: int) -> tuple[Decimal, int, Decimal, Decimal, list[dict], Decimal, Decimal]:
    """-> (monthly_gross, basis_days, lop_days, lop_amount, deductions, deductions_total, net_pay), or raises 422 when no salary is set up yet."""
    basis_days = calendar.monthrange(year, month)[1]
    month_start, month_end = date(year, month, 1), date(year, month, basis_days)
    s = current_salary(db, restaurant_id, user_id, month_end)
    if not s:
        raise HTTPException(422, "No salary is set up for this staff member as of this month")
    lop_days = _lop_days(db, restaurant_id, user_id, month_start, month_end)
    per_day = s.monthly_gross / basis_days
    lop_amount = _round(per_day * lop_days)
    earned = max(Decimal(0), _round(s.monthly_gross - lop_amount))
    deductions = apply_deductions(s.monthly_gross, earned, load_rules(db, restaurant_id))
    total = sum((Decimal(d["amount"]) for d in deductions), Decimal(0))
    return s.monthly_gross, basis_days, lop_days, lop_amount, deductions, total, earned - total


def generate_payslip(db: Session, p, user_id: uuid.UUID, year: int, month: int) -> PayslipOut:
    if db.scalar(select(User.id).where(User.id == user_id, User.restaurant_id == p.restaurant_id)) is None:
        raise HTTPException(404, "Staff member not found")
    gross, basis_days, lop_days, lop_amount, deductions, ded_total, net = _compute(db, p.restaurant_id, user_id, year, month)
    existing = db.scalar(select(Payslip).where(Payslip.user_id == user_id, Payslip.year == year, Payslip.month == month))
    if existing:
        if existing.status != "draft":
            raise coded(409, "already_finalized", f"This payslip is already {existing.status}; it cannot be regenerated")
        existing.monthly_gross, existing.basis_days, existing.lop_days, existing.lop_amount, existing.net_pay = gross, basis_days, lop_days, lop_amount, net
        existing.deductions, existing.deductions_total = deductions, ded_total
        existing.generated_by, existing.generated_at = p.user_id, _now()
        audit.record(db, p, "payroll.payslip_regenerate", ENTITY, existing.id, {"user_id": str(user_id), "year": year, "month": month})
        db.commit()
        return _payslip_out(db, existing)
    r = Payslip(restaurant_id=p.restaurant_id, user_id=user_id, year=year, month=month, monthly_gross=gross,
               basis_days=basis_days, lop_days=lop_days, lop_amount=lop_amount, deductions=deductions, deductions_total=ded_total,
               net_pay=net, generated_by=p.user_id)
    db.add(r)
    db.flush()
    audit.record(db, p, "payroll.payslip_generate", ENTITY, r.id, {"user_id": str(user_id), "year": year, "month": month, "net_pay": str(net)})
    db.commit()
    return _payslip_out(db, r)


def generate_month(db: Session, p, year: int, month: int) -> GenerateMonthOut:
    """Every active staff member who has a salary set up (others are skipped, not errored: a restaurant may only pay some
    of its staff, e.g. owners who draw no salary)."""
    users = db.scalars(select(User).where(User.restaurant_id == p.restaurant_id, User.is_active.is_(True))).all()
    created: list[dict] = []
    skipped: list[dict] = []
    for u in users:
        existing = db.scalar(select(Payslip).where(Payslip.user_id == u.id, Payslip.year == year, Payslip.month == month))
        if existing:
            skipped.append({"user_id": str(u.id), "reason": f"already {existing.status}"})
            continue
        try:
            out = generate_payslip(db, p, u.id, year, month)
            created.append({"user_id": str(u.id), "payslip_id": str(out.id)})
        except HTTPException:
            skipped.append({"user_id": str(u.id), "reason": "no salary set up"})
    return GenerateMonthOut(created=created, skipped=skipped)


def _payslip_or_404(db: Session, p, payslip_id: uuid.UUID) -> Payslip:
    r = db.get(Payslip, payslip_id)
    if not r or r.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Payslip not found")
    return r


def finalize(db: Session, p, payslip_id: uuid.UUID) -> PayslipOut:
    r = _payslip_or_404(db, p, payslip_id)
    if r.status != "draft":
        raise coded(409, "already_finalized", f"This payslip is already {r.status}")
    r.status, r.finalized_by, r.finalized_at = "finalized", p.user_id, _now()
    audit.record(db, p, "payroll.payslip_finalize", ENTITY, r.id, {"user_id": str(r.user_id)})
    db.commit()
    return _payslip_out(db, r)


def mark_paid(db: Session, p, payslip_id: uuid.UUID, reference: str | None) -> PayslipOut:
    r = _payslip_or_404(db, p, payslip_id)
    if r.status != "finalized":
        raise coded(409, "not_finalized", "Finalize this payslip before marking it paid")
    r.status, r.paid_by, r.paid_at, r.paid_reference = "paid", p.user_id, _now(), reference
    audit.record(db, p, "payroll.payslip_paid", ENTITY, r.id, {"user_id": str(r.user_id), "reference": reference})
    db.commit()
    return _payslip_out(db, r)


def get(db: Session, p, payslip_id: uuid.UUID) -> PayslipOut:
    r = _payslip_or_404(db, p, payslip_id)
    return _payslip_out(db, r)


def list_mine(db: Session, p, year: int | None = None) -> list[PayslipOut]:
    stmt = select(Payslip).where(Payslip.restaurant_id == p.restaurant_id, Payslip.user_id == p.user_id)
    if year:
        stmt = stmt.where(Payslip.year == year)
    rows = db.scalars(stmt.order_by(Payslip.year.desc(), Payslip.month.desc())).all()
    return [_payslip_out(db, r) for r in rows]


def list_all(db: Session, p, *, user_id: uuid.UUID | None = None, year: int | None = None, month: int | None = None) -> list[PayslipOut]:
    stmt = select(Payslip).where(Payslip.restaurant_id == p.restaurant_id)
    if user_id:
        stmt = stmt.where(Payslip.user_id == user_id)
    if year:
        stmt = stmt.where(Payslip.year == year)
    if month:
        stmt = stmt.where(Payslip.month == month)
    rows = db.scalars(stmt.order_by(Payslip.year.desc(), Payslip.month.desc())).all()
    names = _names(db, {r.user_id for r in rows})
    return [_payslip_out(db, r, names) for r in rows]
