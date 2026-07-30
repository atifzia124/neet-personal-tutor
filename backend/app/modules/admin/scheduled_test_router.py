"""Admin routes for the scheduled test series.

The authoring flow is deliberately two steps — create a draft, then publish —
because building a paper and committing to a date are different decisions.
Publishing is the moment the paper is drawn from the bank and frozen; until
then a blueprint can be edited without anyone seeing a half-built exam.

  GET   /admin/scheduled-tests            everything, any status
  POST  /admin/scheduled-tests            create a draft from a blueprint
  POST  /admin/scheduled-tests/{id}/publish   draw the paper, open it to students
  POST  /admin/scheduled-tests/{id}/cancel    withdraw it, keeping past results
  GET   /admin/scheduled-tests/chapters   what can be drawn from, with counts
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chapter,
    Concept,
    MockTest,
    MockTestAttempt,
    Question,
    QuestionStatus,
    ScheduledTest,
    Subject,
    UserRole,
)
from app.shared.deps import CurrentUser, get_session, require_role
from app.shared.scheduled_tests import ScheduledTestService, window_for

router = APIRouter(prefix="/admin/scheduled-tests", tags=["admin"])


class BlueprintChapterIn(BaseModel):
    chapter_id: UUID
    count: int = Field(ge=1, le=200)


class CreateScheduledTestIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = None
    opens_at: datetime
    closes_at: datetime
    duration_minutes: int = Field(ge=5, le=360)
    chapters: list[BlueprintChapterIn] = Field(min_length=1)
    marks_correct: int = Field(default=4, ge=1, le=10)
    marks_incorrect: int = Field(default=-1, le=0, ge=-10)


class ScheduledTestAdminOut(BaseModel):
    id: UUID
    title: str
    description: str | None
    status: str
    state: str
    opens_at: datetime
    closes_at: datetime
    duration_minutes: int
    total_questions: int | None
    sat_count: int
    published_at: datetime | None


class DrawableChapterOut(BaseModel):
    id: UUID
    title: str
    branch: str
    ncert_class: str
    chapter_number: int | None
    available: int


async def _out(session: AsyncSession, test: ScheduledTest) -> ScheduledTestAdminOut:
    total = None
    if test.mock_test_id is not None:
        total = await session.scalar(
            select(MockTest.total_questions).where(MockTest.id == test.mock_test_id)
        )
    if total is None:
        total = sum(int(c.get("count") or 0) for c in (test.blueprint or {}).get("chapters", []))
    sat = await session.scalar(
        select(func.count())
        .select_from(MockTestAttempt)
        .where(MockTestAttempt.scheduled_test_id == test.id)
    )
    return ScheduledTestAdminOut(
        id=test.id,
        title=test.title,
        description=test.description,
        status=test.status.value,
        state=window_for(test).state,
        opens_at=window_for(test).opens_at,
        closes_at=window_for(test).closes_at,
        duration_minutes=test.duration_minutes,
        total_questions=total,
        sat_count=int(sat or 0),
        published_at=test.published_at,
    )


@router.get("/chapters", response_model=list[DrawableChapterOut])
async def drawable_chapters(
    _: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> list[DrawableChapterOut]:
    """What a blueprint can draw from, and how deep each chapter is.

    Shown before the blueprint is written rather than as an error after it, so
    an admin doesn't discover at publish time that they asked for 40 questions
    from a chapter holding 31.
    """
    counts = dict(
        (
            await session.execute(
                select(Concept.chapter_id, func.count(Question.id))
                .join(Question, Question.concept_id == Concept.id)
                .where(
                    Concept.deleted_at.is_(None),
                    Question.status == QuestionStatus.approved,
                    Question.deleted_at.is_(None),
                )
                .group_by(Concept.chapter_id)
            )
        ).all()
    )
    rows = (
        await session.execute(
            select(Chapter, Subject)
            .join(Subject, Subject.id == Chapter.subject_id)
            .where(Chapter.deleted_at.is_(None))
            .order_by(Subject.display_order, Chapter.ncert_class, Chapter.chapter_number)
        )
    ).all()
    return [
        DrawableChapterOut(
            id=chapter.id,
            title=chapter.title,
            branch=subject.branch.value,
            ncert_class=chapter.ncert_class.value,
            chapter_number=chapter.chapter_number,
            available=int(counts.get(chapter.id, 0)),
        )
        for chapter, subject in rows
    ]


@router.get("", response_model=list[ScheduledTestAdminOut])
async def list_scheduled_tests(
    _: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> list[ScheduledTestAdminOut]:
    tests = await ScheduledTestService(session).list_for_admin()
    return [await _out(session, t) for t in tests]


@router.post("", response_model=ScheduledTestAdminOut, status_code=201)
async def create_scheduled_test(
    body: CreateScheduledTestIn,
    principal: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> ScheduledTestAdminOut:
    blueprint = {
        "chapters": [{"chapter_id": str(c.chapter_id), "count": c.count} for c in body.chapters],
        "total_questions": sum(c.count for c in body.chapters),
        "marks_correct": body.marks_correct,
        "marks_incorrect": body.marks_incorrect,
    }
    test = await ScheduledTestService(session).create(
        title=body.title,
        description=body.description,
        opens_at=body.opens_at,
        closes_at=body.closes_at,
        duration_minutes=body.duration_minutes,
        blueprint=blueprint,
        created_by_id=principal.user.id,
    )
    await session.commit()
    return await _out(session, test)


@router.post("/{test_id}/publish", response_model=ScheduledTestAdminOut)
async def publish_scheduled_test(
    test_id: UUID,
    _: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> ScheduledTestAdminOut:
    """Draw the paper and open the test to students.

    Idempotent: publishing an already-published test returns it unchanged rather
    than drawing a second paper, so a double-click cannot swap the exam out from
    under students who have already started.
    """
    test = await ScheduledTestService(session).publish(test_id)
    await session.commit()
    return await _out(session, test)


@router.post("/{test_id}/cancel", response_model=ScheduledTestAdminOut)
async def cancel_scheduled_test(
    test_id: UUID,
    _: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> ScheduledTestAdminOut:
    test = await ScheduledTestService(session).cancel(test_id)
    await session.commit()
    return await _out(session, test)
