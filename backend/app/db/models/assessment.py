"""Assessment cluster ORM models (Phase 3 §5): questions, options,
misconceptions, practice sessions, attempts, evaluations, and mock tests.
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class QuestionType(str, enum.Enum):
    mcq_single = "mcq_single"
    assertion_reason = "assertion_reason"
    case_study = "case_study"
    numerical = "numerical"
    image_based = "image_based"


class Difficulty(str, enum.Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"
    neet_level = "neet_level"


class QuestionOrigin(str, enum.Enum):
    curated = "curated"
    ai_generated = "ai_generated"
    pyq = "pyq"


class QuestionStatus(str, enum.Enum):
    draft = "draft"
    pending_review = "pending_review"
    approved = "approved"
    rejected = "rejected"
    retired = "retired"


class SessionMode(str, enum.Enum):
    adaptive = "adaptive"
    chapter = "chapter"
    concept = "concept"
    custom = "custom"
    revision = "revision"


class SessionStatus(str, enum.Enum):
    in_progress = "in_progress"
    completed = "completed"
    abandoned = "abandoned"


class MockType(str, enum.Enum):
    full = "full"
    subject = "subject"
    chapter = "chapter"
    custom = "custom"


class MockAttemptStatus(str, enum.Enum):
    in_progress = "in_progress"
    submitted = "submitted"
    evaluated = "evaluated"
    expired = "expired"


class Question(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A question. Platform-owned when `organisation_id` is null.

    **The nullable owner is what lets an institute bring its own paper without
    forking the model.** An institute that has been writing its own questions
    for eleven years will not adopt a tool that says "use ours instead", so
    theirs live in the same table, sit under the same concept — and therefore
    the same chapter — and flow through the same scoring, the same report and
    the same weak-chapter analytics with no special case anywhere downstream.

    The one rule that must never bend: a question with an owner is drawn *only*
    for that institute. Every platform-facing pool filters on
    `organisation_id IS NULL`, because an institute's paper leaking into another
    student's practice queue is the single worst thing this table could do.
    """

    __tablename__ = "question"

    # Null means the platform wrote it and anyone may be served it.
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=True, index=True
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    learning_objective_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("learning_objective.id"), nullable=True
    )
    q_type: Mapped[QuestionType] = mapped_column(
        Enum(QuestionType, name="question_type"), nullable=False
    )
    origin: Mapped[QuestionOrigin] = mapped_column(
        Enum(QuestionOrigin, name="question_origin"), nullable=False
    )
    status: Mapped[QuestionStatus] = mapped_column(
        Enum(QuestionStatus, name="question_status"),
        default=QuestionStatus.draft,
        nullable=False,
        index=True,
    )
    difficulty: Mapped[Difficulty] = mapped_column(
        Enum(Difficulty, name="difficulty"), nullable=False, index=True
    )
    bloom_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    passage: Mapped[str | None] = mapped_column(Text, nullable=True)
    correct_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    common_mistakes: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_seconds: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    generation_meta: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    times_served: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    times_correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    options: Mapped[list[QuestionOption]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionOption.display_order"
    )


class QuestionOption(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "question_option"
    __table_args__ = (UniqueConstraint("question_id", "label", name="uq_question_option_label"),)

    question_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(1), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    misconception_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("misconception.id"), nullable=True
    )
    display_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    question: Mapped[Question] = relationship(back_populates="options")


class Misconception(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "misconception"

    concept_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("concept.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PracticeSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "practice_session"

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[SessionMode] = mapped_column(Enum(SessionMode, name="session_mode"), nullable=False)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("subject.id"), nullable=True)
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("chapter.id"), nullable=True)
    concept_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("concept.id"), nullable=True)
    status: Mapped[SessionStatus] = mapped_column(
        Enum(SessionStatus, name="session_status"), default=SessionStatus.in_progress, nullable=False
    )
    question_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Attempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "attempt"

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    practice_session_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("practice_session.id", ondelete="SET NULL"), nullable=True, index=True
    )
    mock_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("mock_test_attempt.id", ondelete="SET NULL"), nullable=True, index=True
    )
    selected_option_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("question_option.id"), nullable=True
    )
    numeric_answer: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    time_taken_seconds: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    self_confidence: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    evaluation: Mapped[Evaluation | None] = relationship(
        back_populates="attempt", uselist=False
    )


class Evaluation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation"

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("attempt.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    misconception_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("misconception.id"), nullable=True
    )
    error_category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_likely_guess: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence_estimate: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    attempt: Mapped[Attempt] = relationship(back_populates="evaluation")


class MockTest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "mock_test"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    mock_type: Mapped[MockType] = mapped_column(Enum(MockType, name="mock_type"), nullable=False)
    total_questions: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    total_marks: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    negative_marking: Mapped[float] = mapped_column(Numeric(3, 2), default=1.00, nullable=False)
    is_ai_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    questions: Mapped[list[MockTestQuestion]] = relationship(
        back_populates="mock_test", cascade="all, delete-orphan",
        order_by="MockTestQuestion.display_order",
    )


class MockTestQuestion(Base):
    __tablename__ = "mock_test_question"

    mock_test_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("mock_test.id", ondelete="CASCADE"), primary_key=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="RESTRICT"), primary_key=True
    )
    display_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    marks: Mapped[int] = mapped_column(SmallInteger, default=4, nullable=False)

    mock_test: Mapped[MockTest] = relationship(back_populates="questions")


class MockTestAttempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "mock_test_attempt"
    __table_args__ = (
        # One sitting per student per scheduled test. Null scheduled_test_id
        # rows (self-serve mocks) are exempt, since NULLs don't collide.
        UniqueConstraint(
            "scheduled_test_id", "student_id", name="uq_mock_attempt_scheduled_student"
        ),
    )

    mock_test_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("mock_test.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[MockAttemptStatus] = mapped_column(
        Enum(MockAttemptStatus, name="mock_attempt_status"),
        default=MockAttemptStatus.in_progress,
        nullable=False,
    )
    score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    accuracy_pct: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    time_used_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject_breakdown: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ---- CBT engine (NEET-UG goes computer-based from 2027) ----
    # The blueprint this attempt was delivered under. Null for legacy attempts
    # taken before the exam pattern became a versioned config row.
    exam_pattern_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("exam_pattern.id"), nullable=True
    )
    # Server-authoritative deadline. The client's countdown is decoration; this
    # is what decides whether an answer arrived in time. Set once at start and
    # never extended, so a paused tab, a changed system clock or a slow network
    # can neither gift nor steal exam time.
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Last successful sync — powers crash detection and resume.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Monotonic event counter for this attempt (see AttemptEvent.seq).
    event_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Device/viewport the attempt ran on. "CBT realism" is only a claim we can
    # make if we know the student actually practised at exam-centre screen size.
    client_meta: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)

    # Set when this attempt is a sitting of an admin-scheduled test. Nullable
    # because self-serve mocks are still the common case; a scheduled sitting
    # reuses this same attempt row so grading, the report, the error notebook
    # and the learning model all keep working without a parallel path.
    scheduled_test_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("scheduled_test.id"), nullable=True
    )


class QuestionBookmark(UUIDPrimaryKeyMixin, Base):
    """A student-saved question (error-notebook companion: 'come back to this')."""

    __tablename__ = "question_bookmark"
    __table_args__ = (
        UniqueConstraint("student_id", "question_id", name="uq_bookmark_student_question"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("question.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
