"""Payroll v1 (docs/PAYROLL.md)."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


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


class DeductionRule(BaseModel):
    """One deduction the owner configures. `percent`: value % of the pay after unpaid leave, limited to `base_cap` when set (a wage
    ceiling). `fixed`: a flat amount per payslip. `max_gross`: the rule applies only when the monthly gross is at most this (an
    eligibility limit); empty = always. The numbers come from the owner's accountant; the code has none of its own."""
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,19}$", description="short id, lower case, e.g. pf")
    label: str = Field(min_length=1, max_length=40)
    kind: Literal["percent", "fixed"]
    value: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    base_cap: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    max_gross: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("label cannot be empty")
        return v

    @model_validator(mode="after")
    def _check(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("a percentage cannot be more than 100")
        if self.kind == "fixed" and self.base_cap is not None:
            raise ValueError("base_cap is only for a percentage rule")
        return self


class PayrollSettingsIn(BaseModel):
    deductions: list[DeductionRule] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _unique(self):
        codes = [d.code for d in self.deductions]
        if len(codes) != len(set(codes)):
            raise ValueError("each deduction needs its own code")
        return self


class PayrollSettingsOut(PayrollSettingsIn):
    pass


class DeductionOut(BaseModel):
    code: str
    label: str
    amount: Decimal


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
    deductions: list[DeductionOut] = Field(default_factory=list)
    deductions_total: Decimal = Decimal(0)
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
