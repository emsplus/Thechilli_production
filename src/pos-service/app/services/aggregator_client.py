"""Client for aggregator-service (Swiggy / Zomato style marketplace integrations), same scheme as
payments_client.py / docs/PAYMENTS_INTEGRATION.md's pattern: a fresh tenant-bound HS256 JWT minted per call, the
tenant is ALWAYS an argument (never taken from a header), and pos-service never stores aggregator-service's data
locally - these calls are a thin forward-and-return proxy. web-business-admin's `aggregatorApi.ts` is the one
caller; its comment documents the wiring this client exists to satisfy.

Two failure classes, same reasoning as payments_client.py:
* `AggregatorUnavailable`: outcome unknown (connection refused, timeout, 5xx, bad answer, or our own credentials are
  rejected). The caller should retry / tell the owner to try again.
* `AggregatorRejected`: aggregator-service answered 4xx. Definite: the request was invalid or conflicts.
"""
from __future__ import annotations

import time
import uuid
from typing import Protocol

import httpx
import jwt

from app.core.config import settings


class AggregatorError(Exception):
    pass


class AggregatorUnavailable(AggregatorError):
    """Outcome unknown: do not assume the call did not happen."""


class AggregatorRejected(AggregatorError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


def tenant_id_for(restaurant_id: uuid.UUID) -> str:
    """aggregator-service tenant ids match ^[a-z0-9]+(-[a-z0-9]+)*$, at most 32 chars: the restaurant UUID without
    hyphens (32 lowercase hex chars), same convention as payments_client.tenant_id_for."""
    return restaurant_id.hex


def is_configured() -> bool:
    return bool(settings.aggregator_service_url.strip()
               and len(settings.aggregator_jwt_secret.get_secret_value().encode()) >= 32)


def mint_token(tenant_id: str, now: float | None = None) -> str:
    now = time.time() if now is None else now
    claims = {"tid": tenant_id, "aud": settings.aggregator_jwt_audience, "iat": int(now),
              "exp": int(now) + settings.aggregator_token_ttl_seconds}
    if settings.aggregator_jwt_issuer:
        claims["iss"] = settings.aggregator_jwt_issuer
    return jwt.encode(claims, settings.aggregator_jwt_secret.get_secret_value(), algorithm="HS256")


class AggregatorClient(Protocol):
    # ---- store mappings
    def list_store_mappings(self, tenant_id: str) -> list[dict]: ...

    def create_store_mapping(self, tenant_id: str, body: dict) -> dict: ...

    # ---- menu mappings / sync / availability
    def unmapped_items(self, tenant_id: str, outlet_id: str, provider: str) -> list[dict]: ...

    def map_menu_item(self, tenant_id: str, body: dict) -> dict: ...

    def menu_sync(self, tenant_id: str, body: dict) -> dict: ...

    def set_availability(self, tenant_id: str, body: dict) -> dict: ...

    # ---- orders queue
    def list_orders(self, tenant_id: str, status: str | None, pos_state: str | None) -> list[dict]: ...

    def get_order(self, tenant_id: str, order_id: uuid.UUID) -> dict: ...

    def order_action(self, tenant_id: str, order_id: uuid.UUID, action: str, reason: str | None) -> dict: ...

    # ---- background sync jobs (read-only: POST /jobs/run is worker-only, no tenant credential may call it)
    def list_jobs(self, tenant_id: str, status: str | None) -> list[dict]: ...

    # ---- settlements / payout reconciliation
    def import_payout(self, tenant_id: str, body: dict) -> dict: ...

    def reconcile_payout(self, tenant_id: str, payout_id: uuid.UUID) -> dict: ...


class HttpAggregatorClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None, transport: httpx.BaseTransport | None = None):
        self.base_url = (base_url or settings.aggregator_service_url).rstrip("/")
        self.timeout = settings.aggregator_timeout_seconds if timeout is None else timeout
        self._transport = transport

    def _request(self, tenant_id: str, method: str, path: str, *, json_body: dict | None = None) -> dict | list:
        headers = {"Authorization": f"Bearer {mint_token(tenant_id)}"}  # minted per call: never cached, never shared
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as c:
                r = c.request(method, f"{self.base_url}/api/v1{path}", json=json_body, headers=headers)
        except httpx.HTTPError as e:  # timeouts, refused connections, resets: the request may or may not have run
            raise AggregatorUnavailable(f"aggregator-service unreachable: {type(e).__name__}") from e
        if r.status_code >= 500 or r.status_code in (401, 403, 429):
            # 401/403: OUR configuration is wrong (secret/audience), 429: throttled. Not a verdict on the request.
            raise AggregatorUnavailable(f"aggregator-service answered {r.status_code}")
        try:
            body = r.json()
        except ValueError as e:
            raise AggregatorUnavailable("aggregator-service sent a non-JSON answer") from e
        if r.status_code >= 400:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise AggregatorRejected(r.status_code, str(err.get("code", "error")), str(err.get("message", ""))[:300])
        return body

    def list_store_mappings(self, tenant_id):
        return self._request(tenant_id, "GET", "/store-mappings")

    def create_store_mapping(self, tenant_id, body):
        return self._request(tenant_id, "POST", "/store-mappings", json_body=body)

    def unmapped_items(self, tenant_id, outlet_id, provider):
        return self._request(tenant_id, "GET", f"/menu-mappings/unmapped?outlet_id={outlet_id}&provider={provider}")

    def map_menu_item(self, tenant_id, body):
        return self._request(tenant_id, "PUT", "/menu-mappings", json_body=body)

    def menu_sync(self, tenant_id, body):
        return self._request(tenant_id, "POST", "/menu-sync", json_body=body)

    def set_availability(self, tenant_id, body):
        return self._request(tenant_id, "POST", "/availability", json_body=body)

    def list_orders(self, tenant_id, status=None, pos_state=None):
        q = "&".join(f"{k}={v}" for k, v in (("status", status), ("pos_state", pos_state)) if v)
        return self._request(tenant_id, "GET", f"/orders{f'?{q}' if q else ''}")

    def get_order(self, tenant_id, order_id):
        return self._request(tenant_id, "GET", f"/orders/{order_id}")

    def order_action(self, tenant_id, order_id, action, reason=None):
        return self._request(tenant_id, "POST", f"/orders/{order_id}/{action}",
                             json_body={"reason": reason} if reason else {})

    def list_jobs(self, tenant_id, status=None):
        return self._request(tenant_id, "GET", f"/jobs{f'?status={status}' if status else ''}")

    def import_payout(self, tenant_id, body):
        return self._request(tenant_id, "POST", "/settlements/import", json_body=body)

    def reconcile_payout(self, tenant_id, payout_id):
        return self._request(tenant_id, "POST", f"/settlements/{payout_id}/reconcile")


# ------------------------------------------------------------------------------------------------ the dependency
_override: AggregatorClient | None = None


def set_client(client: AggregatorClient | None) -> None:
    """Process-wide override (tests, embedding). None restores the HTTP client built from settings."""
    global _override
    _override = client


def get_aggregator_client() -> AggregatorClient | None:
    """FastAPI dependency. None = aggregator integrations are not configured (no AGGREGATOR_SERVICE_URL / secret)."""
    if _override is not None:
        return _override
    return HttpAggregatorClient() if is_configured() else None
