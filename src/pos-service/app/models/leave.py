"""Staff leave (docs/LEAVES.md): the restaurant's own leave types (Casual, Sick, Earned, Unpaid ...), each staff member's
yearly balance per type, and the leave requests (apply -> approve / reject -> taken) that move it. v1 is WHOLE DAYS only
(no half-day leave); `days` is kept as a count for that, future-proofed against half-days later without a data migration.

All three are tenant tables with their own restaurant_id (RLS: app/core/rls.py LEAVE_TABLES). Nothing here blocks payroll
or attendance; a leave request only changes what the dashboards / a future payroll run count as paid vs unpaid time off."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import fk, uuid_pk

LEAVE_REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")


class LeaveType(Base):
    """One kind of leave the restaurant offers (Casual, Sick, Earned, Unpaid ...). `paid`: whether an approved day of it
    counts as worked for payroll; `annual_quota`: whole days a user gets per year, null = no fixed quota (e.g. Unpaid).
    Deactivating keeps history (requests keep their type); a user cannot apply for an inactive type any more."""
    __tablename__ = "leave_types"
    __table_args__ = (UniqueConstraint("restaurant_id", "name"),
                      CheckConstraint("annual_quota IS NULL OR annual_quota BETWEEN 0 AND 365", name="ck_leave_types_quota"))
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    name: Mapped[str] = mapped_column(String(40))
    paid: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    annual_quota: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeaveBalance(Base):
    """One user's allowance of one leave type for one calendar year. Created on demand (the first approval of that
    type/year) with `total` from the type's quota at that time; `used` only ever moves through approve / cancel of a
    request (services/leave.py), never edited directly, so it always matches the sum of that user's approved days."""
    __tablename__ = "leave_balances"
    __table_args__ = (UniqueConstraint("user_id", "leave_type_id", "year"),
                      CheckConstraint("used >= 0", name="ck_leave_balances_used"))
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = fk("users")
    leave_type_id: Mapped[uuid.UUID] = fk("leave_types")
    year: Mapped[int] = mapped_column(SmallInteger)
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class LeaveRequest(Base):
    """One application: [start_date, end_date] inclusive, both whole days, `days` = the count (no weekend / holiday
    exclusion in v1: every calendar day in the range counts). Only ONE pending or approved request may overlap a user's
    dates (services/leave.py `_overlap`, 409 leave_overlap) -- two approved leaves of the same person can never collide."""
    __tablename__ = "leave_requests"
    __table_args__ = (
        Index("ix_leave_requests_rest_user", "restaurant_id", "user_id"),
        Index("ix_leave_requests_status", "restaurant_id", "status"),
        CheckConstraint("end_date >= start_date", name="ck_leave_requests_dates"),
        CheckConstraint("days BETWEEN 1 AND 90", name="ck_leave_requests_days"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name="ck_leave_requests_status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = fk("users")
    leave_type_id: Mapped[uuid.UUID] = fk("leave_types")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending")
    created_by: Mapped[uuid.UUID] = fk("users")  # usually the applicant; a manager may file on someone's behalf
    decided_by: Mapped[uuid.UUID | None] = fk("users", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


NEW_TABLES = ("leave_types", "leave_balances", "leave_requests")
