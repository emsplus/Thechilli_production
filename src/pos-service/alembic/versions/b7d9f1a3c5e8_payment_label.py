"""payments.label: which marketplace paid ('Swiggy', 'Zomato', 'Dineout'). Only on method 'other'; null for every normal payment.

Revision ID: b7d9f1a3c5e8
Revises: f2b4d6a8c0e3
Create Date: 2026-12-11 14:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b7d9f1a3c5e8'
down_revision: Union[str, Sequence[str], None] = 'f2b4d6a8c0e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('payments', sa.Column('label', sa.String(length=20), nullable=True))
    op.create_check_constraint('ck_payments_label', 'payments', "label IS NULL OR (method::text = 'other' AND label IN ('Swiggy', 'Zomato', 'Dineout'))")


def downgrade() -> None:
    op.drop_constraint('ck_payments_label', 'payments', type_='check')
    op.drop_column('payments', 'label')
