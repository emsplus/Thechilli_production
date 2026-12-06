"""restaurants.kitchen_auto_done_minutes: a ticket finishes by itself after N minutes (0 = off)

Revision ID: e6a8c0d2f4b5
Revises: d4f6a8c0e2b3
Create Date: 2026-12-05 21:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e6a8c0d2f4b5'
down_revision: Union[str, Sequence[str], None] = 'd4f6a8c0e2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("kitchen_auto_done_minutes", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("restaurants", "kitchen_auto_done_minutes")
