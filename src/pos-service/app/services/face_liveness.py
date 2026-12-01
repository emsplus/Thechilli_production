"""Server-side face liveness, ported from the EMS codebase's app/services/face_liveness.py (same design, adapted to this
multi-tenant schema: a `User` instead of a separate employees table, and the "must do the head-turn challenge" flags
live on FaceEnrollment, restaurant_id-scoped like every other table here).

The browser's own blink/turn check is guidance for the person, nothing more -- anyone can skip it and post a photo.
What the server trusts is this:

  1. POST /face/challenge issues a challenge: a random, unguessable token (only its SHA-256 is stored), bound to this
     user and this purpose, valid for CHALLENGE_TTL, with the poses to show -- straight on, then a turn to a side
     picked at random.
  2. The frames come back with the token. The challenge is consumed in one atomic UPDATE (unused, unexpired, theirs,
     this purpose) before anything else is looked at, so it works once: a replayed or a raced second request finds
     nothing. A failed attempt burns it too -- every try needs a fresh challenge.
  3. Every frame goes through the real models: ArcFace for who it is, the 3D landmark model for where the head
     points. Each frame must show the pose asked for, the turn must be a real change from the straight-on frame, every
     frame must be the same person, and no frame may be sent twice.
  4. No frame may be one already accepted for this user (app/models/face.py FaceFrame): not the same bytes, and not
     the same picture re-encoded (near-identical ArcFace embedding). A fresh challenge with frames saved from an
     earlier check is a replay, not a live face.

A printed photo or a single stolen picture can't turn its head on request. What this does not stop -- a video of the
person turning both ways, or a deepfake -- is a real remaining risk (docs/FACE_ATTENDANCE.md).

The quick check. A check-in is usually one straight-on frame, judged by the passive anti-spoofing models
(app/services/face_antispoof.py) on top of everything above. The server alone decides, when it issues the challenge,
whether the head turn is asked for: always for someone flagged `full_check_always`, or while `full_check_until` runs;
at random for FACE_SPOT_CHECK_RATE of checks (that choice sticks for SPOT_CHECK_HOLD); whenever the anti-spoofing
models aren't available. A quick frame passes only with a clearly live score, one face in the picture and a clear
match. A doubtful one is answered 428 ("turn your head") and the person does the head-turn check for DOUBT_HOLD; a
frame that is plainly a photo is refused, and SPOOF_HOLD follows."""
import hashlib
import logging
import random
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.face import FaceChallenge, FaceEnrollment, FaceFrame
from app.services import abuse
from app.services.face_matching import cosine_similarity

log = logging.getLogger("pos.face")

CHALLENGE_TTL = timedelta(seconds=120)
MAX_CHALLENGES_PER_MINUTE = 10  # per user, not per address: a whole restaurant checks in from one Wi-Fi at 9 AM
PURPOSES = {"enroll", "attendance", "verify"}

# Steps are the person's own sides -- what they are told on screen. The camera frame is not mirrored, so a turn to
# their own left shows as positive yaw (app/services/face_arcface.py).
FRONT, LEFT, RIGHT = "front", "left", "right"

# Degrees. MAX_FRONT_YAW < MIN_TURN_YAW on purpose: a mirrored copy of a photo has the same |yaw| on the other side and
# still matches as the same person, so if the two bands met, one picture taken slightly off-axis plus its mirror image
# would pass as "front" and "turned". With a gap between them, no picture-and-mirror pair can be both.
MAX_FRONT_YAW = 12.0
MIN_TURN_YAW = 15.0
MIN_TURN_CHANGE = 15.0
SAME_PERSON_SIMILARITY = 0.35  # a turned face of the same person still scores well above unrelated people (<0.3)
REMEMBERED_FRAMES = 400  # accepted frames kept per user for the replay check; enrolment frames are kept for good

QUICK_PURPOSES = {"attendance"}
SPOT_CHECK_HOLD = timedelta(minutes=10)
DOUBT_HOLD = timedelta(hours=2)
SPOOF_HOLD = timedelta(hours=24)
_rng = random.SystemRandom()

NEEDS_HEAD_TURN = "One more step: please turn your head when asked, to finish the face check."


@dataclass
class FaceProof:
    """What a check-in or a verify sends: the challenge token and one frame per step."""
    challenge_id: str | None
    frames: list[str]


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _enrollment(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID) -> FaceEnrollment | None:
    return db.scalar(select(FaceEnrollment).where(FaceEnrollment.restaurant_id == restaurant_id, FaceEnrollment.user_id == user_id))


