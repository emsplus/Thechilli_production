"""voice.order: voice ordering becomes its own Super-Admin-toggleable feature (it used to ride on ai.copilot, "Ask AI").

Nothing is taken away: every plan that has ai.copilot enabled gets voice.order enabled too (same limit, none), and every
per-tenant override of ai.copilot is mirrored onto voice.order, so each tenant keeps exactly what it could do before.
From now on a super admin can grant or withhold voice ordering on its own (Plans, or Entitlements for one tenant).

Idempotent: rows that already exist are left alone, so re-running changes nothing.

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "insert into features (code, name, description, kind, is_active) "
        "values ('voice.order', 'Voice ordering', 'Take orders by voice (or a typed phrase) at the till and in the waiter app.', 'flag', true) "
        "on conflict (code) do nothing"
    ))
    op.execute(
        "insert into plan_features (plan_id, feature_code, enabled, limit_value) "
        "select plan_id, 'voice.order', enabled, limit_value from plan_features where feature_code = 'ai.copilot' "
        "on conflict (plan_id, feature_code) do nothing"
    )
    op.execute(
        "insert into entitlement_overrides (tenant_id, feature_code, enabled, limit_value, reason, expires_at, created_by, created_at) "
        "select tenant_id, 'voice.order', enabled, limit_value, 'mirrored from ai.copilot (alembic 0010)', expires_at, created_by, created_at "
        "from entitlement_overrides where feature_code = 'ai.copilot' "
        "on conflict (tenant_id, feature_code) do nothing"
    )


def downgrade() -> None:
    # The feature stays: plans, per-tenant overrides and entitlement history may reference it (same as 0004/0008/0009).
    pass
