"""Face check-in v1: enrollments, challenges, frames (docs/FACE_ATTENDANCE.md, models/face.py).

Three new tenant tables with RLS. Nothing existing changes meaning; the feature is off (FACE_ENABLED=false) until the
owner turns it on. Downgrade drops all three.

Revision ID: c7b9e1d3f5a2
Revises: b6a8d0c2e4f7
Create Date: 2026-12-01 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core import rls

revision: str = 'c7b9e1d3f5a2'
down_revision: str | Sequence[str] | None = 'b6a8d0c2e4f7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("face_enrollments", "face_challenges", "face_frames")
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        'face_enrollments',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('embedding_enc', sa.String(4000), nullable=False),
        sa.Column('consented_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('enrolled_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('full_check_always', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('full_check_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id'),
    )
    op.create_index(op.f('ix_face_enrollments_restaurant_id'), 'face_enrollments', ['restaurant_id'])

    op.create_table(
        'face_challenges',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('purpose', sa.String(20), nullable=False),
        sa.Column('steps', postgresql.ARRAY(sa.String(10)), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(op.f('ix_face_challenges_restaurant_id'), 'face_challenges', ['restaurant_id'])
    op.create_index('ix_face_challenges_user', 'face_challenges', ['user_id'])

    op.create_table(
        'face_frames',
        sa.Column('id', UUID, nullable=False),
        sa.Column('restaurant_id', UUID, nullable=False),
        sa.Column('user_id', UUID, nullable=False),
        sa.Column('purpose', sa.String(20), nullable=False),
        sa.Column('frame_sha256', sa.String(64), nullable=False),
        sa.Column('embedding', postgresql.ARRAY(sa.Float()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'frame_sha256', name='uq_face_frame_user_hash'),
    )
    op.create_index(op.f('ix_face_frames_restaurant_id'), 'face_frames', ['restaurant_id'])
    op.create_index('ix_face_frames_user', 'face_frames', ['user_id'])

    rls.enable_tables(op.get_bind(), TABLES)


def downgrade() -> None:
    rls.disable_tables(op.get_bind(), TABLES)
    for t in reversed(TABLES):
        op.drop_table(t)
