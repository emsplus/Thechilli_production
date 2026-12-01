"""Staff leave: types, balances, requests (docs/LEAVES.md, models/leave.py).

Three new tenant tables with RLS. Nothing existing changes meaning. Downgrade drops all three.

Revision ID: a3f5c7e9b1d4
Revises: f2a4c6e8b0d3
Create Date: 2026-12-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core import rls

revision: str = 'a3f5c7e9b1d4'
down_revision: Union[str, Sequence[str], None] = 'f2a4c6e8b0d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("leave_types", "leave_balances", "leave_requests")
UUID = postgresql.UUID(as_uuid=True)


def _indexes(table: str, cols) -> None:
    for col in cols:
        op.create_index(op.f(f'ix_{table}_{col}'), table, [col])


def upgrade() -> None:
    op.create_table(
        'leave_types',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('name', sa.String(40), nullable=False),
        sa.Column('paid', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('annual_quota', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('annual_quota IS NULL OR annual_quota BETWEEN 0 AND 365', name='ck_leave_types_quota'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('restaurant_id', 'name'),
    )
    _indexes('leave_types', ('restaurant_id',))

    op.create_table(
        'leave_balances',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('leave_type_id', UUID, nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('total', sa.Integer(), server_default='0', nullable=False),
        sa.Column('used', sa.Integer(), server_default='0', nullable=False),
        sa.CheckConstraint('used >= 0', name='ck_leave_balances_used'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['leave_type_id'], ['leave_types.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'leave_type_id', 'year'),
    )
    _indexes('leave_balances', ('restaurant_id', 'user_id', 'leave_type_id'))

    op.create_table(
        'leave_requests',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('leave_type_id', UUID, nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(500), nullable=False),
        sa.Column('status', sa.String(10), server_default='pending', nullable=False),
        sa.Column('created_by', UUID, nullable=False),
        sa.Column('decided_by', UUID, nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('decision_note', sa.String(500), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('end_date >= start_date', name='ck_leave_requests_dates'),
        sa.CheckConstraint('days BETWEEN 1 AND 90', name='ck_leave_requests_days'),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name='ck_leave_requests_status'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['leave_type_id'], ['leave_types.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.ForeignKeyConstraint(['decided_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    _indexes('leave_requests', ('restaurant_id', 'user_id', 'leave_type_id', 'created_by', 'decided_by'))
    op.create_index('ix_leave_requests_rest_user', 'leave_requests', ['restaurant_id', 'user_id'])
    op.create_index('ix_leave_requests_status', 'leave_requests', ['restaurant_id', 'status'])

    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    for t in reversed(TABLES):
        op.drop_table(t)
