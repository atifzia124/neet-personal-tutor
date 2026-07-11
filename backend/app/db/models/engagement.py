"""Analytics, prediction & notification cluster ORM models (Phase 3 §7)."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class NotificationChannel(str, enum.Enum):
    in_app = "in_app"
    email = "email"
    push = "push"


class FeedbackTargetType(str, enum.Enum):
    tutor_message = "tutor_message"
    question = "question"


class FeedbackRating(str, enum.Enum):
    up = "up"
    down = "down"
    report = "report"


class FeedbackStatus(str, enum.Enum):
    open = "open"
    reviewed = "reviewed"
    actioned = "actioned"
    dismissed = "dismissed"


class NotificationStatus(str, enum.Enum):
    queued = "queued"
    sent = "sent"
    read = "read"
    failed = "failed"


class AnalyticsSnapshot(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "analytics_snapshot"
    __table_args__ = (
        UniqueConstraint("student_id", "snapshot_date", name="uq_snapshot_student_date"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    overall_accuracy: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    avg_speed_seconds: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    study_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    questions_attempted: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weak_concepts: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)
    strong_concepts: Mapped[list | None] = mapped_column(PortableJSON, nullable=True)
    mastery_heatmap: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    subject_breakdown: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ScorePrediction(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "score_prediction"
    __table_args__ = (
        CheckConstraint(
            "confidence_low <= predicted_score AND predicted_score <= confidence_high",
            name="prediction_band_order",
        ),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    predicted_score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    confidence_low: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    confidence_high: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    model_version: Mapped[str] = mapped_column(String(30), nullable=False)
    features_used: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Notification(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "notification"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        Enum(NotificationChannel, name="notification_channel"),
        default=NotificationChannel.in_app,
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus, name="notification_status"),
        default=NotificationStatus.sent,
        nullable=False,
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Feedback(UUIDPrimaryKeyMixin, Base):
    """Student feedback on AI output (biology-beta 09.2) — the accuracy loop.

    A 👍/👎 or a report on a tutor message or question. Reports fill the admin
    review queue and feed the eval golden set; the report-rate is a live quality
    metric. This is how beta users become your QA team.
    """

    __tablename__ = "feedback"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_type: Mapped[FeedbackTargetType] = mapped_column(
        Enum(FeedbackTargetType, name="feedback_target_type"), nullable=False
    )
    target_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False, index=True)
    rating: Mapped[FeedbackRating] = mapped_column(
        Enum(FeedbackRating, name="feedback_rating"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(40), nullable=True)  # report category
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # A snapshot of what was rated (question text / answer + prompt version), so the
    # admin can triage and add to the golden set without a fragile join to mutable rows.
    context_snapshot: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    status: Mapped[FeedbackStatus] = mapped_column(
        Enum(FeedbackStatus, name="feedback_status"),
        default=FeedbackStatus.open,
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
