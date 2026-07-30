"""chapter.neet_weightage_marks — the input to "marks at risk"

Ranking the syllabus by mastery percentage is the wrong ordering: a 60% in a
4-mark chapter matters less than an 85% in a 20-mark one. Storing weightage per
chapter lets the product rank by marks the student would actually lose, and
keeps the figure editable rather than hard-coded.

Revision ID: 0006_weightage
Revises: 0005_cbt
Create Date: 2026-07-26
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_weightage"
down_revision: str | None = "0005_cbt"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chapter") as batch:
        batch.add_column(sa.Column("neet_weightage_marks", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("chapter") as batch:
        batch.drop_column("neet_weightage_marks")
