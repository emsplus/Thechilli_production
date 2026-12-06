"""Udhaar / khata: a bill left on a customer's account (docs/CREDIT_KHATA.md, revision e5f7a9b1c3d4).

A bill on credit is an ordinary bill that stays UNPAID, tagged with the customer who owes it. Nothing about payments or the Z report
changes: it is "billed, not yet paid" until the customer pays, and what they pay is a normal cash / card / UPI payment on the bill
(oldest first), so the Z report, reconciliation and invoice numbers keep working untouched. Tenant table (RLS: rls.CREDIT_TABLES)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

NEW_TABLES: tuple[str, ...] = ("bill_credits",)


class BillCredit(Base):
    __tablename__ = "bill_credits"
    __table_args__ = (Index("ix_bill_credits_rest_customer", "restaurant_id", "customer_id"),)
    bill_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("bills.id"), primary_key=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurants.id"))
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("customers.id"))
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
