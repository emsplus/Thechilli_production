"""Face check-in v1 (docs/FACE_ATTENDANCE.md), ported from the EMS codebase's app/services/face_*.py (same ArcFace /
MiniFASNet pipeline, same liveness-challenge design: a server-issued, single-use, frame-replay-proof challenge). Adapted
to this multi-tenant schema: every table has its own restaurant_id and RLS (app/core/rls.py FACE_TABLES), and the person
is `users.id`, not a separate employees table.

One embedding per user (FaceEnrollment, 1:1 like user_mfa): Fernet-encrypted at rest (app.core.secretbox, the same key as
TOTP secrets) -- never stored or logged in the clear, never returned by any API. Off by default (FACE_ENABLED): this
stores biometric data, so it needs the owner's informed consent and, before it is turned on for real customers, a DPDP
legal review (see docs/FACE_ATTENDANCE.md "Not done / legal")."""
import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, fk, uuid_pk


class FaceEnrollment(Base, TimestampMixin):
    """The enrolled face of one user. `embedding_enc` is the 512-d ArcFace embedding (averaged over the enrolment's
    front/left/right captures), JSON-encoded then Fernet-encrypted. `full_check_always` / `full_check_until`: this person
    must do the head-turn challenge every time, or until this instant (set after a doubtful or failed quick check, or by
    the owner/manager -- services/face_liveness.py)."""
    __tablename__ = "face_enrollments"
    __table_args__ = (UniqueConstraint("user_id"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    embedding_enc: Mapped[str] = mapped_column(String(4000))
    # DPDP Act 2023: biometric data needs this person's own explicit, informed consent before it is stored (the consent
    # text they were shown is docs/FACE_ATTENDANCE.md "Consent text"; services/face.py refuses to enrol without it).
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    full_check_always: Mapped[bool] = mapped_column(default=False, server_default="false")
    full_check_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FaceChallenge(Base):
    """One server-issued liveness challenge (app/services/face_liveness.py): which poses to show, in which order; only a
    hash of the token is stored; single-use (`used_at`); expires within minutes."""
    __tablename__ = "face_challenges"
    __table_args__ = (Index("ix_face_challenges_user", "user_id"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(20))
    steps: Mapped[list[str]] = mapped_column(ARRAY(String(10)))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FaceFrame(Base):
    """A frame a face check has already accepted for this user: its hash and its ArcFace embedding, so a frame sent
    again (byte for byte, or re-encoded) is refused as a replay (app/services/face_liveness.py `_refuse_replays`)."""
    __tablename__ = "face_frames"
    __table_args__ = (UniqueConstraint("user_id", "frame_sha256", name="uq_face_frame_user_hash"),
                      Index("ix_face_frames_user", "user_id"))
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = fk("restaurants")
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(20))
    frame_sha256: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(ARRAY(Float))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


NEW_TABLES = ("face_enrollments", "face_challenges", "face_frames")
