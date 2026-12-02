"""Payroll, v1 (docs/PAYROLL.md): one monthly gross figure per user (no basic / HRA / PF / ESI / TDS split -- that needs
statutory rules this does not implement yet) and a monthly payslip computed from it plus that month's unpaid leave
(services/payroll.py: LOP = loss of pay). Attendance-based absence (no leave filed, just did not show up) is NOT yet
counted as LOP; only an APPROVED, UNPAID leave_type request is. A payslip is a snapshot: once generated it keeps its own
monthly_gross / lop_days / lop_amount / net_pay even if the salary structure or a leave request changes afterwards.

Both are tenant tables with their own restaurant_id (RLS: app/core/rls.py PAYROLL_TABLES)."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import fk, uuid_pk

MONEY = Numeric(12, 2)
PAYSLIP_STATUSES = ("draft", "finalized", "paid")


class SalaryStructure(Base):
    """One user's monthly gross pay, effective from a date. A change inserts a NEW row (history is kept); the row with
    the latest effective_from <= the payslip's month governs that month (services/payroll.py `current_salary`)."""
    __tablename__ = "salary_structures"
    __table_args__ = (UniqueConstraint("user_id", "effective_from"),
                      CheckConstraint("monthly_gross > 0", name="ck_salary_structures_gross"))
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = fk("users")
    effective_from: Mapped[date] = mapped_column(Date)
    monthly_gross: Mapped[Decimal] = mapped_column(MONEY)
    created_by: Mapped[uuid.UUID] = fk("users")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Payslip(Base):
    """One user, one calendar month. `basis_days` = calendar days in that month; `lop_days` / `lop_amount` from unpaid
    leave only (v1). draft -> finalized (locked: generating again for the same month then refuses) -> paid."""
    __tablename__ = "payslips"
    __table_args__ = (
        UniqueConstraint("user_id", "year", "month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_payslips_month"),
        CheckConstraint("lop_days >= 0", name="ck_payslips_lop_days"),
        CheckConstraint("status IN ('draft', 'finalized', 'paid')", name="ck_payslips_status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = fk("users")
    year: Mapped[int] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger)
    monthly_gross: Mapped[Decimal] = mapped_column(MONEY)  # snapshot of the salary structure used
    basis_days: Mapped[int] = mapped_column(Integer)
    lop_days: Mapped[Decimal] = mapped_column(Numeric(5, 1), default=0, server_default="0")
    lop_amount: Mapped[Decimal] = mapped_column(MONEY, default=0, server_default="0")
    # Deductions applied from the restaurant's payroll settings at generation time (a snapshot: later changes of the settings do not
    # touch a payslip): [{"code", "label", "amount"}]. net_pay = gross - LOP - deductions_total (revision d2e4f6a8b0c1).
    deductions: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    deductions_total: Mapped[Decimal] = mapped_column(MONEY, default=0, server_default="0")
    net_pay: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(10), default="draft", server_default="draft")
    notes: Mapped[str | None] = mapped_column(String(500))
    generated_by: Mapped[uuid.UUID] = fk("users")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finalized_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_reference: Mapped[str | None] = mapped_column(String(120))


NEW_TABLES = ("salary_structures", "payslips")
