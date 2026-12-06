"""Settlement reconciliation, proxied to payments-service (docs/PAYMENTS_INTEGRATION.md "Reconciliation").

These mirror payments-service's own SettlementIn / SettlementItem / ReconRecordOut / IntentOut (app/schemas.py there)
closely enough to validate and shape what the frontend gets; pos-service does not interpret or store any of this itself,
it only mints the tenant-bound service token (payments_client.py) and forwards the call.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SettlementItemIn(BaseModel):
    type: Literal["payment", "refund"]
    provider_txn_id: str = Field(min_length=1, max_length=64)
    amount: int = Field(gt=0)
    fee: int = Field(default=0, ge=0)
    tax: int = Field(default=0, ge=0)


class SettlementIn(BaseModel):
    provider: Literal["razorpay"] = "razorpay"
    settlement_ref: str = Field(min_length=1, max_length=64)
    settled_at: datetime
    items: list[SettlementItemIn] = Field(min_length=1, max_length=5000)


class SettlementImportOut(BaseModel):
    settlement_id: uuid.UUID
    created: bool
    counts: dict[str, int]


class ReconRecordOut(BaseModel):
    id: uuid.UUID
    settlement_id: uuid.UUID
    item_type: str
    provider_txn_id: str
    amount: int
    fee: int
    tax: int
    status: str
    intent_id: uuid.UUID | None
    expected_amount: int | None


class UnsettledIntentOut(BaseModel):
    id: uuid.UUID
    reference: str
    method: str
    amount: int
    currency: str
    status: str
    captured_amount: int
    refunded_amount: int
    created_at: datetime
