"""Web Push v1: push_subscriptions (docs/BILL_NOTIFICATIONS.md, models/push.py).

One new tenant table with RLS. Nothing existing changes meaning; push is a no-op server-wide until VAPID keys are
configured (settings.vapid_public_key / vapid_private_key_pem). Downgrade drops the table.

Revision ID: d1e3f5a7b9c2
Revises: c7b9e1d3f5a2
Create Date: 2026-12-01 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core import rls

revision: str = 'd1e3f5a7b9c2'
down_revision: str | Sequence[str] | None = 'c7b9e1d3f5a2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("push_subscriptions",)
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        'push_subscriptions',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('endpoint', sa.String(1000), nullable=False),
        sa.Column('p256dh', sa.String(255), nullable=False),
        sa.Column('auth', sa.String(255), nullable=False),
        sa.Column('user_agent', sa.String(255), nullable=True),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('endpoint'),
    )
    op.create_index(op.f('ix_push_subscriptions_restaurant_id'), 'push_subscriptions', ['restaurant_id'])
    op.create_index('ix_push_subscriptions_user', 'push_subscriptions', ['user_id'])

    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    op.drop_table('push_subscriptions')
