"""Payroll v1 (docs/PAYROLL.md). Seeing the caller's own payslips needs payroll.view_self (every system role); salary
structures, generating / finalizing / marking paid and everyone's payslips need payroll.manage (OWNER ONLY -- unlike
attendance / leave this is not a manager-level permission by default)."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_perm
from app.core.db import get_db
from app.schemas.payroll import (
    GenerateMonthIn,
    GenerateMonthOut,
    GeneratePayslipIn,
    MarkPaidIn,
    PayrollSettingsIn,
    PayrollSettingsOut,
    PayslipOut,
    SalaryIn,
    SalaryOut,
)
from app.services import payroll as svc

router = APIRouter(tags=["payroll"])
VIEW_SELF = require_perm(P.PAYROLL_VIEW_SELF)
MANAGE = require_perm(P.PAYROLL_MANAGE)


@router.get("/payroll/settings", response_model=PayrollSettingsOut)
def get_settings(p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """The deduction rules (PF, ESI ... as the owner's accountant says) every new payslip applies."""
    return svc.get_settings(db, p)


@router.put("/payroll/settings", response_model=PayrollSettingsOut)
def put_settings(data: PayrollSettingsIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """Replaces the whole list. Applies to payslips generated afterwards; a draft picks them up when it is generated again, a finalized
    payslip never changes."""
    return svc.set_settings(db, p, data)


@router.post("/payroll/salaries/{user_id}", response_model=SalaryOut, status_code=201)
def set_salary(user_id: uuid.UUID, data: SalaryIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """Sets (or, for the same effective_from, edits) the user's monthly gross from that date. A later payslip uses the
    row with the latest effective_from <= its month; past, already-generated payslips are untouched."""
    return svc.set_salary(db, p, user_id, data)


@router.get("/payroll/salaries/{user_id}", response_model=list[SalaryOut])
def salary_history(user_id: uuid.UUID, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.salary_history(db, p, user_id)


@router.post("/payroll/payslips/generate", response_model=PayslipOut, status_code=201)
def generate(data: GeneratePayslipIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """422 when no salary is set up for this staff member as of this month. 409 already_finalized if this payslip is no
    longer a draft (generate again only works while it is still draft)."""
    return svc.generate_payslip(db, p, data.user_id, data.year, data.month)


@router.post("/payroll/payslips/generate-month", response_model=GenerateMonthOut, status_code=201)
def generate_month(data: GenerateMonthIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """Every active staff member with a salary set up for this month; others are skipped (not errored) in `skipped`."""
    return svc.generate_month(db, p, data.year, data.month)


@router.get("/payroll/payslips/mine", response_model=list[PayslipOut])
def my_payslips(year: int | None = None, p: Principal = Depends(VIEW_SELF), db: Session = Depends(get_db)):
    return svc.list_mine(db, p, year)


@router.get("/payroll/payslips", response_model=list[PayslipOut])
def all_payslips(user_id: uuid.UUID | None = None, year: int | None = None, month: int | None = None,
                 p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.list_all(db, p, user_id=user_id, year=year, month=month)


@router.get("/payroll/payslips/{payslip_id}", response_model=PayslipOut)
def get_payslip(payslip_id: uuid.UUID, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.get(db, p, payslip_id)


@router.post("/payroll/payslips/{payslip_id}/finalize", response_model=PayslipOut)
def finalize(payslip_id: uuid.UUID, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """409 already_finalized when it is no longer a draft."""
    return svc.finalize(db, p, payslip_id)


@router.post("/payroll/payslips/{payslip_id}/mark-paid", response_model=PayslipOut)
def mark_paid(payslip_id: uuid.UUID, data: MarkPaidIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """409 not_finalized when the payslip has not been finalized yet."""
    return svc.mark_paid(db, p, payslip_id, data.reference)
