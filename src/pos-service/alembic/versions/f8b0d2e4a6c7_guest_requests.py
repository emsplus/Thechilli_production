"""QR guest requests to the staff (clean table, water, bill, other): guest_requests

Revision ID: f8b0d2e4a6c7
Revises: e6a8c0d2f4b5
Create Date: 2026-12-05 22:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core import rls

revision: str = 'f8b0d2e4a6c7'
down_revision: Union[str, Sequence[str], None] = 'e6a8c0d2f4b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TABLES = ("guest_requests",)  # frozen copy of rls.GUEST_REQUEST_TABLES


def upgrade() -> None:
    op.create_table(
        'guest_requests',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('outlet_id', UUID, nullable=True),
        sa.Column('table_id', UUID, nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('to_waiter', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('status', sa.String(length=8), server_default='open', nullable=False),
        sa.Column('done_by', UUID, nullable=True),
        sa.Column('done_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['table_id'], ['dining_tables.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_guest_requests_rest_status', 'guest_requests', ['restaurant_id', 'status', 'created_at'])
    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    op.drop_index('ix_guest_requests_rest_status', table_name='guest_requests')
    op.drop_table('guest_requests')
