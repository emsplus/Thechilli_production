"""udhaar / khata: bill_credits (docs/CREDIT_KHATA.md)

One new tenant table (RLS via rls.CREDIT_TABLES): which customer owes an unpaid bill. Purely additive; the downgrade drops it.

Revision ID: e5f7a9b1c3d4
Revises: d2e4f6a8b0c1
Create Date: 2026-12-04 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core import rls

revision: str = 'e5f7a9b1c3d4'
down_revision: Union[str, Sequence[str], None] = 'd2e4f6a8b0c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TABLES = ("bill_credits",)  # frozen copy of rls.CREDIT_TABLES


def upgrade() -> None:
    op.create_table(
        'bill_credits',
        sa.Column('bill_id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('outlet_id', UUID, nullable=True),
        sa.Column('customer_id', UUID, nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_by', UUID, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['bill_id'], ['bills.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('bill_id'),
    )
    op.create_index('ix_bill_credits_rest_customer', 'bill_credits', ['restaurant_id', 'customer_id'])
    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    op.drop_index('ix_bill_credits_rest_customer', table_name='bill_credits')
    op.drop_table('bill_credits')
