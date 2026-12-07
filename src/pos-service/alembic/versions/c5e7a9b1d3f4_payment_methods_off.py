"""restaurants.payment_methods_off_csv: pay-sheet methods a restaurant does not take (card / upi)

Revision ID: c5e7a9b1d3f4
Revises: b4d6f8a0c2e5
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c5e7a9b1d3f4'
down_revision: Union[str, Sequence[str], None] = 'b4d6f8a0c2e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("payment_methods_off_csv", sa.String(20), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("restaurants", "payment_methods_off_csv")