def _full_check_until(enrollment: FaceEnrollment, hold: timedelta, why: str) -> None:
    until = _now() + hold
    if enrollment.full_check_until is None or enrollment.full_check_until < until:
        enrollment.full_check_until = until
    log.warning("face head-turn check required user=%s until=%s why=%s", enrollment.user_id, until.isoformat(), why)


def _quick_allowed(enrollment: FaceEnrollment | None, purpose: str) -> bool:
    from app.services.face_antispoof import _load

    if purpose not in QUICK_PURPOSES or not settings.face_quick_check or (enrollment and enrollment.full_check_always):
        return False
    if enrollment and enrollment.full_check_until and enrollment.full_check_until > _now():
        return False
    if not _load():
        return False
    if _rng.random() < settings.face_spot_check_rate:
        if enrollment:
            _full_check_until(enrollment, SPOT_CHECK_HOLD, "spot check")
        return False
    return True


def _steps_for(enrollment: FaceEnrollment | None, purpose: str) -> list[str]:
    if purpose == "enroll":
        return [FRONT, LEFT, RIGHT]
    if _quick_allowed(enrollment, purpose):
        return [FRONT]
    return [FRONT, secrets.choice([LEFT, RIGHT])]


def is_quick(samples: dict) -> bool:
    return list(samples) == [FRONT]


def doubt(db: Session, enrollment: FaceEnrollment | None, why: str) -> HTTPException:
    """A quick check the server won't accept on one frame: head turn from now on, for a while. The request fails, so
    nothing it added (the frame it would have remembered) is kept. (`enrollment` is only None if this is ever reached
    without one -- it should not be, since attendance/verify requires an enrollment first; guarded all the same.)"""
    db.rollback()
    if enrollment:
        _full_check_until(enrollment, DOUBT_HOLD, why)
    db.commit()
    return HTTPException(428, NEEDS_HEAD_TURN)


def issue(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, purpose: str) -> tuple[str, list[str], int]:
    if purpose not in PURPOSES:
        raise HTTPException(400, "Unknown face check.")
    now = _now()
    db.execute(delete(FaceChallenge).where(FaceChallenge.expires_at < now - timedelta(hours=1)))  # housekeeping
    # abuse.hit is one atomic upsert in its own session, unlike a SELECT COUNT then a separate INSERT here: concurrent
    # requests (several tabs, a retry storm) could otherwise all read the same pre-insert count, all pass, and all
    # issue a challenge, letting this per-minute limit be exceeded under load.
    abuse.throttle([(f"face:challenge:{user_id}", MAX_CHALLENGES_PER_MINUTE)], window=timedelta(minutes=1), what="face checks started")
    token = secrets.token_urlsafe(32)
    steps = _steps_for(_enrollment(db, restaurant_id, user_id), purpose)
    db.add(FaceChallenge(restaurant_id=restaurant_id, user_id=user_id, purpose=purpose, steps=steps, token_hash=_hash(token), expires_at=now + CHALLENGE_TTL))
    db.commit()
    return token, steps, int(CHALLENGE_TTL.total_seconds())


def _consume(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, token: str, purpose: str) -> list[str]:
    now = _now()
    steps = db.execute(
        update(FaceChallenge)
        .where(FaceChallenge.token_hash == _hash(token), FaceChallenge.restaurant_id == restaurant_id, FaceChallenge.user_id == user_id,
              FaceChallenge.purpose == purpose, FaceChallenge.used_at.is_(None), FaceChallenge.expires_at > now)
        .values(used_at=now)
        .returning(FaceChallenge.steps)
    ).scalar_one_or_none()
    db.commit()  # committed at once: the challenge stays spent even if the check below fails
    if steps is None:
        raise HTTPException(400, "That face check has expired or was already used. Please start it again.")
    return list(steps)


def _refuse(detail: str) -> HTTPException:
    return HTTPException(400, detail)


def _pose_ok(step: str, yaw: float, front_yaw: float) -> bool:
    if step == FRONT:
        return abs(yaw) <= MAX_FRONT_YAW
    sign = 1.0 if step == LEFT else -1.0
    return sign * yaw >= MIN_TURN_YAW and sign * (yaw - front_yaw) >= MIN_TURN_CHANGE


def _frame_hash(frame: str) -> str:
    return hashlib.sha256(frame.encode()).hexdigest()


