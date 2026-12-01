"""Menu item favourite (docs/MENU_QUICK_CODES.md): menu_items.is_favorite, false by default. Nothing existing changes
meaning; GET /menu/items now orders favourites first (app/api/v1/menu.py).

Revision ID: e3a5c7f9b1d4
Revises: d1e3f5a7b9c2
Create Date: 2026-12-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e3a5c7f9b1d4'
down_revision: Union[str, Sequence[str], None] = 'd1e3f5a7b9c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('menu_items', sa.Column('is_favorite', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('menu_items', 'is_favorite')
