"""Dispatch console proxy (app/api/v1/dispatch.py): pos-service forwards riders/orders calls to delivery-service with a short-lived
tenant-bound service token. A tiny local HTTP server plays delivery-service and verifies the token exactly as delivery-service
does (HMAC chain in app/core/security.py). Needs a migrated Postgres (DATABASE_URL); skipped when none answers."""
import base64
import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

os.environ.setdefault("ENV", "development")

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

SECRET = "s" * 40
SEEN: list[dict] = []


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _go(self):
        tok = self.headers.get("Authorization", "").removeprefix("Bearer ")
        h, b, s = tok.split(".")
        key = hmac.new(SECRET.encode(), b"delivery-link-v1:svc", hashlib.sha256).digest()
        ok = hmac.compare_digest(hmac.new(key, f"{h}.{b}".encode(), hashlib.sha256).digest(), _b64d(s))
        claims = json.loads(_b64d(b))
        n = int(self.headers.get("Content-Length") or 0)
        SEEN.append({"path": self.path, "method": self.command, "sig_ok": ok, "claims": claims, "body": self.rfile.read(n).decode()})
        out = json.dumps([{"id": "r1", "name": "Ravi"}] if "riders" in self.path else {"ok": True}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out)))
        self.end_headers(); self.wfile.write(out)

    do_GET = do_POST = do_PATCH = _go


@pytest.fixture()
def shop(monkeypatch):
    try:
        from app.core.db import engine
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("no migrated Postgres reachable via DATABASE_URL")
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from app.core.config import settings
    from app.main import app
    monkeypatch.setattr(settings, "delivery_service_url", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(settings, "delivery_link_secret", SecretStr(SECRET))
    monkeypatch.setattr(settings, "signup_email_verification", False)
    monkeypatch.setattr(settings, "register_per_ip_per_hour", 100_000)
    monkeypatch.setattr(settings, "register_global_per_hour", 100_000)
    SEEN.clear()
    c = TestClient(app)
    pw = "Test-" + uuid.uuid4().hex[:12] + "!aZ9"
    r = c.post("/api/v1/auth/register-restaurant", json={"restaurant_name": "Dispatch Test", "country": "IN",
              "owner_email": f"dispatch-{uuid.uuid4().hex[:8]}@example.in", "owner_name": "Owner", "owner_password": pw})
    assert r.status_code == 201, r.text
    yield c, {"Authorization": f"Bearer {r.json()['access_token']}"}
    srv.shutdown()


def test_owner_reaches_delivery_service_with_a_valid_tenant_token(shop):
    c, h = shop
    r = c.get("/api/v1/dispatch/riders", headers=h)
    assert r.status_code == 200 and r.json()[0]["name"] == "Ravi"
    seen = SEEN[-1]
    assert seen["path"] == "/api/v1/riders" and seen["sig_ok"] is True
    assert seen["claims"]["aud"] == "svc" and seen["claims"]["exp"] > time.time()
    rid = c.get("/api/v1/auth/me", headers=h).json()["restaurant_id"] if "restaurant_id" in c.get("/api/v1/auth/me", headers=h).json() else None
    if rid:
        assert seen["claims"]["tid"] == rid


def test_post_body_and_status_filter_pass_through_but_other_query_is_dropped(shop):
    c, h = shop
    assert c.get("/api/v1/dispatch/orders?status=ready&evil=1", headers=h).status_code == 200
    assert SEEN[-1]["path"] == "/api/v1/orders?status=ready"
    r = c.post("/api/v1/dispatch/orders/abc/assign", headers=h, json={"rider_id": None})
    assert r.status_code == 200 and json.loads(SEEN[-1]["body"]) == {"rider_id": None}


def test_only_allowlisted_routes_and_signed_in_staff(shop):
    c, h = shop
    n = len(SEEN)
    assert c.get("/api/v1/dispatch/restaurants/x/public-link", headers=h).status_code == 404
    assert c.delete("/api/v1/dispatch/riders", headers=h).status_code == 405
    assert c.post("/api/v1/dispatch/riders/abc", headers=h, json={}).status_code == 404  # POST only on /riders
    assert c.get("/api/v1/dispatch/riders").status_code == 401
    assert len(SEEN) == n  # nothing blocked ever reached delivery-service


def test_unconfigured_secret_answers_503(shop, monkeypatch):
    c, h = shop
    from app.core.config import settings
    monkeypatch.setattr(settings, "delivery_link_secret", SecretStr(""))
    assert c.get("/api/v1/dispatch/riders", headers=h).status_code == 503
