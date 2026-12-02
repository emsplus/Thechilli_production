"""Payroll deductions: restaurants.payroll_config (the owner's rules) and payslips.deductions / deductions_total (what a payslip
actually deducted). Existing payslips and restaurants are unchanged (no rules = no deductions).

Revision ID: d2e4f6a8b0c1
Revises: a1c4e7b9d2f3
Create Date: 2026-12-02 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'd2e4f6a8b0c1'
down_revision: str | Sequence[str] | None = 'a1c4e7b9d2f3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('restaurants', sa.Column('payroll_config', sa.JSON(none_as_null=True), nullable=True))
    op.add_column('payslips', sa.Column('deductions', sa.JSON(none_as_null=True), nullable=True))
    op.add_column('payslips', sa.Column('deductions_total', sa.Numeric(12, 2), server_default='0', nullable=False))


def downgrade() -> None:
    op.drop_column('payslips', 'deductions_total')
    op.drop_column('payslips', 'deductions')
    op.drop_column('restaurants', 'payroll_config')
