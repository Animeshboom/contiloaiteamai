"""two-step login: settings, backup codes and authenticator resets

Revision ID: e0a7b8c9d136
Revises: d9f6a7b8c025
Create Date: 2026-12-25 10:00:00

Adds four new tables and changes nothing that exists. All start empty, which means "as before": admins use
two-step login, nobody else has to. Row level security is on with no policies, so the Supabase Data API can
neither read nor write them; the StudioTrack API connects as the table owner.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e0a7b8c9d136'
down_revision: Union[str, None] = 'd9f6a7b8c025'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_two_step',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('user_id'),
    )
    op.create_table(
        'studio_security',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('require_two_step', sa.Boolean(), nullable=False),
        sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'two_step_backup_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_two_step_backup_codes_user_id', 'two_step_backup_codes', ['user_id'])
    op.create_table(
        'two_step_resets',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('valid_from', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('user_id'),
    )
    if op.get_context().dialect.name == "postgresql":  # SQLite has no row level security
        for table in ('user_two_step', 'studio_security', 'two_step_backup_codes', 'two_step_resets'):
            op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    # Loses the chosen settings, backup codes and reset times: back to "admins only". No other data is affected.
    op.drop_table('two_step_resets')
    op.drop_table('two_step_backup_codes')
    op.drop_table('studio_security')
    op.drop_table('user_two_step')