def _refuse_replays(db: Session, user_id: uuid.UUID, frames: list[str], samples: dict) -> None:
    hashes = [_frame_hash(f) for f in frames]
    seen = db.scalar(select(func.count(FaceFrame.id)).where(FaceFrame.user_id == user_id, FaceFrame.frame_sha256.in_(hashes)))
    replay = bool(seen)
    if not replay:
        past = db.scalars(select(FaceFrame.embedding).where(FaceFrame.user_id == user_id)).all()
        replay = any(cosine_similarity(sample.embedding, old) >= settings.face_replay_similarity for sample in samples.values() for old in past)
    if replay:
        log.warning("face replay refused user=%s", user_id)
        raise _refuse("These look like photos from an earlier face check. Please take a fresh one with your camera.")


def _remember(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, purpose: str, frames: list[str], order: list[str], samples: dict) -> None:
    """Added to the caller's transaction: only frames of a check that went through are kept."""
    for step, frame in zip(order, frames):
        db.add(FaceFrame(restaurant_id=restaurant_id, user_id=user_id, purpose=purpose, frame_sha256=_frame_hash(frame), embedding=list(samples[step].embedding)))
    keep = (select(FaceFrame.id).where(FaceFrame.user_id == user_id, FaceFrame.purpose != "enroll")
           .order_by(FaceFrame.created_at.desc()).limit(REMEMBERED_FRAMES))
    db.execute(delete(FaceFrame).where(FaceFrame.user_id == user_id, FaceFrame.purpose != "enroll", FaceFrame.id.not_in(keep)))


def check(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, proof: FaceProof | None, purpose: str, labels: list[str] | None = None) -> dict:
    """Consumes the challenge and verifies the frames. Returns the analysed samples, keyed by step, for the caller's
    own matching (the front frame against the enrolled face). A quick check (one straight-on frame) that fails for
    any reason means the head turn next."""
    if proof is None or not proof.challenge_id:
        raise _refuse("This app can't run the face check. Please reload and try again.")
    steps = _consume(db, restaurant_id, user_id, proof.challenge_id, purpose)
    if steps == [FRONT]:
        try:
            return _check_frames(db, restaurant_id, user_id, proof, purpose, steps, steps)
        except HTTPException as exc:
            if exc.status_code != 428:
                db.rollback()  # any failed quick check: the head turn next, so retrying a photo gets nowhere
                enrollment = _enrollment(db, restaurant_id, user_id)
                if enrollment:
                    _full_check_until(enrollment, DOUBT_HOLD, f"quick check failed: {exc.detail}")
                db.commit()
            raise
    return _check_frames(db, restaurant_id, user_id, proof, purpose, steps, labels if labels is not None else steps)


def _check_frames(db: Session, restaurant_id: uuid.UUID, user_id: uuid.UUID, proof: FaceProof, purpose: str, steps: list[str], order: list[str]) -> dict:
    from app.services.face_arcface import analyze_face

    if len(proof.frames) != len(steps) or sorted(order) != sorted(steps):
        raise _refuse("The face check did not get the photos it asked for. Please try again.")
    if len({hashlib.sha256(f.encode()).digest() for f in proof.frames}) != len(proof.frames):
        raise _refuse("The same photo was sent twice. Please try again.")

    samples = {step: analyze_face(frame) for step, frame in zip(order, proof.frames)}
    front = samples[FRONT]
    for step, sample in samples.items():
        if not _pose_ok(step, sample.yaw, front.yaw):
            wanted = "look straight at the camera" if step == FRONT else f"turn your head to your {step}"
            raise _refuse(f"The face check did not see you {wanted}. Please try again.")
        if step != FRONT and cosine_similarity(front.embedding, sample.embedding) < SAME_PERSON_SIMILARITY:
            raise _refuse("The photos don't show the same person. Please try again.")
    if steps == [FRONT]:
        real = front.real
        log.info("face quick check user=%s real=%s faces=%d", user_id, "n/a" if real is None else f"{real:.3f}", front.faces)
        if real is not None and real < settings.face_spoof_refuse:
            db.rollback()
            enrollment = _enrollment(db, restaurant_id, user_id)
            if enrollment:
                _full_check_until(enrollment, SPOOF_HOLD, f"looks like a photo (real={real:.3f})")
            db.commit()
            raise HTTPException(428, "This looks like a photo or a screen, not you in front of the camera. Please turn your head when asked to finish the check.")
        enrollment = _enrollment(db, restaurant_id, user_id)
        if real is None or real < settings.face_quick_min_real:
            raise doubt(db, enrollment, "liveness score unsure" if real is not None else "liveness not measured")
        if front.faces > 1:
            raise doubt(db, enrollment, f"{front.faces} faces in the frame")
    _refuse_replays(db, user_id, proof.frames, samples)
    _remember(db, restaurant_id, user_id, purpose, proof.frames, order, samples)
    return samples
