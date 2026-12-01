"""Face check-in v1 API plumbing (docs/FACE_ATTENDANCE.md). Needs a migrated Postgres (DATABASE_URL); skipped when none
answers. Runs the real API with TestClient, like tests/test_leave.py / tests/test_payroll.py.

What this file does NOT prove: a full enroll (front/left/right posed photos) or a positive face match. That needs real,
correctly-posed photos of a consenting person, which this repo has none of. The ArcFace / MiniFASNet pipeline itself was
separately verified by hand against insightface's own bundled sample photos (512-d embeddings, same-photo similarity
1.0, two different people well below the match threshold, a flat printed photo scoring near-zero "real") -- see the
session notes; that check is not automated here because it downloads a ~280MB model on a clean machine."""
import os
import uuid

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
def shop(monkeypatch):
    c = _client()
    from app.core.config import settings
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    owner_email = f"face-owner-{uuid.uuid4().hex[:8]}@example.in"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Face Test", "country": "IN",
                                                         "owner_email": owner_email, "owner_name": "Face Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    owner_h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    waiter_email = f"face-waiter-{uuid.uuid4().hex[:8]}@example.in"
    waiter_pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/users", headers=owner_h,
              json={"email": waiter_email, "full_name": "A Waiter", "password": waiter_pw, "role": "waiter"})
    assert r.status_code == 201, r.text
    waiter_id = r.json()["id"]
    r = c.post("/api/v1/auth/login", json={"email": waiter_email, "password": waiter_pw})
    assert r.status_code == 200, r.text
    waiter_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return c, owner_h, waiter_h, waiter_id


def test_feature_off_by_default_every_face_endpoint_is_a_404(shop):
    c, owner_h, waiter_h, waiter_id = shop
    captures = [{"angle": a, "photo_base64": "Zm9v"} for a in ("front", "left", "right")]
    assert c.get("/api/v1/face/status", headers=waiter_h).status_code == 404
    assert c.post("/api/v1/face/challenge", headers=waiter_h, json={"purpose": "enroll"}).status_code == 404
    # a body that fails Pydantic validation (e.g. no captures at all, or no consent) gets 422 before the endpoint ever
    # runs its own "is this feature on" gate -- a well-shaped body is needed to see that gate's 404 rather than a shape error.
    assert c.post("/api/v1/face/enroll", headers=waiter_h, json={"captures": captures, "consent": True}).status_code == 404
    assert c.post("/api/v1/face/me/reset", headers=waiter_h).status_code == 404
    assert c.post("/api/v1/face/verify", headers=waiter_h, json={}).status_code == 404
    assert c.post(f"/api/v1/face/{waiter_id}/reset", headers=owner_h).status_code == 404


def test_status_when_enabled_not_enrolled(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.get("/api/v1/face/status", headers=waiter_h)
    assert r.status_code == 200
    assert r.json() == {"enrolled": False, "enrolled_at": None, "consented_at": None}


def test_challenge_issues_the_three_enrolment_poses(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.post("/api/v1/face/challenge", headers=waiter_h, json={"purpose": "enroll"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["steps"] == ["front", "left", "right"]
    assert body["expires_in"] == 120
    assert len(body["challenge_id"]) > 20


def test_challenge_rejects_an_unknown_purpose(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.post("/api/v1/face/challenge", headers=waiter_h, json={"purpose": "something_else"})
    assert r.status_code == 422  # pydantic Literal rejects it before the service is even called


def test_enroll_validation_needs_all_three_angles(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    only_front = c.post("/api/v1/face/enroll", headers=waiter_h,
                        json={"challenge_id": "x", "captures": [{"angle": "front", "photo_base64": "Zm9v"}]})
    assert only_front.status_code == 422


def test_enroll_refuses_without_consent(shop, monkeypatch):
    """DPDP Act 2023: enrolling biometric data needs this person's own explicit consent, not an assumed yes."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    captures = [{"angle": a, "photo_base64": "Zm9v"} for a in ("front", "left", "right")]
    no_consent = c.post("/api/v1/face/enroll", headers=waiter_h, json={"captures": captures, "consent": False})
    assert no_consent.status_code == 422
    missing = c.post("/api/v1/face/enroll", headers=waiter_h, json={"captures": captures})
    assert missing.status_code == 422


def test_self_reset_needs_no_manage_permission_but_404s_with_nothing_enrolled(shop, monkeypatch):
    """DPDP Act 2023: a person can withdraw their own consent any time, without asking a manager."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.post("/api/v1/face/me/reset", headers=waiter_h)
    assert r.status_code == 404  # true self-service action, but nothing is enrolled yet


def test_verify_with_nothing_enrolled_is_400(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.post("/api/v1/face/verify", headers=waiter_h, json={"challenge_id": "x", "frames": ["Zm9v"]})
    assert r.status_code == 400


def test_waiter_cannot_reset_anyones_face_only_owner_manager_can(shop, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "face_enabled", True)
    c, owner_h, waiter_h, waiter_id = shop
    assert c.post(f"/api/v1/face/{waiter_id}/reset", headers=waiter_h).status_code == 403
    not_enrolled = c.post(f"/api/v1/face/{waiter_id}/reset", headers=owner_h)
    assert not_enrolled.status_code == 404  # true owner action, but there is nothing to reset yet


def test_clock_in_with_a_face_challenge_while_the_feature_is_off_is_refused_not_silently_ignored(shop):
    """FaceProofIn fields are optional, so an ordinary clock-in (no face fields at all) must still work unchanged --
    that is covered by the existing attendance tests. This checks the other direction: a client that DOES send a face
    challenge id gets a clear error, not a clock-in that silently skipped the check it asked for."""
    c, _owner_h, waiter_h, _waiter_id = shop
    r = c.post("/api/v1/attendance/clock-in", headers=waiter_h,
              json={"face_challenge_id": "whatever", "face_frames": [{"angle": "front", "photo_base64": "Zm9v"}]})
    assert r.status_code == 404
    assert "attendance" not in r.text.lower() or "not available" in r.json()["error"]["message"].lower()
