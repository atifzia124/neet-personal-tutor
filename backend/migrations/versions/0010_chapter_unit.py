"""chapter.unit_number / unit_title — the NCERT unit a chapter belongs to

Every NCERT science textbook groups chapters into units, and that is the
heading students, teachers and the syllabus document share. Botany/Zoology is a
NEET *paper* split with no Physics or Chemistry equivalent, so grouping the UI
on it would have needed rebuilding the moment a second subject arrived.

Nullable, because a subject may be loaded before its unit map is written.

Revision ID: 0010_chapter_unit
Revises: 0009_scheduled_test
Create Date: 2026-07-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_chapter_unit"
down_revision: str | None = "0009_scheduled_test"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chapter") as batch:
        batch.add_column(sa.Column("unit_number", sa.SmallInteger(), nullable=True))
        batch.add_column(sa.Column("unit_title", sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("chapter") as batch:
        batch.drop_column("unit_title")
        batch.drop_column("unit_number")
