"""Revision routes: what's due, quick recall review, schedule state.

The SM-2 style math lives in shared.learning_model (deterministic core, ADR-7).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import Chapter, Concept, RevisionSchedule, Subject
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.learning_model import LearningModelService

router = APIRouter(prefix="/revision", tags=["revision"])


class RevisionItemOut(BaseModel):
    schedule_id: UUID
    concept_id: UUID
    concept_title: str
    concept_summary: str | None
    chapter_title: str
    subject: str
    mastery_score: float
    retention_score: float
    interval_days: int
    review_count: int
    next_revision_at: date
    overdue_days: int


class ReviewIn(BaseModel):
    quality: int = Field(ge=0, le=5, description="0=blackout .. 5=perfect recall")


class ReviewOut(BaseModel):
    schedule_id: UUID
    next_revision_at: date
    interval_days: int
    ease_factor: float
    retention_score: float
    mastery_score: float


@router.get("/due", response_model=list[RevisionItemOut])
async def due_revisions(
    include_upcoming: bool = False,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[RevisionItemOut]:
    assert principal.student_profile is not None
    stmt = (
        select(RevisionSchedule, Concept, Chapter, Subject)
        .join(Concept, Concept.id == RevisionSchedule.concept_id)
        .join(Chapter, Chapter.id == Concept.chapter_id)
        .join(Subject, Subject.id == Chapter.subject_id)
        .where(RevisionSchedule.student_id == principal.student_profile.id)
        .order_by(RevisionSchedule.next_revision_at)
    )
    if not include_upcoming:
        stmt = stmt.where(RevisionSchedule.next_revision_at <= date.today())
    rows = (await session.execute(stmt)).all()
    today = date.today()
    return [
        RevisionItemOut(
            schedule_id=s.id,
            concept_id=c.id,
            concept_title=c.title,
            concept_summary=c.summary,
            chapter_title=ch.title,
            subject=sub.name.value,
            mastery_score=float(s.mastery_score),
            retention_score=float(s.retention_score),
            interval_days=s.interval_days,
            review_count=s.review_count,
            next_revision_at=s.next_revision_at,
            overdue_days=max(0, (today - s.next_revision_at).days),
        )
        for s, c, ch, sub in rows
    ]


@router.post("/{schedule_id}/review", response_model=ReviewOut)
async def review(
    schedule_id: UUID,
    body: ReviewIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ReviewOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    schedule = await session.get(RevisionSchedule, schedule_id)
    if schedule is None or schedule.student_id != student_id:
        raise NotFoundError("Revision schedule not found", code="schedule_not_found")
    model = LearningModelService(session)
    updated = await model.review_concept(
        student_id=student_id, concept_id=schedule.concept_id, quality=body.quality
    )
    await model.touch_streak(student_id)
    return ReviewOut(
        schedule_id=updated.id,
        next_revision_at=updated.next_revision_at,
        interval_days=updated.interval_days,
        ease_factor=float(updated.ease_factor),
        retention_score=float(updated.retention_score),
        mastery_score=float(updated.mastery_score),
    )
