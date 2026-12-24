"""enable row level security on ai_providers

Revision ID: b7d4e5f6a893
Revises: a6c3d4e5f782
Create Date: 2026-12-22 18:00:00

0015 created this table after 0005 had secured the existing ones, and did not secure it itself. On Supabase
that leaves it reachable through the Data API with the public (publishable) key. With RLS on and no
policies, that API can read and write nothing; the StudioTrack API connects as the table owner, which RLS
does not restrict. Safe to run if RLS was already switched on by hand.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b7d4e5f6a893'
down_revision: Union[str, None] = 'a6c3d4e5f782'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":  # SQLite has no row level security
        op.execute('ALTER TABLE ai_providers ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    # Deliberately nothing: rolling the code back must not make stored AI keys publicly reachable again.
    pass
