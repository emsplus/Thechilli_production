"""payments.online: Super-Admin-toggleable rollout flag for pos-service's online payments + reconciliation (gateway
integration and settlement reconciliation, app/api/v1/online_payments.py and app/api/v1/reconciliation.py).

Unlike 0008 (which switched its new features ON everywhere, since they were already in use and simply needed a knob),
payments.online is deliberately added here WITHOUT any plan_features backfill: it stays OFF for every tenant, old and
new, in every plan. This is intentional, not an oversight -- these pos-service endpoints were previously gated only by
the `payments.setup` permission (who on a tenant's staff may use them), not by a platform entitlement, so no tenant has
ever been "entitled" to this feature before; there is nothing to preserve by turning it on. The whole point of adding it
to the catalog now is to let it be enabled restaurant-by-restaurant through an EntitlementOverride (super admin:
Entitlements) once each tenant's payment gateway setup has been verified, rather than lighting it up for every tenant in
the "growth"/"pro" plans the moment this migration runs.

Idempotent, same as 0004/0008: a feature that already exists (catalog edited by staff or the seed script) is left alone.

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "insert into features (code, name, description, kind, is_active) "
        "values ('payments.online', 'Online payments (gateway + reconciliation)', "
        "'Accept online payments through a payment gateway and reconcile settlements against it.', 'flag', true) "
        "on conflict (code) do nothing"
    ))
    # No plan_features backfill: OFF everywhere until a super admin grants it per tenant.


def downgrade() -> None:
    # The feature stays (plans, per-tenant overrides and entitlement history may reference it, same as 0004/0008).
    pass
