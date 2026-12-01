"""Staff leave (docs/LEAVES.md).

v1 is WHOLE DAYS only: `days` = every calendar day from start_date to end_date inclusive, no weekend / holiday exclusion,
no half-days. A balance (leave_balances) exists per user per leave type per calendar year of `start_date`, created on
demand with `total` from the type's quota AT THAT TIME (a later quota change never rewrites an existing balance). `used`
only ever moves here, through approving or cancelling a request, so it always equals the sum of that user's days
currently approved for that type and year.

Overlap: at most one PENDING or APPROVED request per user may cover any given day (a rejected / cancelled one does not
block a new application for the same dates)."""
import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import P
from app.models.core import User
from app.models.leave import LeaveBalance, LeaveRequest, LeaveType
from app.schemas.leave import (
    LeaveBalanceOut,
    LeaveRequestIn,
    LeaveRequestOut,
    LeaveTypeIn,
    LeaveTypeOut,
    LeaveTypePatch,
)
from app.services import audit
from app.services.reservations import coded

MAX_DAYS = 90
ENTITY = "leave_request"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------------------------------------------------- types
def _type_or_404(db: Session, p, type_id: uuid.UUID) -> LeaveType:
    t = db.get(LeaveType, type_id)
    if not t or t.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Leave type not found")
    return t


def type_out(t: LeaveType) -> LeaveTypeOut:
    return LeaveTypeOut(id=t.id, name=t.name, paid=t.paid, annual_quota=t.annual_quota, is_active=t.is_active)


def list_types(db: Session, p, *, include_inactive: bool = False) -> list[LeaveTypeOut]:
    stmt = select(LeaveType).where(LeaveType.restaurant_id == p.restaurant_id)
    if not include_inactive:
        stmt = stmt.where(LeaveType.is_active.is_(True))
    rows = db.scalars(stmt.order_by(LeaveType.name)).all()
    return [type_out(t) for t in rows]


def create_type(db: Session, p, data: LeaveTypeIn) -> LeaveTypeOut:
    existing = db.scalar(select(LeaveType).where(LeaveType.restaurant_id == p.restaurant_id, LeaveType.name == data.name))
    if existing:
        raise coded(409, "leave_type_exists", "A leave type with this name already exists")
    t = LeaveType(restaurant_id=p.restaurant_id, name=data.name, paid=data.paid, annual_quota=data.annual_quota)
    db.add(t)
    db.flush()
    audit.record(db, p, "leaves.type_create", "leave_type", t.id, {"name": t.name, "paid": t.paid, "annual_quota": t.annual_quota})
    db.commit()
    return type_out(t)


def patch_type(db: Session, p, type_id: uuid.UUID, data: LeaveTypePatch) -> LeaveTypeOut:
    t = _type_or_404(db, p, type_id)
    before = {"name": t.name, "paid": t.paid, "annual_quota": t.annual_quota, "is_active": t.is_active}
    sent = data.model_dump(exclude_unset=True)
    for k, v in sent.items():
        setattr(t, k, v)
    if sent:
        audit.record(db, p, "leaves.type_edit", "leave_type", t.id, {"before": before, "after": {**before, **sent}})
        db.commit()
    return type_out(t)


# --------------------------------------------------------------------------------------------------------- requests
def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def _request_out(db: Session, r: LeaveRequest, user_names: dict[uuid.UUID, str] | None = None,
                 type_names: dict[uuid.UUID, str] | None = None) -> LeaveRequestOut:
    user_names = user_names if user_names is not None else _names(db, {r.user_id})
    type_names = type_names if type_names is not None else {r.leave_type_id: db.get(LeaveType, r.leave_type_id).name}
    return LeaveRequestOut(
        id=r.id, user_id=r.user_id, user_name=user_names.get(r.user_id, ""), leave_type_id=r.leave_type_id,
        leave_type_name=type_names.get(r.leave_type_id, ""), start_date=r.start_date, end_date=r.end_date, days=r.days,
        reason=r.reason, status=r.status, created_by=r.created_by, decided_by=r.decided_by, decided_at=r.decided_at,
        decision_note=r.decision_note, cancelled_at=r.cancelled_at, created_at=r.created_at)


def _out_many(db: Session, rows: list[LeaveRequest]) -> list[LeaveRequestOut]:
    user_names = _names(db, {r.user_id for r in rows})
    type_names = _names_of_types(db, {r.leave_type_id for r in rows})
    return [_request_out(db, r, user_names, type_names) for r in rows]


def _names_of_types(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(LeaveType.id, LeaveType.name).where(LeaveType.id.in_(ids))).all())


def _overlap_exists(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, start: date, end: date,
                    exclude_id: uuid.UUID | None = None) -> bool:
    stmt = select(LeaveRequest.id).where(
        LeaveRequest.restaurant_id == restaurant_id, LeaveRequest.user_id == user_id,
        LeaveRequest.status.in_(("pending", "approved")),
        LeaveRequest.start_date <= end, LeaveRequest.end_date >= start,
    )
    if exclude_id:
        stmt = stmt.where(LeaveRequest.id != exclude_id)
    return db.scalar(stmt.limit(1)) is not None


