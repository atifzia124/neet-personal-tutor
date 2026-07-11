"""Student module: learning profile, onboarding, mastery read model.

The write path for mastery lives in shared.learning_model; this module owns the
profile and exposes the read model every surface depends on (PRD §7.2).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chapter, Concept, ConceptMastery, Subject
from app.shared.deps import CurrentUser, get_current_student, get_session

router = APIRouter(prefix="/students", tags=["student"])


class ProfileOut(BaseModel):
    id: UUID
    full_name: str
    grade: int | None
    is_dropper: bool
    target_score: int | None
    exam_date: date | None
    daily_hours_target: float | None
    preferred_study_time: str | None
    onboarding_completed: bool
    current_streak_days: int
    longest_streak_days: int
    last_active_date: date | None
    days_to_exam: int | None = None


class OnboardingIn(BaseModel):
    target_score: int = Field(ge=0, le=720)
    exam_date: date
    daily_hours_target: float = Field(gt=0, le=16)
    grade: int | None = Field(default=None, ge=11, le=12)
    is_dropper: bool = False
    preferred_study_time: str | None = Field(default=None, max_length=20)


class MasteryOut(BaseModel):
    concept_id: UUID
    concept_title: str
    chapter_title: str
    subject: str
    mastery_score: float
    retention_score: float
    accuracy: float | None
    avg_time_seconds: float | None
    total_attempts: int
    is_weak: bool


def _profile_out(profile) -> ProfileOut:  # type: ignore[no-untyped-def]
    days = (profile.exam_date - date.today()).days if profile.exam_date else None
    return ProfileOut(
        id=profile.id,
        full_name=profile.full_name,
        grade=profile.grade,
        is_dropper=profile.is_dropper,
        target_score=profile.target_score,
        exam_date=profile.exam_date,
        daily_hours_target=float(profile.daily_hours_target)
        if profile.daily_hours_target is not None
        else None,
        preferred_study_time=profile.preferred_study_time,
        onboarding_completed=profile.onboarding_completed,
        current_streak_days=profile.current_streak_days,
        longest_streak_days=profile.longest_streak_days,
        last_active_date=profile.last_active_date,
        days_to_exam=days,
    )


@router.get("/me/profile", response_model=ProfileOut)
async def get_profile(principal: CurrentUser = Depends(get_current_student)) -> ProfileOut:
    return _profile_out(principal.student_profile)


@router.put("/me/onboarding", response_model=ProfileOut)
async def complete_onboarding(
    body: OnboardingIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ProfileOut:
    profile = principal.student_profile
    assert profile is not None
    profile.target_score = body.target_score
    profile.exam_date = body.exam_date
    profile.daily_hours_target = body.daily_hours_target
    if body.grade is not None:
        profile.grade = body.grade
    profile.is_dropper = body.is_dropper
    profile.preferred_study_time = body.preferred_study_time
    profile.onboarding_completed = True
    await session.flush()
    return _profile_out(profile)


@router.get("/me/mastery", response_model=list[MasteryOut])
async def list_mastery(
    weak_only: bool = False,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[MasteryOut]:
    assert principal.student_profile is not None
    stmt = (
        select(ConceptMastery, Concept, Chapter, Subject)
        .join(Concept, Concept.id == ConceptMastery.concept_id)
        .join(Chapter, Chapter.id == Concept.chapter_id)
        .join(Subject, Subject.id == Chapter.subject_id)
        .where(ConceptMastery.student_id == principal.student_profile.id)
        .order_by(ConceptMastery.mastery_score)
    )
    if weak_only:
        stmt = stmt.where(ConceptMastery.is_weak.is_(True))
    rows = (await session.execute(stmt)).all()
    return [
        MasteryOut(
            concept_id=m.concept_id,
            concept_title=c.title,
            chapter_title=ch.title,
            subject=s.name.value,
            mastery_score=float(m.mastery_score),
            retention_score=float(m.retention_score),
            accuracy=float(m.accuracy) if m.accuracy is not None else None,
            avg_time_seconds=float(m.avg_time_seconds) if m.avg_time_seconds is not None else None,
            total_attempts=m.total_attempts,
            is_weak=m.is_weak,
        )
        for m, c, ch, s in rows
    ]
