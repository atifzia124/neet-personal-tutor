"""fee_record and notice — what an institute tells families

**Neither of these takes money.** `fee_record` is a ledger the institute keeps,
not a payment processor: nothing here settles, refunds or reconciles. Handling
payments is PCI scope and a different business, and the institute already has a
way to collect. What they do not have is a parent who can see what is due
without phoning the front desk.

Amounts are whole rupees in an integer. A float here would eventually show a
parent ₹24,999.999999, and fractions of a rupee do not exist in this market.

Revision ID: 0015_fees_and_notices
Revises: 0014_org_questions
Create Date: 2026-07-31
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0015_fees_and_notices"
down_revision: str | None = "0014_org_questions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Inline enum rather than a named type created separately, so the same
    # migration runs on SQLite (which has no enum) and PostgreSQL.
    op.create_table("fee_record",
        sa.Column("id", app.db.types.GUID(), primary_key=True),
        sa.Column("organisation_id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("batch_id", app.db.types.GUID(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("due", "paid", "waived", name="fee_status"),
            nullable=False,
            server_default="due",
        ),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisation.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_id"], ["batch.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_fee_record_organisation_id", "fee_record", ["organisation_id"])
    op.create_index("ix_fee_record_student_id", "fee_record", ["student_id"])
    op.create_index("ix_fee_record_due_on", "fee_record", ["due_on"])
    op.create_index("ix_fee_record_status", "fee_record", ["status"])

    op.create_table("notice",
        sa.Column("id", app.db.types.GUID(), primary_key=True),
        sa.Column("organisation_id", app.db.types.GUID(), nullable=False),
        sa.Column("batch_id", app.db.types.GUID(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("audience", sa.String(20), nullable=False, server_default="everyone"),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", app.db.types.GUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisation.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_id"], ["batch.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["app_user.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_notice_organisation_id", "notice", ["organisation_id"])
    op.create_index("ix_notice_batch_id", "notice", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_notice_batch_id", table_name="notice")
    op.drop_index("ix_notice_organisation_id", table_name="notice")
    op.drop_table("notice")

    op.drop_index("ix_fee_record_status", table_name="fee_record")
    op.drop_index("ix_fee_record_due_on", table_name="fee_record")
    op.drop_index("ix_fee_record_student_id", table_name="fee_record")
    op.drop_index("ix_fee_record_organisation_id", table_name="fee_record")
    op.drop_table("fee_record")
    # PostgreSQL keeps the type after the table goes; SQLite has none to drop.
    sa.Enum(name="fee_status").drop(op.get_bind(), checkfirst=True)
