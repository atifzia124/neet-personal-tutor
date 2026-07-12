"""reader tables: reading_block, annotation, reading_progress

Revision ID: 0004_reader
Revises: 0003_bookmark
Create Date: 2026-07-12
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0004_reader"
down_revision: str | None = "0003_bookmark"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("reading_block",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.String(length=20), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page", sa.SmallInteger(), nullable=True),
        sa.Column("section_ref", sa.String(length=20), nullable=True),
        sa.Column("concept_id", app.db.types.GUID(), nullable=True),
        sa.Column("metadata", app.db.types.PortableJSON(), nullable=True),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["concept_id"], ["concept.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chapter_id", "order_index", name="uq_reading_block_order"),
    )
    op.create_index(op.f("ix_reading_block_chapter_id"), "reading_block", ["chapter_id"])

    op.create_table("annotation",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("color", sa.String(length=12), nullable=True),
        sa.Column("start_block_id", app.db.types.GUID(), nullable=True),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_block_id", app.db.types.GUID(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("note_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["start_block_id"], ["reading_block.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["end_block_id"], ["reading_block.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_annotation_student_id"), "annotation", ["student_id"])
    op.create_index(op.f("ix_annotation_chapter_id"), "annotation", ["chapter_id"])

    op.create_table("reading_progress",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=False),
        sa.Column("block_index", sa.Integer(), nullable=False),
        sa.Column("percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "chapter_id", name="uq_reading_progress_student_chapter"),
    )
    op.create_index(op.f("ix_reading_progress_student_id"), "reading_progress", ["student_id"])
    op.create_index(op.f("ix_reading_progress_chapter_id"), "reading_progress", ["chapter_id"])


def downgrade() -> None:
    op.drop_table("reading_progress")
    op.drop_table("annotation")
    op.drop_table("reading_block")
