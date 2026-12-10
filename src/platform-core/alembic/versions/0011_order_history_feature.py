"""order_history: Super-Admin-toggleable switch for pos-service's Manage > Order history (owner deletes paid sales by payment
method and date range, app/api/v1/order_history.py).

Same approach as 0009 (payments.online): added WITHOUT any plan_features backfill, so it is OFF for every tenant until a super
admin grants it restaurant by restaurant (Entitlements -> override). Deleting sales is destructive, so it is opt-in.

Idempotent: a feature that already exists is left alone.

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "insert into features (code, name, description, kind, is_active) "
        "values ('order_history', 'Order history delete', "
        "'Lets the owner delete paid order history (by payment method and dates) from Manage > Order history.', 'flag', true) "
        "on conflict (code) do nothing"
    ))


def downgrade() -> None:
    pass
