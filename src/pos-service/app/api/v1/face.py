"""Face check-in v1 (docs/FACE_ATTENDANCE.md). Enrolling / verifying the caller's own face needs face.enroll (every
system role); resetting anyone's needs face.manage (owner, manager). The whole feature is a 404 while FACE_ENABLED is
off (default: biometric data needs the owner's consent flow and legal review first, see docs/FACE_ATTENDANCE.md)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_perm
from app.core.config import settings
from app.core.db import get_db
from app.schemas.face import (
    FaceChallengeIn,
    FaceChallengeOut,
    FaceEnrollIn,
    FaceMatchOut,
    FaceStatusOut,
    FaceVerifyIn,
)
from app.services import face as svc

router = APIRouter(tags=["face"])
ENROLL = require_perm(P.FACE_ENROLL)
MANAGE = require_perm(P.FACE_MANAGE)


def _gate() -> None:
    if not settings.face_enabled:
        raise HTTPException(404, "Not found")


@router.get("/face/status", response_model=FaceStatusOut)
def status(p: Principal = Depends(ENROLL), db: Session = Depends(get_db)):
    _gate()
    return svc.status(db, p)


@router.post("/face/challenge", response_model=FaceChallengeOut)
def challenge(data: FaceChallengeIn, p: Principal = Depends(ENROLL), db: Session = Depends(get_db)):
    """A fresh, single-use liveness challenge: the poses to show, valid for two minutes."""
    _gate()
    return svc.issue_challenge(db, p, data.purpose)


@router.post("/face/enroll", response_model=FaceStatusOut, status_code=201)
def enroll(data: FaceEnrollIn, p: Principal = Depends(ENROLL), db: Session = Depends(get_db)):
    """409 when already enrolled (ask the owner / manager to reset it first) or when this face matches another
    account's enrolled face in this restaurant."""
    _gate()
    return svc.enroll(db, p, data)


@router.post("/face/verify", response_model=FaceMatchOut)
def verify(data: FaceVerifyIn, p: Principal = Depends(ENROLL), db: Session = Depends(get_db)):
    """Checks a live face against the caller's own enrolled one. 400 when nothing is enrolled yet."""
    _gate()
    return svc.verify(db, p, data)


@router.post("/face/me/reset", status_code=204)
def reset_self(p: Principal = Depends(ENROLL), db: Session = Depends(get_db)):
    """DPDP Act 2023: a person can withdraw consent for their own biometric data at any time, without needing the
    owner or manager -- this is that: it deletes the caller's own enrolled face (and its remembered frames). They may
    enrol again later; their attendance history is untouched. Registered above /face/{user_id}/reset: user_id is a
    UUID path param, so "me" must be matched here first or it 422s against that route instead of reaching this one."""
    _gate()
    svc.reset(db, p, p.user_id)


@router.post("/face/{user_id}/reset", status_code=204)
def reset(user_id: uuid.UUID, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    """Clears a user's enrolled face so they can enrol again (a genuine re-take, a left phone, a face that no longer
    passes). Their attendance history is untouched."""
    _gate()
    svc.reset(db, p, user_id)
