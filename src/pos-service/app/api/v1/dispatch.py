"""Dispatch console proxy: riders + the delivery orders board of delivery-service (its app/api/v1/admin.py), for owner / manager staff.

web-business-admin sits on its own isolated network (pos_bff) and can reach pos-service only, so the browser asks pos-service and
pos-service -- which is on the same network as delivery-service -- forwards. Only the routes in ALLOWED ever leave this service.
The caller must hold `delivery.manage` and the tenant must have the delivery feature; the tenant id in the short-lived service token
is the caller's own (never taken from the request), so a restaurant can only ever see its own riders and orders.

Token: same shape and key derivation as delivery-service app/core/security.py (make_link_token / _link_key):
b64url(header).b64url(payload).b64url(sig), header {"alg":"HS256","kid"}, sig = HMAC-SHA256(key, header_b64 + "." + payload_b64),
key = HMAC-SHA256(root secret, "delivery-link-v1:" + aud). The token lives 2 minutes, is never returned, logged or cached."""
import base64
import hashlib
import hmac
import json
import logging
import re
import time
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.api.deps import P, Principal, require_feature, require_perm
from app.core.config import settings

log = logging.getLogger("app.dispatch")
router = APIRouter(prefix="/dispatch", tags=["dispatch"], dependencies=[Depends(require_feature("delivery"))])

_SEG = "[^/]+"
ALLOWED = [
    ("GET", re.compile(r"^/riders$")), ("POST", re.compile(r"^/riders$")), ("PATCH", re.compile(rf"^/riders/{_SEG}$")),
    ("GET", re.compile(r"^/orders$")), ("GET", re.compile(rf"^/orders/{_SEG}$")),
    ("POST", re.compile(rf"^/orders/{_SEG}/assign$")), ("POST", re.compile(rf"^/orders/{_SEG}/otp/reset$")),
    ("POST", re.compile(rf"^/orders/{_SEG}/override-deliver$")), ("POST", re.compile(rf"^/orders/{_SEG}/cancel$")),
]
QUERY_ALLOWED = {"status"}  # GET /orders?status= is all the board uses
MAX_BODY = 8192


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def mint_token(restaurant_id: str, ttl: int = 120) -> str:
    secret = settings.delivery_link_secret.get_secret_value()
    if len(secret) < 32:
        raise HTTPException(503, "Dispatch is not configured on this server (DELIVERY_LINK_SECRET)")
    key = hmac.new(secret.encode(), b"delivery-link-v1:svc", hashlib.sha256).digest()
    head = _b64(json.dumps({"alg": "HS256", "kid": settings.delivery_link_kid}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"tid": restaurant_id, "aud": "svc", "exp": int(time.time()) + ttl, "jti": str(uuid.uuid4())},
                           separators=(",", ":")).encode())
    sig = hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(sig)}"


async def _forward(request: Request, path: str, p: Principal) -> JSONResponse:
    method = request.method
    path = "/" + path.strip("/")
    if not any(m == method and rx.match(path) for m, rx in ALLOWED):
        raise HTTPException(404, "Unknown dispatch route")
    base = settings.delivery_service_url.rstrip("/")
    if not base:
        raise HTTPException(503, "Dispatch is not connected to the delivery service")
    content = None
    if method != "GET":
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "Request body too large")
        if raw:
            try:
                json.loads(raw)
            except ValueError:
                raise HTTPException(400, "Malformed request body")
            content = raw
    params = {k: v for k, v in request.query_params.items() if k in QUERY_ALLOWED and len(v) <= 40}
    headers = {"Authorization": f"Bearer {mint_token(str(p.restaurant_id))}", "Accept": "application/json"}
    if content is not None:
        headers["Content-Type"] = "application/json"
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as c:
            r = await c.request(method, f"{base}/api/v1{path}", params=params, content=content, headers=headers)
    except httpx.HTTPError as e:
        log.warning("dispatch %s %s failed: %s", method, path, type(e).__name__)  # class only: never the URL or headers
        raise HTTPException(502, "Cannot reach the delivery service") from None
    try:
        data = r.json() if r.content else None
    except ValueError:
        data = {"detail": r.text[:500]}
    return JSONResponse(data, status_code=r.status_code, headers={"Cache-Control": "no-store"})


@router.get("/{path:path}")
async def dispatch_get(path: str, request: Request, p: Principal = Depends(require_perm(P.DELIVERY_MANAGE))):
    return await _forward(request, path, p)


@router.post("/{path:path}")
async def dispatch_post(path: str, request: Request, p: Principal = Depends(require_perm(P.DELIVERY_MANAGE))):
    return await _forward(request, path, p)


@router.patch("/{path:path}")
async def dispatch_patch(path: str, request: Request, p: Principal = Depends(require_perm(P.DELIVERY_MANAGE))):
    return await _forward(request, path, p)
