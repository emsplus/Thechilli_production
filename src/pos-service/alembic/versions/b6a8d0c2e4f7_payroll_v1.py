"""Payroll v1: salary structures, payslips (docs/PAYROLL.md, models/payroll.py).

Two new tenant tables with RLS. Nothing existing changes meaning. Downgrade drops both.

Revision ID: b6a8d0c2e4f7
Revises: a3f5c7e9b1d4
Create Date: 2026-12-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core import rls

revision: str = 'b6a8d0c2e4f7'
down_revision: Union[str, Sequence[str], None] = 'a3f5c7e9b1d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("salary_structures", "payslips")
UUID = postgresql.UUID(as_uuid=True)
MONEY = sa.Numeric(12, 2)


def _indexes(table: str, cols) -> None:
    for col in cols:
        op.create_index(op.f(f'ix_{table}_{col}'), table, [col])


def upgrade() -> None:
    op.create_table(
        'salary_structures',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('monthly_gross', MONEY, nullable=False),
        sa.Column('created_by', UUID, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('monthly_gross > 0', name='ck_salary_structures_gross'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'effective_from'),
    )
    _indexes('salary_structures', ('restaurant_id', 'user_id', 'created_by'))

    op.create_table(
        'payslips',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('year', sa.SmallInteger(), nullable=False),
        sa.Column('month', sa.SmallInteger(), nullable=False),
        sa.Column('monthly_gross', MONEY, nullable=False),
        sa.Column('basis_days', sa.Integer(), nullable=False),
        sa.Column('lop_days', sa.Numeric(5, 1), server_default='0', nullable=False),
        sa.Column('lop_amount', MONEY, server_default='0', nullable=False),
        sa.Column('net_pay', MONEY, nullable=False),
        sa.Column('status', sa.String(10), server_default='draft', nullable=False),
        sa.Column('notes', sa.String(500), nullable=True),
        sa.Column('generated_by', UUID, nullable=False),
        sa.Column('generated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('finalized_by', UUID, nullable=True),
        sa.Column('finalized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('paid_by', UUID, nullable=True),
        sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('paid_reference', sa.String(120), nullable=True),
        sa.CheckConstraint('month BETWEEN 1 AND 12', name='ck_payslips_month'),
        sa.CheckConstraint('lop_days >= 0', name='ck_payslips_lop_days'),
        sa.CheckConstraint("status IN ('draft', 'finalized', 'paid')", name='ck_payslips_status'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['generated_by'], ['users.id']),
        sa.ForeignKeyConstraint(['finalized_by'], ['users.id']),
        sa.ForeignKeyConstraint(['paid_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'year', 'month'),
    )
    _indexes('payslips', ('restaurant_id', 'user_id', 'generated_by', 'finalized_by', 'paid_by'))

    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    for t in reversed(TABLES):
        op.drop_table(t)
