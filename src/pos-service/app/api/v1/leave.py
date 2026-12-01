"""Staff leave (docs/LEAVES.md). Applying / own requests / own balance needs leaves.apply (every system role); leave
types, everyone's requests and decisions need leaves.manage (owner, manager)."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_perm
from app.core.db import get_db
from app.schemas.leave import (
    LeaveBalanceOut,
    LeaveCancelIn,
    LeaveDecisionIn,
    LeaveRequestIn,
    LeaveRequestOut,
    LeaveTypeIn,
    LeaveTypeOut,
    LeaveTypePatch,
)
from app.services import leave as svc

router = APIRouter(tags=["leave"])
APPLY = require_perm(P.LEAVES_APPLY)
MANAGE = require_perm(P.LEAVES_MANAGE)


@router.get("/leaves/types", response_model=list[LeaveTypeOut])
def list_types(include_inactive: bool = False, p: Principal = Depends(APPLY), db: Session = Depends(get_db)):
    """Active types by default (to apply against); a manager may also see retired ones."""
    return svc.list_types(db, p, include_inactive=include_inactive and p.can(P.LEAVES_MANAGE))


@router.post("/leaves/types", response_model=LeaveTypeOut, status_code=201)
def create_type(data: LeaveTypeIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.create_type(db, p, data)


@router.patch("/leaves/types/{type_id}", response_model=LeaveTypeOut)
def patch_type(type_id: uuid.UUID, data: LeaveTypePatch, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """`is_active: false` retires a type (existing requests / balances are kept; it no longer accepts new applications)."""
    return svc.patch_type(db, p, type_id, data)


@router.post("/leaves/requests", response_model=LeaveRequestOut, status_code=201)
def apply(data: LeaveRequestIn, p: Principal = Depends(APPLY), db: Session = Depends(get_db)):
    """Apply for leave (for the caller, or -- leaves.manage only -- for someone else via `user_id`). 409 leave_overlap."""
    return svc.apply(db, p, data)


@router.get("/leaves/requests/mine", response_model=list[LeaveRequestOut])
def my_requests(status: str | None = None, p: Principal = Depends(APPLY), db: Session = Depends(get_db)):
    return svc.list_mine(db, p, status)


@router.get("/leaves/requests", response_model=list[LeaveRequestOut])
def all_requests(user_id: uuid.UUID | None = None, status: str | None = None, p: Principal = Depends(MANAGE),
                 db: Session = Depends(get_db)):
    return svc.list_all(db, p, user_id=user_id, status=status)


@router.post("/leaves/requests/{request_id}/approve", response_model=LeaveRequestOut)
def approve(request_id: uuid.UUID, data: LeaveDecisionIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """409 already_decided when the request is no longer pending."""
    return svc.decide(db, p, request_id, approve=True, note=data.note)


@router.post("/leaves/requests/{request_id}/reject", response_model=LeaveRequestOut)
def reject(request_id: uuid.UUID, data: LeaveDecisionIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.decide(db, p, request_id, approve=False, note=data.note)


@router.post("/leaves/requests/{request_id}/cancel", response_model=LeaveRequestOut)
def cancel(request_id: uuid.UUID, data: LeaveCancelIn, p: Principal = Depends(APPLY), db: Session = Depends(get_db)):
    """The applicant may cancel their own request (pending or approved); a manager may cancel anyone's. Reverses the
    balance if it was approved. 409 already_decided when already cancelled / rejected."""
    return svc.cancel(db, p, request_id, data.note)


@router.get("/leaves/balance/mine", response_model=list[LeaveBalanceOut])
def my_balance(year: int | None = None, p: Principal = Depends(APPLY), db: Session = Depends(get_db)):
    return svc.my_balance(db, p, year)


@router.get("/leaves/balance/{user_id}", response_model=list[LeaveBalanceOut])
def balance_of(user_id: uuid.UUID, year: int | None = None, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return svc.balance_of(db, p, user_id, year)
