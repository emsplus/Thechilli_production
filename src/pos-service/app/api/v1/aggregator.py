"""Forwarding proxy for aggregator-service's admin API (Swiggy / Zomato style marketplace integrations). pos-service
holds no local copy of this data (no store mappings, menu mappings, orders, jobs, payouts) - every endpoint here
mints a fresh tenant-bound JWT (app/services/aggregator_client.py) and forwards the browser's call, same permission
as Delivery (both are "orders from outside the counter") per web-business-admin/src/components/shell/nav-model.ts.
Matches exactly what web-business-admin/src/lib/aggregatorApi.ts expects to call.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import P, Principal, require_perm
from app.services.aggregator_client import (
    AggregatorClient, AggregatorRejected, AggregatorUnavailable, get_aggregator_client, tenant_id_for,
)

router = APIRouter(prefix="/aggregator", tags=["aggregator"])


def _rejected(e: AggregatorRejected) -> HTTPException:
    return HTTPException(e.status, {"code": e.code, "message": e.message})


def _unavailable(e: Exception) -> HTTPException:
    return HTTPException(503, {"code": "aggregator_unavailable",
                               "message": "The aggregator service cannot be reached right now. Try again in a moment."})


def _client(client: AggregatorClient | None) -> AggregatorClient:
    if client is None:
        raise HTTPException(503, {"code": "aggregator_not_configured",
                                  "message": "Aggregator integrations are not set up on this server."})
    return client


Perm = Depends(require_perm(P.DELIVERY_MANAGE))


# ---------------------------------------------------------------------------------------------- store mappings
@router.get("/store-mappings")
def list_store_mappings(p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.list_store_mappings(tenant_id_for(p.restaurant_id))
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.post("/store-mappings", status_code=201)
def create_store_mapping(body: dict, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.create_store_mapping(tenant_id_for(p.restaurant_id), body)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


# ---------------------------------------------------------------------------------------------- menu mappings / sync
@router.get("/menu-mappings/unmapped")
def unmapped_items(outlet_id: str = Query(...), provider: str = Query(...), p: Principal = Perm,
                   client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.unmapped_items(tenant_id_for(p.restaurant_id), outlet_id, provider)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.put("/menu-mappings")
def map_menu_item(body: dict, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.map_menu_item(tenant_id_for(p.restaurant_id), body)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.post("/menu-sync", status_code=202)
def menu_sync(body: dict, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.menu_sync(tenant_id_for(p.restaurant_id), body)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.post("/availability", status_code=202)
def availability(body: dict, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.set_availability(tenant_id_for(p.restaurant_id), body)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


# ---------------------------------------------------------------------------------------------- orders queue
@router.get("/orders")
def list_orders(status: str | None = None, pos_state: str | None = None, p: Principal = Perm,
                client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.list_orders(tenant_id_for(p.restaurant_id), status, pos_state)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.get("/orders/{order_id}")
def get_order(order_id: uuid.UUID, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.get_order(tenant_id_for(p.restaurant_id), order_id)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.post("/orders/{order_id}/{action}")
def order_action(order_id: uuid.UUID, action: str, body: dict | None = None, p: Principal = Perm,
                 client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.order_action(tenant_id_for(p.restaurant_id), order_id, action, (body or {}).get("reason"))
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


# ---------------------------------------------------------------------------------------------- background sync jobs
@router.get("/jobs")
def list_jobs(status: str | None = None, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.list_jobs(tenant_id_for(p.restaurant_id), status)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


# ---------------------------------------------------------------------------------------------- settlements
@router.post("/settlements/import")
def import_payout(body: dict, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.import_payout(tenant_id_for(p.restaurant_id), body)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e


@router.post("/settlements/{payout_id}/reconcile")
def reconcile_payout(payout_id: uuid.UUID, p: Principal = Perm, client: AggregatorClient | None = Depends(get_aggregator_client)):
    c = _client(client)
    try:
        return c.reconcile_payout(tenant_id_for(p.restaurant_id), payout_id)
    except AggregatorRejected as e:
        raise _rejected(e) from e
    except AggregatorUnavailable as e:
        raise _unavailable(e) from e
