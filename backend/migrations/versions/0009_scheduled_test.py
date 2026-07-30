"""scheduled_test — admin-authored papers that open and close at a fixed time

The virtual equivalent of a coaching centre's Sunday mock: one paper, one
window, comparable scores. The window lives here rather than in the client so
"the test is closed" is a fact the server owns.

`mock_test_attempt` gains a nullable link back, so a scheduled sitting reuses
the whole existing attempt, grading, report and error-notebook path instead of
growing a parallel one.

Revision ID: 0009_scheduled_test
Revises: 0008_recall_item
Create Date: 2026-07-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0009_scheduled_test"
down_revision: str | None = "0008_recall_item"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("scheduled_test",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("mock_test_id", app.db.types.GUID(), nullable=True),
        sa.Column("exam_pattern_id", app.db.types.GUID(), nullable=True),
        sa.Column("blueprint", app.db.types.PortableJSON(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("draft", "published", "cancelled", name="scheduled_test_status"),
            nullable=False,
        ),
        sa.Column("opens_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closes_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("created_by_id", app.db.types.GUID(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["mock_test_id"], ["mock_test.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["exam_pattern_id"], ["exam_pattern.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["app_user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_scheduled_test_status"), "scheduled_test", ["status"])
    op.create_index(op.f("ix_scheduled_test_opens_at"), "scheduled_test", ["opens_at"])

    with op.batch_alter_table("mock_test_attempt") as batch:
        batch.add_column(sa.Column("scheduled_test_id", app.db.types.GUID(), nullable=True))
        batch.create_foreign_key(
            "fk_mock_attempt_scheduled_test", "scheduled_test", ["scheduled_test_id"], ["id"],
        )
        # One sitting per student. Without this a refresh during a flaky network
        # could open a second attempt and quietly discard the first one's answers.
        batch.create_unique_constraint(
            "uq_mock_attempt_scheduled_student", ["scheduled_test_id", "student_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("mock_test_attempt") as batch:
        batch.drop_constraint("uq_mock_attempt_scheduled_student", type_="unique")
        batch.drop_constraint("fk_mock_attempt_scheduled_test", type_="foreignkey")
        batch.drop_column("scheduled_test_id")
    op.drop_index(op.f("ix_scheduled_test_opens_at"), table_name="scheduled_test")
    op.drop_index(op.f("ix_scheduled_test_status"), table_name="scheduled_test")
    op.drop_table("scheduled_test")
    sa.Enum(name="scheduled_test_status").drop(op.get_bind(), checkfirst=True)
