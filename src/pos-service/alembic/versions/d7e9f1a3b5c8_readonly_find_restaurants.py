"""readonly_find_restaurants SECURITY DEFINER lookup (the read-only agent API finds a restaurant by name or code)

Revision ID: d7e9f1a3b5c8
Revises: c5e7a9b1d3f4
Create Date: 2026-12-10 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd7e9f1a3b5c8'
down_revision: Union[str, Sequence[str], None] = 'c5e7a9b1d3f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL = r"""
CREATE OR REPLACE FUNCTION readonly_find_restaurants(p_q text)
RETURNS TABLE (id uuid, name text, login_code text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT r.id, r.name, r.login_code FROM restaurants r
   WHERE p_q IS NULL OR p_q = '' OR r.name ILIKE '%' || replace(replace(replace(p_q, '\\', '\\\\'), '%', '\\%'), '_', '\\_') || '%' OR r.login_code = upper(p_q)
   ORDER BY r.name LIMIT 20
$$
"""


def upgrade() -> None:
    # inlined: the function is removed again by e9a1b3c5d7f0 and no longer lives in app/core/definer.py
    op.execute(SQL)
    op.execute("REVOKE ALL ON FUNCTION readonly_find_restaurants(text) FROM PUBLIC")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS readonly_find_restaurants(text)")
