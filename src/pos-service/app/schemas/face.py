"""Face check-in v1 (docs/FACE_ATTENDANCE.md), ported from the EMS codebase's app/schemas/face.py."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

# One captured frame: a JPEG data URL from the browser, well under this at 720 px wide.
Frame = Annotated[str, StringConstraints(max_length=4_000_000)]


class FaceCapture(BaseModel):
    angle: str = Field(description="'front', 'left', or 'right' -- which enrolment step this capture is")
    photo_base64: Frame

    @field_validator("angle")
    @classmethod
    def check_angle(cls, v: str) -> str:
        if v not in {"front", "left", "right"}:
            raise ValueError("angle must be one of: front, left, right")
        return v


class FaceEnrollIn(BaseModel):
    challenge_id: str | None = Field(default=None, max_length=128)
    captures: list[FaceCapture] = Field(max_length=3)
    # DPDP Act 2023: biometric data needs this person's own explicit, informed consent, given at enrolment time -- not
    # assumed from using the app. Must literally be `true`; the consent text shown to them is docs/FACE_ATTENDANCE.md.
    consent: bool = Field(description="must be true: the person was shown the consent text and agreed")

    @field_validator("captures")
    @classmethod
    def check_captures(cls, v: list[FaceCapture]) -> list[FaceCapture]:
        angles = {c.angle for c in v}
        if not {"front", "left", "right"}.issubset(angles):
            raise ValueError("enrolment requires a front, left, and right capture")
        return v

    @field_validator("consent")
    @classmethod
    def check_consent(cls, v: bool) -> bool:
        if not v:
            raise ValueError("consent is required before a face can be enrolled")
        return v


class FaceStatusOut(BaseModel):
    enrolled: bool
    enrolled_at: datetime | None = None
    consented_at: datetime | None = None


class FaceChallengeIn(BaseModel):
    purpose: Literal["enroll", "attendance", "verify"]


class FaceChallengeOut(BaseModel):
    challenge_id: str
    steps: list[str]  # the poses to show, in order: "front", then "left"/"right" -- the person's own sides
    expires_in: int


class FaceVerifyIn(BaseModel):
    challenge_id: str | None = Field(default=None, max_length=128)
    frames: list[Frame] = Field(default_factory=list, max_length=3)


class FaceProofIn(BaseModel):
    """Mixed into attendance clock-in / clock-out: the answer to a face challenge. Optional, so a plain button clock-in
    (no face check) keeps working unchanged -- this adds a face-verified alternative, it does not replace the button.

    face_frames carries each capture's angle alongside its photo (like FaceEnrollIn.captures), not a bare list of
    photos relying on submission order to match the challenge's own step order: the waiter app already has the angle
    for every frame it captures (it must, to show "turn left" / "turn right"), so sending it is both what the client
    naturally has and what lets face_labels() below hand an explicit order to face_liveness.check(), the same way
    enrolment already does -- rather than trusting that a list position always lines up with the challenge's steps."""
    face_challenge_id: str | None = Field(default=None, max_length=128)
    face_frames: list[FaceCapture] = Field(default_factory=list, max_length=3)

    def face_proof(self):
        from app.services.face_liveness import FaceProof

        return FaceProof(self.face_challenge_id, [c.photo_base64 for c in self.face_frames]) if self.face_challenge_id else None

    def face_labels(self) -> list[str] | None:
        return [c.angle for c in self.face_frames] if self.face_frames else None


class FaceMatchOut(BaseModel):
    # Yes/no only: the raw similarity score would be a graded signal for tuning a spoof image towards the threshold,
    # one try at a time.
    is_match: bool
