"""revision_card — highlighted lines, scheduled for spaced recall

The reader could already highlight and the app already had an SM-2 engine; they
never spoke, so a highlight was a coloured mark that did nothing afterwards.

Revision ID: 0007_revision_card
Revises: 0006_weightage
Create Date: 2026-07-27
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID column type)

revision: str = "0007_revision_card"
down_revision: str | None = "0006_weightage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("revision_card",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("annotation_id", app.db.types.GUID(), nullable=True),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=False),
        sa.Column("concept_id", app.db.types.GUID(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("front", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("ease_factor", sa.Numeric(4, 3), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("review_count", sa.Integer(), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_due_on", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["annotation_id"], ["annotation.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["concept_id"], ["concept.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("annotation_id", name="uq_revision_card_annotation"),
    )
    op.create_index(op.f("ix_revision_card_student_id"), "revision_card", ["student_id"])
    op.create_index(op.f("ix_revision_card_chapter_id"), "revision_card", ["chapter_id"])
    # The review queue is always "mine, due on or before today".
    op.create_index(op.f("ix_revision_card_next_due_on"), "revision_card", ["next_due_on"])


def downgrade() -> None:
    op.drop_table("revision_card")
