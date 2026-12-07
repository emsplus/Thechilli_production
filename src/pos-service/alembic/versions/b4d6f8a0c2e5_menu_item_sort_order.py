"""menu_items.sort_order: the owner's own menu order (POS numbers follow it)

Revision ID: b4d6f8a0c2e5
Revises: a3c5e7b9d1f2
Create Date: 2026-12-07 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b4d6f8a0c2e5'
down_revision: Union[str, Sequence[str], None] = 'a3c5e7b9d1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("menu_items", sa.Column("sort_order", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("menu_items", "sort_order")
