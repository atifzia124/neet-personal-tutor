"""question_bookmark — student-saved questions (error notebook companion)

Revision ID: 0003_bookmark
Revises: 0002_schema
Create Date: 2026-07-10
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID column type)

revision: str = "0003_bookmark"
down_revision: str | None = "0002_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("question_bookmark",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("question_id", app.db.types.GUID(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["question.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "question_id", name="uq_bookmark_student_question"),
    )
    op.create_index(
        op.f("ix_question_bookmark_student_id"), "question_bookmark", ["student_id"]
    )
    op.create_index(
        op.f("ix_question_bookmark_question_id"), "question_bookmark", ["question_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_question_bookmark_question_id"), table_name="question_bookmark")
    op.drop_index(op.f("ix_question_bookmark_student_id"), table_name="question_bookmark")
    op.drop_table("question_bookmark")
