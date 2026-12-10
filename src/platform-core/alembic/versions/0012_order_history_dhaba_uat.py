"""No-op (kept so the revision chain stays the same on UAT and Prod).

This revision once turned order_history on for one UAT test restaurant (matched by contact email). That was a UAT-only convenience and
has been applied there; it must never run on Prod, so the body is empty now. Turn Order history on or off per restaurant in
Super Admin -> Entitlements ("Order history delete" -> Override).

Revision ID: 0012
Revises: 0011
"""
revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
