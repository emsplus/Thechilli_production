"""A QR guest's request to the staff from the table (clean the table, water, bill please, other), revision f8b0d2e4a6c7.

`to_waiter` is decided when it arrives: true when the restaurant has an active waiter (the request goes to the waiter app), false when it has
none (the request goes to the admin bell and the POS list instead). A waiter / admin marks it done; the guest sees that on the phone.
Tenant table (RLS)."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import uuid_pk

NEW_TABLES: tuple[str, ...] = ("guest_requests",)


class GuestRequest(Base):
    __tablename__ = "guest_requests"
    __table_args__ = (Index("ix_guest_requests_rest_status", "restaurant_id", "status", "created_at"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    restaurant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("restaurants.id"))
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    table_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("dining_tables.id"))
    kind: Mapped[str] = mapped_column(String(10))  # clean | water | bill | other
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    to_waiter: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    status: Mapped[str] = mapped_column(String(8), default="open", server_default="open")  # open | done
    done_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
