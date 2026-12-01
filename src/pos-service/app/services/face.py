"""Face check-in v1 (docs/FACE_ATTENDANCE.md): enrol, verify, reset. Self-service except reset (ported from the EMS
codebase's app/api/routes/face.py `enroll` / `verify`, trimmed of its admin-notification broadcast -- an audit row is
recorded instead, read like any other through GET /audit-log)."""
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.core import User
from app.models.face import FaceEnrollment, FaceFrame
from app.schemas.face import (
    FaceChallengeOut,
    FaceEnrollIn,
    FaceMatchOut,
    FaceStatusOut,
    FaceVerifyIn,
)
from app.services import audit
from app.services.face_liveness import FRONT, FaceProof, check, issue
from app.services.face_matching import (
    average_embeddings,
    deserialize_embedding,
    is_match,
    serialize_embedding,
)

ENTITY = "face_enrollment"


def _now() -> datetime:
    return datetime.now(UTC)


def _enrollment(db: Session, p) -> FaceEnrollment | None:
    return db.scalar(select(FaceEnrollment).where(FaceEnrollment.restaurant_id == p.restaurant_id, FaceEnrollment.user_id == p.user_id))


def status(db: Session, p) -> FaceStatusOut:
    e = _enrollment(db, p)
    return FaceStatusOut(enrolled=e is not None, enrolled_at=e.enrolled_at if e else None, consented_at=e.consented_at if e else None)


def issue_challenge(db: Session, p, purpose: str) -> FaceChallengeOut:
    token, steps, ttl = issue(db, p.restaurant_id, p.user_id, purpose)
    return FaceChallengeOut(challenge_id=token, steps=steps, expires_in=ttl)


def _refuse_face_on_another_account(db: Session, p, embedding: list[float]) -> None:
    """One face, one account (within the restaurant). Without this, whoever enrols first owns the account's face
    check-ins: someone holding a new joiner's password could enrol their own face there and verify for them."""
    others = db.execute(
        select(FaceEnrollment.user_id, FaceEnrollment.embedding_enc)
        .where(FaceEnrollment.restaurant_id == p.restaurant_id, FaceEnrollment.user_id != p.user_id)
    ).all()
    clash = next((o for o in others if is_match(deserialize_embedding(o.embedding_enc), embedding)[0]), None)
    if clash is None:
        return
    db.rollback()
    audit.record(db, p, "face.enroll_refused", ENTITY, None, {"matches_user_id": str(clash.user_id)})
    db.commit()
    raise HTTPException(409, "This face is already enrolled on another account. Ask the owner or manager for help.")


def enroll(db: Session, p, data: FaceEnrollIn) -> FaceStatusOut:
    """Enrolment is once. Re-enrolling over an existing face would let someone swap in a colleague's face; a genuine
    re-take goes through reset() (owner / manager, face.manage) which clears it first."""
    if _enrollment(db, p) is not None:
        raise HTTPException(409, "Your face is already enrolled. Ask the owner or manager to reset it if it needs re-taking.")
    proof = FaceProof(data.challenge_id, [c.photo_base64 for c in data.captures])
    samples = check(db, p.restaurant_id, p.user_id, proof, "enroll", labels=[c.angle for c in data.captures])
    embedding = average_embeddings([s.embedding for s in samples.values()])
    _refuse_face_on_another_account(db, p, embedding)
    enrolled_at = _now()
    # data.consent is already asserted true by FaceEnrollIn's own validator; consented_at is this moment, not reused
    # from anywhere else, so it always reflects when THIS enrolment's consent was actually given.
    db.add(FaceEnrollment(restaurant_id=p.restaurant_id, user_id=p.user_id, embedding_enc=serialize_embedding(embedding), consented_at=enrolled_at, enrolled_at=enrolled_at))
    # that it happened and when, and that consent was given -- never the face itself (no embedding, no photo stored for audit in v1)
    audit.record(db, p, "face.enroll", ENTITY, None, {"captures": len(data.captures), "consent": True})
    db.commit()
    return FaceStatusOut(enrolled=True, enrolled_at=enrolled_at, consented_at=enrolled_at)


def verify(db: Session, p, data: FaceVerifyIn) -> FaceMatchOut:
    """Checks a live face against the enrolled one. Needs a liveness challenge like every other face check --
    otherwise this would be an oracle for testing photos of someone."""
    e = _enrollment(db, p)
    if not e:
        raise HTTPException(400, "No face enrolled for this account")
    samples = check(db, p.restaurant_id, p.user_id, FaceProof(data.challenge_id, list(data.frames)), "verify")
    matched, _ = is_match(deserialize_embedding(e.embedding_enc), samples[FRONT].embedding)
    # A match is remembered like a check-in's frames, so frames tried here cannot be replayed for attendance later; a
    # mismatch keeps nothing.
    if matched:
        db.commit()
    else:
        db.rollback()
    return FaceMatchOut(is_match=matched)


def reset(db: Session, p, user_id: uuid.UUID) -> None:
    """Owner / manager: clears a user's enrolled face (and its remembered frames) so they can enrol again. Does not
    touch their attendance history."""
    if db.scalar(select(User.id).where(User.id == user_id, User.restaurant_id == p.restaurant_id)) is None:
        raise HTTPException(404, "Staff member not found")
    e = db.scalar(select(FaceEnrollment).where(FaceEnrollment.restaurant_id == p.restaurant_id, FaceEnrollment.user_id == user_id))
    if not e:
        raise HTTPException(404, "This user has no enrolled face")
    db.delete(e)
    db.execute(FaceFrame.__table__.delete().where(FaceFrame.restaurant_id == p.restaurant_id, FaceFrame.user_id == user_id))
    audit.record(db, p, "face.reset", ENTITY, None, {"user_id": str(user_id)})
    db.commit()
