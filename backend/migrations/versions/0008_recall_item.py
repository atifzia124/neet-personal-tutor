"""recall_item — NCERT cloze and exception decks, plus the card link

The item is shared content (an NCERT sentence with one term hidden); the card
is one student's schedule for it. Keeping them apart means a regenerated deck
does not disturb anyone's review history.

Revision ID: 0008_recall_item
Revises: 0007_revision_card
Create Date: 2026-07-27
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0008_recall_item"
down_revision: str | None = "0007_revision_card"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table("recall_item",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("concept_id", app.db.types.GUID(), nullable=True),
        sa.Column("chapter_id", app.db.types.GUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("options", app.db.types.PortableJSON(), nullable=True),
        sa.Column("source_sentence", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["concept_id"], ["concept.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapter.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_recall_item_chapter_id"), "recall_item", ["chapter_id"])
    op.create_index(op.f("ix_recall_item_concept_id"), "recall_item", ["concept_id"])
    op.create_index(op.f("ix_recall_item_kind"), "recall_item", ["kind"])

    with op.batch_alter_table("revision_card") as batch:
        batch.add_column(sa.Column("recall_item_id", app.db.types.GUID(), nullable=True))
        batch.create_foreign_key(
            "fk_revision_card_recall_item", "recall_item", ["recall_item_id"], ["id"],
            ondelete="CASCADE",
        )
        # Restarting a deck must not stack a second copy of the same item into
        # the student's queue.
        batch.create_unique_constraint(
            "uq_revision_card_recall_item", ["student_id", "recall_item_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("revision_card") as batch:
        batch.drop_constraint("uq_revision_card_recall_item", type_="unique")
        batch.drop_constraint("fk_revision_card_recall_item", type_="foreignkey")
        batch.drop_column("recall_item_id")
    op.drop_table("recall_item")
