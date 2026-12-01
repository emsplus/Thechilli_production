"""Staff leave (docs/LEAVES.md)."""
import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class LeaveTypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    paid: bool = True
    annual_quota: int | None = Field(default=None, ge=0, le=365)


class LeaveTypePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    paid: bool | None = None
    annual_quota: int | None = Field(default=None, ge=0, le=365)
    is_active: bool | None = None


class LeaveTypeOut(BaseModel):
    id: uuid.UUID
    name: str
    paid: bool
    annual_quota: int | None
    is_active: bool


class LeaveRequestIn(BaseModel):
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str = Field(min_length=1, max_length=500)
    user_id: uuid.UUID | None = None  # set only by a manager filing on someone's behalf (leaves.manage); else the caller


class LeaveDecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class LeaveCancelIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class LeaveRequestOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    leave_type_id: uuid.UUID
    leave_type_name: str
    start_date: date
    end_date: date
    days: int
    reason: str
    status: str
    created_by: uuid.UUID
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    decision_note: str | None
    cancelled_at: datetime | None
    created_at: datetime


class LeaveBalanceOut(BaseModel):
    leave_type_id: uuid.UUID
    leave_type_name: str
    paid: bool
    year: int
    total: int
    used: int
    available: int  # total - used (may be negative: approved beyond quota)
