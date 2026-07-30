"""Identity cluster ORM models (Phase 3 §3): users, profiles, parent links,
auth sessions, and the subscription tier that drives the freemium gates.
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
from app.db.types import GUID, EmailType, PortableJSON


class UserRole(str, enum.Enum):
    student = "student"
    parent = "parent"
    admin = "admin"
    # An institute's teacher or owner. Scoped to one organisation and able to
    # see students only through batches in it — see `app/shared/tenancy.py`.
    teacher = "teacher"


class AccountStatus(str, enum.Enum):
    pending_verification = "pending_verification"
    active = "active"
    suspended = "suspended"
    deleted = "deleted"


class PlanTier(str, enum.Enum):
    free = "free"
    plus = "plus"
    pro = "pro"


class AppUser(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "app_user"

    email: Mapped[str] = mapped_column(EmailType, unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role"), nullable=False)
    status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, name="account_status"),
        default=AccountStatus.pending_verification,
        nullable=False,
    )
    tier: Mapped[PlanTier] = mapped_column(
        Enum(PlanTier, name="plan_tier"), default=PlanTier.free, nullable=False
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    student_profile: Mapped[StudentProfile | None] = relationship(
        back_populates="user", uselist=False
    )
    parent_profile: Mapped[ParentProfile | None] = relationship(
        back_populates="user", uselist=False
    )


class StudentProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "student_profile"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("app_user.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    grade: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_dropper: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    target_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    daily_hours_target: Mapped[float | None] = mapped_column(Numeric(4, 2), nullable=True)
    preferred_study_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Kolkata", nullable=False)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    current_streak_days: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    longest_streak_days: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    last_active_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    user: Mapped[AppUser] = relationship(back_populates="student_profile")


class ParentProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "parent_profile"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("app_user.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)

    user: Mapped[AppUser] = relationship(back_populates="parent_profile")


class ParentStudentLink(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "parent_student_link"
    __table_args__ = (
        UniqueConstraint("parent_id", "student_id", name="uq_parent_student_link"),
    )

    parent_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("parent_profile.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False
    )
    relationship_label: Mapped[str | None] = mapped_column(
        "relationship", String(30), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "auth_session"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "audit_log"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource: Mapped[str | None] = mapped_column(String(80), nullable=True)
    meta: Mapped[dict | None] = mapped_column("metadata", PortableJSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
