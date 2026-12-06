import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_perm
from app.core.db import get_db
from app.models.core import PaymentMethod
from app.services import credit as svc

router = APIRouter(prefix="/credit", tags=["credit"])


class CreditBillIn(BaseModel):
    customer_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    note: str | None = Field(default=None, max_length=200)


class CollectIn(BaseModel):
    idempotency_key: uuid.UUID
    method: PaymentMethod
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


@router.post("/bills/{bill_id}")
def put_bill_on_credit(bill_id: uuid.UUID, data: CreditBillIn, p: Principal = Depends(require_perm(P.PAYMENTS_RECORD)),
                       db: Session = Depends(get_db)):
    """Puts an unpaid bill on a customer's khata (name + mobile number, or an existing customer). The bill stays unpaid."""
    c = svc.resolve_customer(db, p, data.customer_id, data.name, data.phone)
    return svc.put_on_credit(db, p, bill_id, c, data.note)


@router.get("/customers")
def customers_with_dues(p: Principal = Depends(require_perm(P.PAYMENTS_RECORD, P.REPORTS_VIEW)), db: Session = Depends(get_db)):
    return svc.customers_with_dues(db, p)


class CustomerAddIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=5, max_length=20)


@router.post("/customers")
def add_customer(data: CustomerAddIn, p: Principal = Depends(require_perm(P.PAYMENTS_RECORD)), db: Session = Depends(get_db)):
    """Adds a customer to the khata by hand (name + mobile). They are listed with nothing owed until a bill is put on their udhaar."""
    return svc.add_customer(db, p, data.name, data.phone)


@router.get("/customers/{customer_id}/statement")
def statement(customer_id: uuid.UUID, start: date | None = None, end: date | None = None,
              p: Principal = Depends(require_perm(P.PAYMENTS_RECORD, P.REPORTS_VIEW)), db: Session = Depends(get_db)):
    """Date-wise: what was ordered, billed, paid and is still due."""
    return svc.statement(db, p, customer_id, start, end)


@router.post("/customers/{customer_id}/collect")
def collect(customer_id: uuid.UUID, data: CollectIn, p: Principal = Depends(require_perm(P.PAYMENTS_RECORD)),
            db: Session = Depends(get_db)):
    """The customer pays (any part of) what they owe: cash / card / UPI, applied to their oldest khata bills first."""
    return svc.collect(db, p, customer_id, data.idempotency_key, data.method, data.amount)
