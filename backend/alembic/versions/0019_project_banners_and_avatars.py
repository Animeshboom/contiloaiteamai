"""project banners and profile pictures

Revision ID: d9f6a7b8c025
Revises: c8e5f6a7b914
Create Date: 2026-12-24 12:00:00

Adds two new tables and changes nothing that exists. Row level security is on with no policies, so the
Supabase Data API can neither read nor write them; the StudioTrack API connects as the table owner.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd9f6a7b8c025'
down_revision: Union[str, None] = 'c8e5f6a7b914'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'project_banners',
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('image_key', sa.String(length=200), nullable=False),
        sa.Column('thumb_key', sa.String(length=200), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('version', sa.String(length=32), nullable=False),
        sa.Column('uploaded_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('project_id'),
    )
    op.create_table(
        'user_avatars',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('style', sa.String(length=40), nullable=True),
        sa.Column('seed', sa.String(length=64), nullable=True),
        sa.Column('photo_key', sa.String(length=200), nullable=True),
        sa.Column('version', sa.String(length=32), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('user_id'),
    )
    if op.get_context().dialect.name == "postgresql":  # SQLite has no row level security
        op.execute('ALTER TABLE project_banners ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE user_avatars ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    # Loses which banner / picture was chosen (the image files stay in storage). No other data is affected.
    op.drop_table('user_avatars')
    op.drop_table('project_banners')
