"""QR guest orders that wait for staff: guest_orders + table_qr_settings.confirm_by_staff

Revision ID: d4f6a8c0e2b3
Revises: a1c7e3f5b9d2
Create Date: 2026-12-05 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core import rls

revision: str = 'd4f6a8c0e2b3'
down_revision: Union[str, Sequence[str], None] = 'a1c7e3f5b9d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TABLES = ("guest_orders",)  # frozen copy of rls.GUEST_ORDER_TABLES


def upgrade() -> None:
    op.add_column("table_qr_settings", sa.Column("confirm_by_staff", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'guest_orders',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('outlet_id', UUID, nullable=True),
        sa.Column('table_id', UUID, nullable=True),
        sa.Column('guest_name', sa.String(length=80), nullable=True),
        sa.Column('guest_phone', sa.String(length=20), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('lines', postgresql.JSONB(), nullable=False),
        sa.Column('status', sa.String(length=12), server_default='pending', nullable=False),
        sa.Column('order_id', UUID, nullable=True),
        sa.Column('seen', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('reason', sa.String(length=200), nullable=True),
        sa.Column('decided_by', UUID, nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['table_id'], ['dining_tables.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_guest_orders_rest_status', 'guest_orders', ['restaurant_id', 'status', 'created_at'])
    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    op.drop_index('ix_guest_orders_rest_status', table_name='guest_orders')
    op.drop_table('guest_orders')
    op.drop_column("table_qr_settings", "confirm_by_staff")
