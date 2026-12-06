"""kitchen_auto_done_minutes: on by default (15 minutes); nobody had set it yet, so every restaurant gets the default

Revision ID: a3c5e7b9d1f2
Revises: f8b0d2e4a6c7
Create Date: 2026-12-05 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a3c5e7b9d1f2'
down_revision: Union[str, Sequence[str], None] = 'f8b0d2e4a6c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("restaurants", "kitchen_auto_done_minutes", server_default="15")
    op.execute("UPDATE restaurants SET kitchen_auto_done_minutes = 15 WHERE kitchen_auto_done_minutes = 0")


def downgrade() -> None:
    op.alter_column("restaurants", "kitchen_auto_done_minutes", server_default="0")
