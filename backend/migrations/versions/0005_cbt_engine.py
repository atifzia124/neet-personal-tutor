"""CBT exam engine: exam_pattern, attempt_answer_state, attempt_event, cbt_report
and the server-authoritative columns on mock_test_attempt.

Revision ID: 0005_cbt
Revises: 0004_reader
Create Date: 2026-07-26
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types  # noqa: F401  (portable GUID/PortableJSON column types)

revision: str = "0005_cbt"
down_revision: str | None = "0004_reader"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Declared inline in `create_table` (the convention of 0002), so SQLAlchemy emits
# CREATE TYPE for us on PostgreSQL and a CHECK constraint on SQLite. They are NOT
# pre-created here: doing so makes `create_table` issue a second CREATE TYPE and
# Postgres rejects the duplicate. They ARE dropped explicitly in `downgrade`,
# because `drop_table` leaves Postgres enum types behind and the upgrade →
# downgrade → upgrade round-trip would then fail on the second upgrade.
_EXAM_MODE = sa.Enum("cbt", "omr", name="exam_mode")
_PALETTE_STATE = sa.Enum(
    "not_visited", "not_answered", "answered", "marked", "answered_marked",
    name="palette_state",
)
_EVENT_TYPE = sa.Enum(
    "attempt_started", "instructions_read", "question_viewed", "question_left",
    "answer_saved", "answer_changed", "answer_cleared", "marked_for_review",
    "unmarked", "section_switched", "palette_jump", "focus_lost",
    "focus_regained", "heartbeat", "submit_requested", "auto_submitted",
    name="attempt_event_type",
)


def upgrade() -> None:
    # ---- the exam blueprint as versioned config, not code ----
    op.create_table("exam_pattern",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("version", sa.SmallInteger(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("mode", _EXAM_MODE, nullable=False),
        sa.Column("duration_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("total_questions", sa.SmallInteger(), nullable=False),
        sa.Column("total_marks", sa.SmallInteger(), nullable=False),
        sa.Column("marks_correct", sa.SmallInteger(), nullable=False),
        sa.Column("marks_incorrect", sa.SmallInteger(), nullable=False),
        sa.Column("sections", app.db.types.PortableJSON(), nullable=False),
        sa.Column("navigation", app.db.types.PortableJSON(), nullable=False),
        sa.Column("is_provisional", sa.Boolean(), nullable=False),
        sa.Column("source_note", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", "version", name="uq_exam_pattern_code_version"),
    )
    op.create_index(op.f("ix_exam_pattern_code"), "exam_pattern", ["code"])
    op.create_index(op.f("ix_exam_pattern_is_active"), "exam_pattern", ["is_active"])

    # ---- server-authoritative attempt columns ----
    with op.batch_alter_table("mock_test_attempt") as batch:
        batch.add_column(sa.Column("exam_pattern_id", app.db.types.GUID(), nullable=True))
        batch.add_column(sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("event_seq", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("client_meta", app.db.types.PortableJSON(), nullable=True))
        batch.create_foreign_key(
            "fk_mock_attempt_exam_pattern", "exam_pattern", ["exam_pattern_id"], ["id"]
        )

    # ---- server-side saved answer state (source of truth at grading time) ----
    op.create_table("attempt_answer_state",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("mock_attempt_id", app.db.types.GUID(), nullable=False),
        sa.Column("question_id", app.db.types.GUID(), nullable=False),
        sa.Column("display_order", sa.SmallInteger(), nullable=False),
        sa.Column("section_key", sa.String(length=40), nullable=True),
        sa.Column("selected_option_id", app.db.types.GUID(), nullable=True),
        sa.Column("first_option_id", app.db.types.GUID(), nullable=True),
        sa.Column("palette_state", _PALETTE_STATE, nullable=False),
        sa.Column("visit_count", sa.SmallInteger(), nullable=False),
        sa.Column("change_count", sa.SmallInteger(), nullable=False),
        sa.Column("clear_count", sa.SmallInteger(), nullable=False),
        sa.Column("total_ms", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["mock_attempt_id"], ["mock_test_attempt.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["question.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["selected_option_id"], ["question_option.id"]),
        sa.ForeignKeyConstraint(["first_option_id"], ["question_option.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("mock_attempt_id", "question_id", name="uq_answer_state_attempt_question"),
    )
    op.create_index(op.f("ix_attempt_answer_state_mock_attempt_id"), "attempt_answer_state", ["mock_attempt_id"])
    op.create_index(op.f("ix_attempt_answer_state_question_id"), "attempt_answer_state", ["question_id"])

    # ---- append-only interaction stream (the moat) ----
    op.create_table("attempt_event",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("mock_attempt_id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", _EVENT_TYPE, nullable=False),
        sa.Column("question_id", app.db.types.GUID(), nullable=True),
        sa.Column("from_option_id", app.db.types.GUID(), nullable=True),
        sa.Column("to_option_id", app.db.types.GUID(), nullable=True),
        sa.Column("section_key", sa.String(length=40), nullable=True),
        sa.Column("client_elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("dwell_ms", sa.Integer(), nullable=True),
        sa.Column("payload", app.db.types.PortableJSON(), nullable=True),
        sa.Column("server_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["mock_attempt_id"], ["mock_test_attempt.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["question.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("mock_attempt_id", "seq", name="uq_attempt_event_seq"),
    )
    op.create_index(op.f("ix_attempt_event_mock_attempt_id"), "attempt_event", ["mock_attempt_id"])
    op.create_index(op.f("ix_attempt_event_student_id"), "attempt_event", ["student_id"])

    # ---- persisted, deterministic CBT diagnosis ----
    op.create_table("cbt_report",
        sa.Column("id", app.db.types.GUID(), nullable=False),
        sa.Column("mock_attempt_id", app.db.types.GUID(), nullable=False),
        sa.Column("student_id", app.db.types.GUID(), nullable=False),
        sa.Column("changes_total", sa.SmallInteger(), nullable=False),
        sa.Column("changed_right_to_wrong", sa.SmallInteger(), nullable=False),
        sa.Column("changed_wrong_to_right", sa.SmallInteger(), nullable=False),
        sa.Column("changed_wrong_to_wrong", sa.SmallInteger(), nullable=False),
        sa.Column("marks_delta_from_changes", sa.SmallInteger(), nullable=False),
        sa.Column("avg_seconds_per_question", sa.Numeric(6, 2), nullable=True),
        sa.Column("seconds_on_unanswered", sa.Integer(), nullable=False),
        sa.Column("avg_seconds_to_abandon", sa.Numeric(6, 2), nullable=True),
        sa.Column("slowest_questions", app.db.types.PortableJSON(), nullable=True),
        sa.Column("marked_total", sa.SmallInteger(), nullable=False),
        sa.Column("marked_revisited", sa.SmallInteger(), nullable=False),
        sa.Column("marked_left_unanswered", sa.SmallInteger(), nullable=False),
        sa.Column("thrashed_questions", sa.SmallInteger(), nullable=False),
        sa.Column("fatigue_blocks", app.db.types.PortableJSON(), nullable=True),
        sa.Column("section_pacing", app.db.types.PortableJSON(), nullable=True),
        sa.Column("focus_losses", sa.SmallInteger(), nullable=False),
        sa.Column("palette_jumps", sa.SmallInteger(), nullable=False),
        sa.Column("findings", app.db.types.PortableJSON(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["mock_attempt_id"], ["mock_test_attempt.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["student_profile.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("mock_attempt_id"),
    )
    op.create_index(op.f("ix_cbt_report_student_id"), "cbt_report", ["student_id"])


def downgrade() -> None:
    op.drop_table("cbt_report")
    op.drop_table("attempt_event")
    op.drop_table("attempt_answer_state")

    with op.batch_alter_table("mock_test_attempt") as batch:
        batch.drop_constraint("fk_mock_attempt_exam_pattern", type_="foreignkey")
        batch.drop_column("client_meta")
        batch.drop_column("event_seq")
        batch.drop_column("last_seen_at")
        batch.drop_column("deadline_at")
        batch.drop_column("exam_pattern_id")

    op.drop_table("exam_pattern")

    bind = op.get_bind()
    _EVENT_TYPE.drop(bind, checkfirst=True)
    _PALETTE_STATE.drop(bind, checkfirst=True)
    _EXAM_MODE.drop(bind, checkfirst=True)
