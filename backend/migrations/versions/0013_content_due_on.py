"""institute_content.due_on — the date a worksheet is actually collected

A date and not a timestamp, deliberately. "Due Friday" is how a teacher sets a
worksheet; storing midnight would make a student late at 00:01 for something
their teacher meant to collect in the evening class.

Indexed because the student's Material screen opens with a "due this week"
lane — that query runs on every load of the page, for every student, and it is
a range scan over a nullable column that is set on a small minority of rows.

Revision ID: 0013_content_due_on
Revises: 0012_institute_content
Create Date: 2026-07-31
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_content_due_on"
down_revision: str | None = "0012_institute_content"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("institute_content", sa.Column("due_on", sa.Date(), nullable=True))
    op.create_index(
        "ix_institute_content_due_on", "institute_content", ["due_on"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_institute_content_due_on", table_name="institute_content")
    op.drop_column("institute_content", "due_on")