def apply(db: Session, p, data: LeaveRequestIn) -> LeaveRequestOut:
    user_id = data.user_id or p.user_id
    if data.user_id and data.user_id != p.user_id and not p.can(P.LEAVES_MANAGE):
        raise HTTPException(403, "Only a manager may apply for someone else")
    t = _type_or_404(db, p, data.leave_type_id)
    if not t.is_active:
        raise HTTPException(422, "This leave type is no longer in use")
    if data.end_date < data.start_date:
        raise HTTPException(422, "The end date is before the start date")
    days = (data.end_date - data.start_date).days + 1
    if days > MAX_DAYS:
        raise HTTPException(422, f"At most {MAX_DAYS} days per request")
    if db.scalar(select(User.id).where(User.id == user_id, User.restaurant_id == p.restaurant_id)) is None:
        raise HTTPException(404, "Staff member not found")
    if _overlap_exists(db, p.restaurant_id, user_id, data.start_date, data.end_date):
        raise coded(409, "leave_overlap", "This overlaps another pending or approved leave request of the same person")
    r = LeaveRequest(restaurant_id=p.restaurant_id, user_id=user_id, leave_type_id=t.id, start_date=data.start_date,
                     end_date=data.end_date, days=days, reason=data.reason, created_by=p.user_id)
    db.add(r)
    db.flush()
    audit.record(db, p, "leaves.apply", ENTITY, r.id, {"user_id": str(user_id), "leave_type_id": str(t.id),
                                                       "start_date": str(r.start_date), "end_date": str(r.end_date), "days": days})
    db.commit()
    return _request_out(db, r)


def _request_or_404(db: Session, p, request_id: uuid.UUID) -> LeaveRequest:
    r = db.get(LeaveRequest, request_id)
    if not r or r.restaurant_id != p.restaurant_id:
        raise HTTPException(404, "Leave request not found")
    return r


def _balance_row(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, leave_type: LeaveType, year: int) -> LeaveBalance:
    b = db.scalar(select(LeaveBalance).where(LeaveBalance.user_id == user_id, LeaveBalance.leave_type_id == leave_type.id,
                                             LeaveBalance.year == year))
    if not b:
        b = LeaveBalance(restaurant_id=restaurant_id, user_id=user_id, leave_type_id=leave_type.id, year=year,
                         total=leave_type.annual_quota or 0, used=0)
        db.add(b)
        db.flush()
    return b


def decide(db: Session, p, request_id: uuid.UUID, *, approve: bool, note: str | None) -> LeaveRequestOut:
    r = _request_or_404(db, p, request_id)
    if r.status != "pending":
        raise coded(409, "already_decided", f"This request is already {r.status}")
    t = db.get(LeaveType, r.leave_type_id)
    r.status = "approved" if approve else "rejected"
    r.decided_by = p.user_id
    r.decided_at = _now()
    r.decision_note = note
    if approve:
        b = _balance_row(db, p.restaurant_id, r.user_id, t, r.start_date.year)
        b.used += r.days
    audit.record(db, p, f"leaves.{'approve' if approve else 'reject'}", ENTITY, r.id,
                {"user_id": str(r.user_id), "days": r.days, "note": note})
    db.commit()
    return _request_out(db, r)


def cancel(db: Session, p, request_id: uuid.UUID, note: str | None) -> LeaveRequestOut:
    r = _request_or_404(db, p, request_id)
    if r.user_id != p.user_id and not p.can(P.LEAVES_MANAGE):
        raise HTTPException(403, "Only the applicant or a manager may cancel this")
    if r.status in ("cancelled", "rejected"):
        raise coded(409, "already_decided", f"This request is already {r.status}")
    was_approved = r.status == "approved"
    if was_approved:
        t = db.get(LeaveType, r.leave_type_id)
        b = _balance_row(db, p.restaurant_id, r.user_id, t, r.start_date.year)
        b.used = max(0, b.used - r.days)
    r.status = "cancelled"
    r.cancelled_at = _now()
    if note:
        r.decision_note = note
    audit.record(db, p, "leaves.cancel", ENTITY, r.id, {"user_id": str(r.user_id), "was_approved": was_approved, "note": note})
    db.commit()
    return _request_out(db, r)


def list_mine(db: Session, p, status: str | None = None) -> list[LeaveRequestOut]:
    stmt = select(LeaveRequest).where(LeaveRequest.restaurant_id == p.restaurant_id, LeaveRequest.user_id == p.user_id)
    if status:
        stmt = stmt.where(LeaveRequest.status == status)
    rows = db.scalars(stmt.order_by(LeaveRequest.created_at.desc())).all()
    return _out_many(db, rows)


def list_all(db: Session, p, *, user_id: uuid.UUID | None = None, status: str | None = None) -> list[LeaveRequestOut]:
    stmt = select(LeaveRequest).where(LeaveRequest.restaurant_id == p.restaurant_id)
    if user_id:
        stmt = stmt.where(LeaveRequest.user_id == user_id)
    if status:
        stmt = stmt.where(LeaveRequest.status == status)
    rows = db.scalars(stmt.order_by(LeaveRequest.created_at.desc())).all()
    return _out_many(db, rows)


def my_balance(db: Session, p, year: int | None = None) -> list[LeaveBalanceOut]:
    return balance_of(db, p, p.user_id, year)


def balance_of(db: Session, p, user_id: uuid.UUID, year: int | None = None) -> list[LeaveBalanceOut]:
    year = year or _now().year
    types = db.scalars(select(LeaveType).where(LeaveType.restaurant_id == p.restaurant_id, LeaveType.is_active.is_(True))
                       .order_by(LeaveType.name)).all()
    balances = {b.leave_type_id: b for b in db.scalars(
        select(LeaveBalance).where(LeaveBalance.user_id == user_id, LeaveBalance.year == year,
                                   LeaveBalance.leave_type_id.in_([t.id for t in types] or [uuid.uuid4()])))}
    out = []
    for t in types:
        b = balances.get(t.id)
        total = b.total if b else (t.annual_quota or 0)
        used = b.used if b else 0
        out.append(LeaveBalanceOut(leave_type_id=t.id, leave_type_name=t.name, paid=t.paid, year=year, total=total,
                                   used=used, available=total - used))
    return out
