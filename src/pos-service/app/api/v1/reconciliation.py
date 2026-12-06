"""Finance > Reconciliation (owner-only, permission payments.setup): settlement import / match status against
payments-service (docs/PAYMENTS_INTEGRATION.md "Reconciliation"). Distinct from GET /system/reconciliation
(app/api/v1/system.py), which is pos-service's own internal self-consistency check - unrelated feature, do not confuse.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import P, Principal, require_feature, require_perm
from app.schemas.reconciliation import ReconRecordOut, SettlementImportOut, SettlementIn, UnsettledIntentOut
from app.services.online_payments import require_client, unavailable
from app.services.payments_client import PaymentsClient, PaymentsRejected, PaymentsUnavailable, get_payments_client, tenant_id_for


def _rejected(e: PaymentsRejected) -> HTTPException:
    return HTTPException(e.status, {"code": e.code, "message": e.message})

router = APIRouter(prefix="/payments/reconciliation", tags=["reconciliation"], dependencies=[Depends(require_feature("payments"))])


@router.post("/settlements", response_model=SettlementImportOut)
def import_settlement(body: SettlementIn, p: Principal = Depends(require_perm(P.PAYMENTS_SETUP)),
                      client: PaymentsClient | None = Depends(get_payments_client)):
    c = require_client(client)
    try:
        return c.import_settlement(tenant_id_for(p.restaurant_id), body.model_dump(mode="json"))
    except PaymentsRejected as e:
        raise _rejected(e) from e
    except PaymentsUnavailable as e:
        raise unavailable(e) from e


@router.post("/settlements/{settlement_id}/rematch", response_model=list[ReconRecordOut])
def rematch(settlement_id: uuid.UUID, p: Principal = Depends(require_perm(P.PAYMENTS_SETUP)),
           client: PaymentsClient | None = Depends(get_payments_client)):
    c = require_client(client)
    try:
        return c.rematch_settlement(tenant_id_for(p.restaurant_id), settlement_id)
    except PaymentsRejected as e:
        raise _rejected(e) from e
    except PaymentsUnavailable as e:
        raise unavailable(e) from e


@router.get("/records", response_model=list[ReconRecordOut])
def records(status: str | None = None, p: Principal = Depends(require_perm(P.PAYMENTS_SETUP)),
           client: PaymentsClient | None = Depends(get_payments_client)):
    c = require_client(client)
    try:
        return c.list_recon_records(tenant_id_for(p.restaurant_id), status)
    except PaymentsUnavailable as e:
        raise unavailable(e) from e


@router.get("/unsettled", response_model=list[UnsettledIntentOut])
def unsettled(p: Principal = Depends(require_perm(P.PAYMENTS_SETUP)), client: PaymentsClient | None = Depends(get_payments_client)):
    c = require_client(client)
    try:
        return c.list_unsettled_intents(tenant_id_for(p.restaurant_id))
    except PaymentsUnavailable as e:
        raise unavailable(e) from e
