"""restaurants.pos_design: the counter screen a restaurant opens by default on computers ('modern' or 'traditional' table floor)

Revision ID: c8e0a2b4d6f9
Revises: b7d9f1a3c5e8
Create Date: 2026-12-11 18:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c8e0a2b4d6f9'
down_revision: Union[str, Sequence[str], None] = 'b7d9f1a3c5e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('restaurants', sa.Column('pos_design', sa.String(length=12), server_default='modern', nullable=False))
    op.create_check_constraint('ck_restaurants_pos_design', 'restaurants', "pos_design IN ('modern', 'traditional')")


def downgrade() -> None:
    op.drop_constraint('ck_restaurants_pos_design', 'restaurants', type_='check')
    op.drop_column('restaurants', 'pos_design')
