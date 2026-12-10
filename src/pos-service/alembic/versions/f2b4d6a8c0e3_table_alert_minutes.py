"""restaurants.table_alert_minutes: minutes after which an occupied table shows as running long (default 60, 10..480)

Revision ID: f2b4d6a8c0e3
Revises: e9a1b3c5d7f0
Create Date: 2026-12-11 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f2b4d6a8c0e3'
down_revision: Union[str, Sequence[str], None] = 'e9a1b3c5d7f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('restaurants', sa.Column('table_alert_minutes', sa.Integer(), server_default='60', nullable=False))
    op.create_check_constraint('ck_restaurants_table_alert_minutes', 'restaurants', 'table_alert_minutes BETWEEN 10 AND 480')


def downgrade() -> None:
    op.drop_constraint('ck_restaurants_table_alert_minutes', 'restaurants', type_='check')
    op.drop_column('restaurants', 'table_alert_minutes')
