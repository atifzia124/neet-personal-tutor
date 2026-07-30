"""CBT exam-engine ORM models.

NEET-UG moves to Computer-Based Test (CBT) from 2027. That is not a cosmetic
change to the mock screen — it changes what is worth measuring:

  * the exam blueprint itself becomes *data* (`ExamPattern`), because no official
    NTA notification exists yet and the pattern will move. Shipping a pattern
    change must be a config row, never a code release.
  * the attempt gains a **server-authoritative** clock and server-side saved
    state (`AttemptAnswerState`), so a refresh, crash or clock-skewed client can
    neither lose work nor steal time.
  * every interaction is recorded in an append-only stream (`AttemptEvent`).
    This is the moat: a look-alike exam UI is a month of work, but the
    behavioural analysis underneath it — answer-changing, time-to-abandon,
    fatigue decay, palette discipline — is only possible if the events exist.
  * the derived diagnosis is persisted (`CbtReport`) so it can be re-read by
    analytics, the planner and the parent console without re-deriving.

The existing `MockTestAttempt` remains the single attempt entity (extended with
CBT columns) so the error notebook, learning model and analytics keep working
unchanged.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class ExamMode(str, enum.Enum):
    """Delivery mode of an exam blueprint."""

    cbt = "cbt"          # on-screen, question-at-a-time (NEET-UG from 2027)
    omr = "omr"          # pen-and-paper booklet + OMR sheet (NEET-UG to 2026)


class PaletteState(str, enum.Enum):
    """The five NTA question-palette states, exactly as the real interface uses
    them. Simplifying these (a common shortcut) trains the wrong habit: students
    must learn that 'answered AND marked for review' still counts as answered."""

    not_visited = "not_visited"
    not_answered = "not_answered"
    answered = "answered"
    marked = "marked"
    answered_marked = "answered_marked"


class AttemptEventType(str, enum.Enum):
    """Append-only interaction vocabulary. Everything in the CBT report is
    derived from these — nothing is computed on the client."""

    attempt_started = "attempt_started"
    instructions_read = "instructions_read"
    question_viewed = "question_viewed"
    question_left = "question_left"
    answer_saved = "answer_saved"
    answer_changed = "answer_changed"
    answer_cleared = "answer_cleared"
    marked_for_review = "marked_for_review"
    unmarked = "unmarked"
    section_switched = "section_switched"
    palette_jump = "palette_jump"
    focus_lost = "focus_lost"
    focus_regained = "focus_regained"
    heartbeat = "heartbeat"
    submit_requested = "submit_requested"
    auto_submitted = "auto_submitted"


class ExamPattern(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A versioned exam blueprint — sections, counts, marking, timing, and the
    navigation/palette rules the simulator must obey.

    Deliberately data, not code. As of July 2026 the 2027 CBT switch is confirmed
    by NTA (to the Supreme Court) and the Education Minister, but *no official
    notification has been published*. `is_provisional` and `source_note` carry
    that uncertainty into the product instead of hiding it.
    """

    __tablename__ = "exam_pattern"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_exam_pattern_code_version"),)

    code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    version: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[ExamMode] = mapped_column(Enum(ExamMode, name="exam_mode"), nullable=False)

    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    total_questions: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    total_marks: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    marks_correct: Mapped[int] = mapped_column(SmallInteger, default=4, nullable=False)
    marks_incorrect: Mapped[int] = mapped_column(SmallInteger, default=-1, nullable=False)

    # [{key, label, subject, question_count, marks_correct?, marks_incorrect?}]
    sections: Mapped[list] = mapped_column(PortableJSON, nullable=False)
    # Navigation/interface rules the simulator enforces. See DEFAULT_NAVIGATION.
    navigation: Mapped[dict] = mapped_column(PortableJSON, nullable=False)

    # Honest labelling: the 2027 pattern is announced, not notified.
    is_provisional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AttemptAnswerState(UUIDPrimaryKeyMixin, Base):
    """Server-side saved state for one question in one attempt.

    This — not the client's submit payload — is the source of truth at grading
    time. A mock that loses ninety minutes of work to a refresh destroys trust
    permanently, and a client that submits its own answers is trivially forgeable.
    """

    __tablename__ = "attempt_answer_state"
    __table_args__ = (
        UniqueConstraint("mock_attempt_id", "question_id", name="uq_answer_state_attempt_question"),
    )

    mock_attempt_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("mock_test_attempt.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    display_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    section_key: Mapped[str | None] = mapped_column(String(40), nullable=True)

    selected_option_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("question_option.id"), nullable=True
    )
    # The student's FIRST committed answer, kept forever. The gap between this
    # and `selected_option_id` is the answer-change ledger.
    first_option_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("question_option.id"), nullable=True
    )
    palette_state: Mapped[PaletteState] = mapped_column(
        Enum(PaletteState, name="palette_state"),
        default=PaletteState.not_visited,
        nullable=False,
    )
    visit_count: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    change_count: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    clear_count: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    # Total dwell time across every visit, in milliseconds (client-reported,
    # server-clamped). Distinct from `Attempt.time_taken_seconds`, which is the
    # single-answer timing the evaluator uses.
    total_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AttemptEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only interaction stream. Never updated, never deleted.

    `seq` is assigned by the server per attempt so replay order survives
    out-of-order or retried sync batches; `client_elapsed_ms` keeps the student's
    own timeline for pacing analysis without trusting it for scoring.
    """

    __tablename__ = "attempt_event"
    __table_args__ = (UniqueConstraint("mock_attempt_id", "seq", name="uq_attempt_event_seq"),)

    mock_attempt_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("mock_test_attempt.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[AttemptEventType] = mapped_column(
        Enum(AttemptEventType, name="attempt_event_type"), nullable=False
    )
    question_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="SET NULL"), nullable=True
    )
    from_option_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    to_option_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    section_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    client_elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dwell_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    server_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CbtReport(UUIDPrimaryKeyMixin, Base):
    """The persisted CBT diagnosis for one attempt.

    Deterministic and LLM-free by design (roadmap guardrail: prediction and
    scheduling stay explainable). Every number here is reproducible from
    `AttemptEvent` + `Attempt` + `AttemptAnswerState`.
    """

    __tablename__ = "cbt_report"

    mock_attempt_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("mock_test_attempt.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # ---- answer-change ledger (the headline CBT metric) ----
    changes_total: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    changed_right_to_wrong: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    changed_wrong_to_right: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    changed_wrong_to_wrong: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    marks_delta_from_changes: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    # ---- pacing ----
    avg_seconds_per_question: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    seconds_on_unanswered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_seconds_to_abandon: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    slowest_questions: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)

    # ---- palette discipline ----
    marked_total: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    marked_revisited: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    marked_left_unanswered: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    thrashed_questions: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    # ---- fatigue + section pacing ----
    fatigue_blocks: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)
    section_pacing: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)

    # ---- interface friction ----
    focus_losses: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    palette_jumps: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    # [{code, severity, title, detail, drill}] — coachable defects, not charts.
    findings: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)

    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# Navigation defaults the simulator enforces when a pattern omits a key.
DEFAULT_NAVIGATION: dict = {
    "reading_period_minutes": 15,   # NTA shows instructions before the clock starts
    "section_locked": False,        # NEET allows free movement between sections
    "allow_back": True,
    "allow_clear_response": True,
    "allow_mark_for_review": True,
    "allow_question_paper_view": True,
    "calculator": "none",           # NEET provides no calculator
    "rough_sheet": "physical",      # sheets are handed out at the centre
    "lock_viewport_width": 1366,    # centre machines are small; train on small
    "block_copy_paste": True,
    "block_context_menu": True,
    "autosave_seconds": 10,
    "warn_minutes_remaining": [30, 10, 5],
}


class ScheduledTestStatus(str, enum.Enum):
    """Lifecycle of an admin-authored test.

    `draft` is separate from `published` on purpose: building a paper and
    committing to a date are different decisions, and a half-built paper
    appearing on students' screens is the failure mode worth designing out.
    `cancelled` is kept rather than deleted so a student who already sat it
    still has their result.
    """

    draft = "draft"
    published = "published"
    cancelled = "cancelled"


class ScheduledTest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An admin-scheduled test that opens and closes at a fixed time.

    This is the virtual equivalent of the mock exam a coaching centre runs on a
    Sunday morning: everyone sits the same paper in the same window, so the
    resulting scores are comparable in a way that self-serve practice never is.
    That comparability is the entire point — it is why the window is enforced on
    the server (see `ScheduledTestService`) rather than merely hidden in the UI.

    The paper is built once at publish time from the seeded question bank
    according to `blueprint`, then frozen into `MockTestQuestion` rows. Building
    per-student would be a different exam for each of them; building at publish
    time means a leaked screenshot is a leak of the real paper, which is the
    same risk a physical centre carries and the same one invigilation addresses.
    """

    __tablename__ = "scheduled_test"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The paper. Created when the test is published.
    mock_test_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("mock_test.id", ondelete="RESTRICT"), nullable=True
    )
    exam_pattern_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("exam_pattern.id"), nullable=True
    )

    # How to draw the paper from the bank:
    #   {"chapters": [{"chapter_id": "...", "count": 20}, ...], "difficulty_mix": {...}}
    # Kept as data so the same test can be rebuilt, audited, or cloned for the
    # next batch without anyone re-deriving what was intended.
    blueprint: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)

    status: Mapped[ScheduledTestStatus] = mapped_column(
        Enum(ScheduledTestStatus, name="scheduled_test_status"),
        default=ScheduledTestStatus.draft,
        nullable=False,
        index=True,
    )

    # The window. Both are absolute UTC instants; the client renders them in
    # local time but never decides whether they have passed.
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Minutes allowed once started. Separate from the window: a 180-minute paper
    # in a 240-minute window lets students choose when to start, while still
    # guaranteeing everyone gets the same time on the clock.
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    # Null means platform-wide. Set means the test belongs to one institute and
    # is offered only to its batches — two institutes' series never mix.
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("batch.id", ondelete="CASCADE"), nullable=True
    )

    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
