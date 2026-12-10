"""Manage > Restaurant > Order history: preview and delete paid sales by payment method and date range (owner only, password asked)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import P, Principal, require_feature, require_perm
from app.core.db import get_db
from app.services import accounts, history_cleanup

router = APIRouter(prefix="/restaurant/order-history", tags=["order history"], dependencies=[Depends(require_feature("order_history"))])


class HistoryIn(BaseModel):
    from_date: date
    to_date: date
    methods: list[str] = Field(min_length=1, max_length=4, description="cash, card, upi, other")


class HistoryDeleteIn(HistoryIn):
    password: str = Field(min_length=1, max_length=200)
    include_closed_days: bool = False
    order_ids: list[uuid.UUID] | None = Field(default=None, max_length=5000, description="only these (ticked in the list); omitted = every match")


@router.post("/preview")
def preview(data: HistoryIn, p: Principal = Depends(require_perm(P.SETTINGS_OWNER)), db: Session = Depends(get_db)):
    """How many paid orders (and how much money) a delete with this choice would remove. Changes nothing."""
    return history_cleanup.preview(db, p.restaurant_id, data.from_date, data.to_date, data.methods)


@router.post("/delete")
def delete(data: HistoryDeleteIn, request: Request, p: Principal = Depends(require_perm(P.SETTINGS_OWNER)), db: Session = Depends(get_db)):
    """Deletes those orders and everything on them (bills, payments, KOTs ...). Needs the owner's password. Audited. Cannot be undone."""
    return history_cleanup.delete(db, p, data.from_date, data.to_date, data.methods, data.password, data.include_closed_days,
                                  accounts.client_ip(request), data.order_ids)


@router.get("/{order_id}")
def order_detail(order_id: uuid.UUID, p: Principal = Depends(require_perm(P.SETTINGS_OWNER)), db: Session = Depends(get_db)):
    """What one listed order was: items, customer, cashier, totals and payments (read only)."""
    return history_cleanup.detail(db, p.restaurant_id, order_id)
