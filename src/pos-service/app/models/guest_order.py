"""QR guest orders that wait for staff (docs/TABLE_QR_ORDERING.md "Staff confirms", revision d4f6a8c0e2b3).

With `table_qr_settings.confirm_by_staff` on, a guest's order is NOT sent to the kitchen: it is kept here as `pending` until a waiter /
cashier / manager accepts (the order is then placed and sent to the kitchen) or rejects it. With the switch off the order goes straight
to the kitchen and a row with status `auto` is kept only so the bell can tell staff "a QR order came in". Tenant table (RLS)."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import uuid_pk

NEW_TABLES: tuple[str, ...] = ("guest_orders",)


class GuestOrder(Base):
    __tablename__ = "guest_orders"
    __table_args__ = (Index("ix_guest_orders_rest_status", "restaurant_id", "status", "created_at"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurants.id"))
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    table_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("dining_tables.id"), nullable=True)
    guest_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    guest_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    lines: Mapped[list] = mapped_column(JSONB)  # [{item_id, variant_id, quantity, note, modifiers}]
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending")  # pending | accepted | rejected | auto
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    seen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
