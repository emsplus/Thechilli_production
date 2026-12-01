"""Payroll v1 (docs/PAYROLL.md)."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class SalaryIn(BaseModel):
    monthly_gross: Decimal = Field(gt=0, decimal_places=2)
    effective_from: date


class SalaryOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    effective_from: date
    monthly_gross: Decimal
    created_at: datetime


class GeneratePayslipIn(BaseModel):
    user_id: uuid.UUID
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)


class GenerateMonthIn(BaseModel):
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)


class GenerateMonthOut(BaseModel):
    created: list[dict]  # [{user_id, payslip_id}]
    skipped: list[dict]  # [{user_id, reason}] -- already exists, or no salary set up


class MarkPaidIn(BaseModel):
    reference: str | None = Field(default=None, max_length=120)


class PayslipOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    year: int
    month: int
    monthly_gross: Decimal
    basis_days: int
    lop_days: Decimal
    lop_amount: Decimal
    net_pay: Decimal
    status: str
    notes: str | None
    generated_by: uuid.UUID
    generated_at: datetime
    finalized_by: uuid.UUID | None
    finalized_at: datetime | None
    paid_by: uuid.UUID | None
    paid_at: datetime | None
    paid_reference: str | None
