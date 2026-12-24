"""trusted devices for admin two-step login

Revision ID: c8e5f6a7b914
Revises: b7d4e5f6a893
Create Date: 2026-12-23 09:00:00

Stores only a SHA-256 of each device token. Row level security is on with no policies, so the Supabase Data
API can neither read nor write it; the StudioTrack API connects as the table owner.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c8e5f6a7b914'
down_revision: Union[str, None] = 'b7d4e5f6a893'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'trusted_devices',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('token_version', sa.Integer(), nullable=False),
        sa.Column('authenticator_ref', sa.String(length=64), nullable=False),
        sa.Column('description', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_trusted_devices_user_id', 'trusted_devices', ['user_id'])
    op.create_index('ix_trusted_devices_token_hash', 'trusted_devices', ['token_hash'], unique=True)
    if op.get_context().dialect.name == "postgresql":  # SQLite has no row level security
        op.execute('ALTER TABLE trusted_devices ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    # Dropping the table only means admins are asked for their code again.
    op.drop_index('ix_trusted_devices_token_hash', table_name='trusted_devices')
    op.drop_index('ix_trusted_devices_user_id', table_name='trusted_devices')
    op.drop_table('trusted_devices')
