"""Customer self-ordering via table QR (docs/TABLE_QR_ORDERING.md): table_qr_settings.ordering_enabled, false by
default. Nothing existing changes meaning.

Revision ID: f5b7d9a1c3e6
Revises: e3a5c7f9b1d4
Create Date: 2026-12-01 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'f5b7d9a1c3e6'
down_revision: str | Sequence[str] | None = 'e3a5c7f9b1d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('table_qr_settings', sa.Column('ordering_enabled', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('table_qr_settings', 'ordering_enabled')
