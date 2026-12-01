"""Attendance clock-in/out with an embedded face proof (app/services/attendance.py _verify_face_if_given,
app/schemas/face.py FaceProofIn). Regression coverage for two bugs a code review caught after the fact:

1. face_frames must accept the same {angle, photo_base64} shape the waiter app actually sends (FaceCheckSheet.tsx /
   attendanceCore.ts), not a bare list of base64 strings -- the original schema rejected every real client payload
   with a 422 before attendance ever ran, so face-verified clock-in could never have worked end to end.
2. A client_uuid replay (lost response, offline queue retry) must not re-spend the single-use face challenge: the
   face check only runs once, on the request that actually creates the record.

Needs a migrated Postgres (DATABASE_URL); skipped when none answers. Runs the real API with TestClient, like
tests/test_face_api.py. The ArcFace/liveness pipeline itself is stubbed out here (monkeypatched) -- this file is
about the plumbing around it, not re-proving the ML, which test_face_matching.py / test_face_liveness.py already
cover, and which needs real photos this repo does not have (see docs/FACE_ATTENDANCE.md)."""
import os
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from sqlalchemy import text


def _client():
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    from app.main import app
    return TestClient(app)


@pytest.fixture()
def enrolled_shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    monkeypatch.setattr(settings, "face_enabled", True)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    owner_email = f"faceproof-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Face Proof Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = c.get("/api/v1/auth/me", headers=owner_h).json()
    owner_id = me["id"]

    # A fake enrollment (bypassing real ArcFace enrolment -- that needs real posed photos, see module docstring):
    # whatever embedding analyze_face() is stubbed to return below must match this one via is_match().
    from app.core.db import SessionLocal
    from app.models.face import FaceEnrollment
    from app.services.face_matching import serialize_embedding
    embedding = [1.0] + [0.0] * 511
    db = SessionLocal()
    try:
        from app.models.core import User
        u = db.get(User, uuid.UUID(owner_id))
        db.add(FaceEnrollment(restaurant_id=u.restaurant_id, user_id=u.id, embedding_enc=serialize_embedding(embedding),
                              consented_at=datetime.now(UTC)))
        db.commit()
    finally:
        db.close()

    def fake_check(db, restaurant_id, user_id, proof, purpose, labels=None):
        # Proves face_proof()/face_labels() actually reached here with the right shape: a real {angle,...} capture,
        # not a raw string, and the challenge_id/photo this test sent, not something lost in schema conversion.
        assert proof is not None and proof.challenge_id == "ch-1"
        assert proof.frames == ["Zm9v"]
        assert labels == ["front"]
        return {"front": SimpleNamespace(embedding=embedding, yaw=0.0, faces=1, real=0.95)}

    monkeypatch.setattr("app.services.face_liveness.check", fake_check)
    return c, owner_h


def test_a_well_shaped_face_proof_reaches_face_liveness_check_and_clocks_in(enrolled_shop):
    """The actual regression: face_frames as {angle, photo_base64} (what the waiter app sends) used to 422 before
    attendance ever ran; now it reaches fake_check (which asserts the shape) and the clock-in succeeds."""
    c, owner_h = enrolled_shop
    r = c.post("/api/v1/attendance/clock-in", headers=owner_h,
              json={"face_challenge_id": "ch-1", "face_frames": [{"angle": "front", "photo_base64": "Zm9v"}]})
    assert r.status_code == 201, r.text
    assert r.json()["open"] is True


def test_a_replayed_clock_in_does_not_spend_the_face_challenge_again(enrolled_shop, monkeypatch):
    """A lost-response retry (same client_uuid) of an already-successful face clock-in must replay the existing
    record, not re-run the (single-use) face check and fail with a stale-challenge error."""
    c, owner_h = enrolled_shop
    calls = {"n": 0}

    def counting_check(db, restaurant_id, user_id, proof, purpose, labels=None):
        calls["n"] += 1
        return {"front": SimpleNamespace(embedding=[1.0] + [0.0] * 511, yaw=0.0, faces=1, real=0.95)}
    monkeypatch.setattr("app.services.face_liveness.check", counting_check)

    client_uuid = str(uuid.uuid4())
    body = {"client_uuid": client_uuid, "face_challenge_id": "ch-2", "face_frames": [{"angle": "front", "photo_base64": "Zm9v"}]}
    r1 = c.post("/api/v1/attendance/clock-in", headers=owner_h, json=body)
    assert r1.status_code == 201, r1.text
    assert calls["n"] == 1

    r2 = c.post("/api/v1/attendance/clock-in", headers=owner_h, json=body)  # the exact same request again
    assert r2.status_code == 200, r2.text  # a replay, not a new record
    assert r2.json() == r1.json()
    assert calls["n"] == 1  # not re-verified: the replay was recognised before the face check ran
