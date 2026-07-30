"""organisation / batch / batch_membership / teacher_profile — B2B tenancy

The student account stays independent on purpose: no organisation_id is added
to student_profile. An institute reaches a student only through a membership in
one of its own batches, which is what makes "your data stays yours, on both
sides" a checkable property rather than a promise.

`scheduled_test` gains a nullable organisation/batch, so an institute's test
series is visible only to its own batches. Null means platform-wide, which is
what the existing rows are.

Revision ID: 0011_institute_tenancy
Revises: 0010_chapter_unit
Create Date: 2026-07-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0011_institute_tenancy"
down_revision: str | None = "0010_chapter_unit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("organisation",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("logo_url", sa.Text(), nullable=True),
        sa.Column("primary_colour", sa.String(length=9), nullable=True),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("contact_phone", sa.String(length=20), nullable=True),
        sa.Column("seats", sa.Integer(), nullable=True),
        sa.Column("contract_ends_on", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_organisation_slug"),
    )
    op.create_index(op.f("ix_organisation_slug"), "organisation", ["slug"])
    op.create_index(op.f("ix_organisation_is_active"), "organisation", ["is_active"])

    op.create_table("batch",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("organisation_id", app.db.types.GUID(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("target_year", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisation.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organisation_id", "slug", name="uq_batch_org_slug"),
    )
    op.create_index(op.f("ix_batch_organisation_id"), "batch", ["organisation_id"])

    op.create_table("batch_membership",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("batch_id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("roll_number", sa.String(length=40), nullable=True),
        sa.Column("status", sa.Enum("active", "removed", name="membership_status"),
                  nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["batch.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", "student_id", name="uq_batch_membership"),
    )
    op.create_index(op.f("ix_batch_membership_batch_id"), "batch_membership", ["batch_id"])
    op.create_index(op.f("ix_batch_membership_student_id"), "batch_membership", ["student_id"])
    op.create_index(op.f("ix_batch_membership_status"), "batch_membership", ["status"])

    op.create_table("teacher_profile",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("user_id", app.db.types.GUID(), nullable=False),
        sa.Column("organisation_id", app.db.types.GUID(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("is_owner", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisation.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(
        op.f("ix_teacher_profile_organisation_id"), "teacher_profile", ["organisation_id"]
    )

    # A scheduled test may now belong to an institute. Null = platform-wide,
    # which is what every existing row is.
    with op.batch_alter_table("scheduled_test") as batch:
        batch.add_column(sa.Column("organisation_id", app.db.types.GUID(), nullable=True))
        batch.add_column(sa.Column("batch_id", app.db.types.GUID(), nullable=True))
        batch.create_foreign_key(
            "fk_scheduled_test_organisation", "organisation", ["organisation_id"], ["id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "fk_scheduled_test_batch", "batch", ["batch_id"], ["id"], ondelete="CASCADE"
        )

    # PostgreSQL needs the new enum value added before it can be stored.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'teacher'")


def downgrade() -> None:
    with op.batch_alter_table("scheduled_test") as batch:
        batch.drop_constraint("fk_scheduled_test_batch", type_="foreignkey")
        batch.drop_constraint("fk_scheduled_test_organisation", type_="foreignkey")
        batch.drop_column("batch_id")
        batch.drop_column("organisation_id")

    op.drop_table("teacher_profile")
    op.drop_table("batch_membership")
    op.drop_table("batch")
    op.drop_table("organisation")
    sa.Enum(name="membership_status").drop(op.get_bind(), checkfirst=True)
    # `user_role` keeps its 'teacher' value: PostgreSQL cannot drop an enum
    # label, and an unused label is harmless.
