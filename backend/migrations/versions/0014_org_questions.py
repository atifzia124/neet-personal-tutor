"""question.organisation_id — an institute may bring its own questions

Nullable, and null means the platform wrote it. That single column is what lets
an institute upload the paper it has been setting for eleven years without
forking the question model: their rows sit under the same concept, and therefore
the same chapter, so scoring, reports and weak-chapter analytics all work on
them with no special case downstream.

Indexed because every platform-facing pool now filters on it. That filter is the
whole safety property — an institute's paper appearing in another student's
practice queue is the worst thing this table could do — so it must be cheap
enough that nobody is ever tempted to drop it.

Revision ID: 0014_org_questions
Revises: 0013_content_due_on
Create Date: 2026-07-31
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0014_org_questions"
down_revision: str | None = "0013_content_due_on"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Batch mode, because SQLite cannot ALTER a table to add a foreign key and
    # the test suite runs on SQLite. On PostgreSQL this emits the plain ALTERs;
    # on SQLite it does the copy-and-move. Constraints are named explicitly so
    # the downgrade can find them — an unnamed constraint gets a generated name
    # that differs between databases.
    with op.batch_alter_table("question") as batch:
        batch.add_column(sa.Column("organisation_id", app.db.types.GUID(), nullable=True))
        batch.create_foreign_key(
            "fk_question_organisation_id",
            "organisation",
            ["organisation_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index(
        "ix_question_organisation_id", "question", ["organisation_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_question_organisation_id", table_name="question")
    with op.batch_alter_table("question") as batch:
        batch.drop_constraint("fk_question_organisation_id", type_="foreignkey")
        batch.drop_column("organisation_id")
