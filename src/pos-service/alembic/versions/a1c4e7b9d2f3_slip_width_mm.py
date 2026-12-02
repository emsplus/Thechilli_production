"""Slip paper width per restaurant: restaurants.slip_width_mm (80 default, or 58 for 2-inch thermal printers).
Existing restaurants keep the 80 mm layout.

Revision ID: a1c4e7b9d2f3
Revises: f5b7d9a1c3e6
Create Date: 2026-12-02 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'a1c4e7b9d2f3'
down_revision: str | Sequence[str] | None = 'f5b7d9a1c3e6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('restaurants', sa.Column('slip_width_mm', sa.Integer(), server_default='80', nullable=False))
    op.create_check_constraint('ck_restaurants_slip_width_mm', 'restaurants', 'slip_width_mm IN (58, 80)')


def downgrade() -> None:
    op.drop_constraint('ck_restaurants_slip_width_mm', 'restaurants', type_='check')
    op.drop_column('restaurants', 'slip_width_mm')
