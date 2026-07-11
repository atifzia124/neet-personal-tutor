"""Student-model + learning/planning cluster ORM models (Phase 3 §6):
concept mastery, spaced-repetition schedules, study plans, tutor conversations.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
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
from app.db.mixins import UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class PlanStatus(str, enum.Enum):
    active = "active"
    completed = "completed"
    superseded = "superseded"


class PlanItemType(str, enum.Enum):
    learn_concept = "learn_concept"
    practice = "practice"
    revision = "revision"
    mock_test = "mock_test"
    break_ = "break"


class PlanItemStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    skipped = "skipped"


class MessageRole(str, enum.Enum):
    student = "student"
    tutor = "tutor"
    system = "system"


class ConceptMastery(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "concept_mastery"
    __table_args__ = (
        UniqueConstraint("student_id", "concept_id", name="uq_concept_mastery_student_concept"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mastery_score: Mapped[float] = mapped_column(Numeric(5, 4), default=0, nullable=False)
    retention_score: Mapped[float] = mapped_column(Numeric(5, 4), default=0, nullable=False)
    accuracy: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    avg_time_seconds: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    total_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_practiced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_weak: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    # Aggregated error signal per student-concept — the proprietary intelligence
    # (biology-beta 07.1). Shape:
    #   {"by_category": {"misconception": n, "guess": n, ...},
    #    "by_misconception": {"<name>": n, ...},
    #    "confident_wrong": n}
    error_profile: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @property
    def top_misconception(self) -> str | None:
        by_mis = (self.error_profile or {}).get("by_misconception") or {}
        return max(by_mis, key=by_mis.get) if by_mis else None


class RevisionSchedule(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "revision_schedule"
    __table_args__ = (
        UniqueConstraint("student_id", "concept_id", name="uq_revision_student_concept"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="CASCADE"), nullable=False
    )
    mastery_score: Mapped[float] = mapped_column(Numeric(5, 4), default=0, nullable=False)
    retention_score: Mapped[float] = mapped_column(Numeric(5, 4), default=0, nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    ease_factor: Mapped[float] = mapped_column(Numeric(4, 3), default=2.5, nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    review_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_revision_at: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StudyPlan(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "study_plan"

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[PlanStatus] = mapped_column(
        Enum(PlanStatus, name="plan_status"), default=PlanStatus.active, nullable=False
    )
    generated_by: Mapped[str] = mapped_column(String(30), default="planner_agent", nullable=False)
    rationale: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    items: Mapped[list[StudyPlanItem]] = relationship(
        back_populates="plan", cascade="all, delete-orphan",
        order_by="StudyPlanItem.display_order",
    )


class StudyPlanItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "study_plan_item"

    study_plan_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("study_plan.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_type: Mapped[PlanItemType] = mapped_column(
        Enum(PlanItemType, name="plan_item_type"), nullable=False
    )
    concept_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("concept.id"), nullable=True)
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("chapter.id"), nullable=True)
    title: Mapped[str | None] = mapped_column(String(240), nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    status: Mapped[PlanItemStatus] = mapped_column(
        Enum(PlanItemStatus, name="plan_item_status"), default=PlanItemStatus.pending, nullable=False
    )
    display_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    plan: Mapped[StudyPlan] = relationship(back_populates="items")


class TutorConversation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tutor_conversation"

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    concept_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("concept.id"), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    messages: Mapped[list[TutorMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan",
        order_by="TutorMessage.created_at",
    )


class TutorMessage(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tutor_message"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("tutor_conversation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[MessageRole] = mapped_column(Enum(MessageRole, name="message_role"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)
    token_usage: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation: Mapped[TutorConversation] = relationship(back_populates="messages")
