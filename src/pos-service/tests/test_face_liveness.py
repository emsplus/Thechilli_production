"""Pure parts of the liveness challenge (app/services/face_liveness.py), ported from EMS: pose checking, the
mirror-image gap between MAX_FRONT_YAW and MIN_TURN_YAW, frame hashing, step selection. No DB, no ArcFace model."""
import os

os.environ.setdefault("ENV", "development")

from app.services.face_liveness import (
    FRONT,
    LEFT,
    MAX_FRONT_YAW,
    MIN_TURN_CHANGE,
    MIN_TURN_YAW,
    RIGHT,
    _frame_hash,
    _pose_ok,
    _steps_for,
    is_quick,
)


def test_front_pose_ok_within_the_front_band():
    assert _pose_ok(FRONT, 0.0, 0.0)
    assert _pose_ok(FRONT, MAX_FRONT_YAW, 0.0)
    assert _pose_ok(FRONT, -MAX_FRONT_YAW, 0.0)
    assert not _pose_ok(FRONT, MAX_FRONT_YAW + 0.1, 0.0)


def test_left_turn_needs_both_an_absolute_yaw_and_a_real_change_from_front():
    # LEFT = positive yaw (the person's own left, per face_arcface.py's sign convention), RIGHT = negative yaw.
    front_yaw = 2.0
    assert _pose_ok(LEFT, front_yaw + MIN_TURN_YAW + MIN_TURN_CHANGE, front_yaw)
    assert not _pose_ok(LEFT, MIN_TURN_YAW - 1, front_yaw)  # not turned enough yet
    assert not _pose_ok(LEFT, -(MIN_TURN_YAW + MIN_TURN_CHANGE), front_yaw)  # that is a RIGHT turn, not a LEFT one
    assert _pose_ok(RIGHT, -(MIN_TURN_YAW + MIN_TURN_CHANGE), front_yaw)  # the matching RIGHT check accepts it


def test_the_front_and_turn_bands_never_overlap_so_a_photo_and_its_mirror_cannot_both_pass():
    """A mirrored copy of an off-axis photo has the same |yaw| on the other side. If MAX_FRONT_YAW >= MIN_TURN_YAW, one
    picture at exactly that angle plus its mirror would read as both 'front' and 'turned'."""
    assert MAX_FRONT_YAW < MIN_TURN_YAW


def test_frame_hash_is_stable_and_distinguishes_frames():
    a, b = _frame_hash("frame-one"), _frame_hash("frame-one")
    c = _frame_hash("frame-two")
    assert a == b and a != c
    assert len(a) == 64  # sha256 hex


def test_steps_for_enrolment_is_always_all_three_poses():
    assert _steps_for(None, "enroll") == [FRONT, LEFT, RIGHT]


def test_steps_for_attendance_without_quick_check_is_front_plus_one_turn(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "face_quick_check", False)
    steps = _steps_for(None, "attendance")
    assert steps[0] == FRONT and steps[1] in (LEFT, RIGHT) and len(steps) == 2


def test_is_quick_is_exactly_one_front_frame():
    assert is_quick({FRONT: object()})
    assert not is_quick({FRONT: object(), LEFT: object()})
