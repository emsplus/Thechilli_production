"""drop readonly_find_restaurants again (the read-only agent API was withdrawn)

Revision ID: e9a1b3c5d7f0
Revises: d7e9f1a3b5c8
Create Date: 2026-12-10 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e9a1b3c5d7f0'
down_revision: Union[str, Sequence[str], None] = 'd7e9f1a3b5c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS readonly_find_restaurants(text)")


def downgrade() -> None:
    pass  # the API it served no longer exists
