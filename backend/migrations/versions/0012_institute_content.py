"""institute_content — study material an institute shares with its students

Files and links in one table, because they are the same thing to a student:
something their teacher put in front of them. `organisation_id` is not nullable
and cascades on delete, which is what makes "your content leaves with you" a
structural fact rather than a support process.

Revision ID: 0012_institute_content
Revises: 0011_institute_tenancy
Create Date: 2026-07-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0012_institute_content"
down_revision: str | None = "0011_institute_tenancy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("institute_content",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("organisation_id", app.db.types.GUID(), nullable=False),
        sa.Column("batch_id", app.db.types.GUID(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum("notes", "assignment", "video", "reference", name="content_kind"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("storage_key", sa.String(length=400), nullable=True),
        sa.Column("original_filename", sa.String(length=200), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("external_url", sa.Text(), nullable=True),
        sa.Column("subject_id", app.db.types.GUID(), nullable=True),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=True),
        sa.Column("topic", sa.String(length=160), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False),
        sa.Column("uploaded_by_id", app.db.types.GUID(), nullable=True),
        sa.Column("download_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisation.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_id"], ["batch.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subject.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploaded_by_id"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_institute_content_organisation_id"), "institute_content", ["organisation_id"]
    )
    op.create_index(op.f("ix_institute_content_batch_id"), "institute_content", ["batch_id"])
    op.create_index(op.f("ix_institute_content_chapter_id"), "institute_content", ["chapter_id"])
    op.create_index(op.f("ix_institute_content_kind"), "institute_content", ["kind"])
    op.create_index(
        op.f("ix_institute_content_is_published"), "institute_content", ["is_published"]
    )

    # A faculty member writes questions and uploads material; an owner also
    # manages people and billing. Nullable-free with a default so existing
    # teachers keep working.
    with op.batch_alter_table("teacher_profile") as batch:
        batch.add_column(
            sa.Column("is_faculty", sa.Boolean(), nullable=False, server_default=sa.true())
        )


def downgrade() -> None:
    with op.batch_alter_table("teacher_profile") as batch:
        batch.drop_column("is_faculty")

    op.drop_index(op.f("ix_institute_content_is_published"), table_name="institute_content")
    op.drop_index(op.f("ix_institute_content_kind"), table_name="institute_content")
    op.drop_index(op.f("ix_institute_content_chapter_id"), table_name="institute_content")
    op.drop_index(op.f("ix_institute_content_batch_id"), table_name="institute_content")
    op.drop_index(op.f("ix_institute_content_organisation_id"), table_name="institute_content")
    op.drop_table("institute_content")
    sa.Enum(name="content_kind").drop(op.get_bind(), checkfirst=True)
