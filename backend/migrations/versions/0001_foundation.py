"""baseline: enable Postgres extensions (portable no-op on SQLite)

Revision ID: 0001_foundation
Revises:
Create Date: 2026-07-08

The full schema is created by 0002 from the ORM metadata using dialect-portable
column types (GUID/EmailType/PortableJSON), so the same migration chain runs on
both PostgreSQL (production) and SQLite (dev/beta). This baseline only prepares
the Postgres-specific extensions that CITEXT columns require.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')
        op.execute('CREATE EXTENSION IF NOT EXISTS "citext"')


def downgrade() -> None:
    # Leave extensions in place on downgrade — other objects may depend on them.
    pass
