"""Parent routes: weekly-oriented, non-technical oversight of linked students.

Privacy: parents see aggregates and trends only — never raw tutor conversations
(PRD §7.12). Resource-level authorization: a parent can read only linked students.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthorizationError
from app.db.models import (
    ParentStudentLink,
    StudentProfile,
    UserRole,
)
from app.modules.parent.insights import child_report
from app.shared.deps import CurrentUser, get_session, require_role

router = APIRouter(prefix="/parent", tags=["parent"])


class ChildOut(BaseModel):
    student_id: UUID
    full_name: str
    grade: int | None
    is_dropper: bool
    exam_date: date | None
    current_streak_days: int


class ChildSummaryOut(BaseModel):
    """The parent view.

    `predicted_score` is gone on purpose. It was a single number derived from
    practice, and it is the number a parent repeats to their child — but NEET
    2027 normalises across ~20 shifts, so it was never knowable. The band
    replaces it, and it is the *same* band the student sees: a parent and a
    child working from different numbers is worse than either number alone.
    """

    student_id: UUID
    full_name: str
    this_week: dict
    last_week: dict
    trend: str | None
    current_streak_days: int
    days_to_exam: int | None
    readiness_band: dict | None
    topics_to_ask_about: list[dict]
    upcoming_tests: list[dict]
    missed_tests: list[dict]
    results: list[dict]
    summary: list[str]


async def _linked_students(
    principal: CurrentUser, session: AsyncSession
) -> list[StudentProfile]:
    assert principal.parent_profile is not None
    rows = (
        await session.execute(
            select(StudentProfile)
            .join(ParentStudentLink, ParentStudentLink.student_id == StudentProfile.id)
            .where(
                ParentStudentLink.parent_id == principal.parent_profile.id,
                ParentStudentLink.status == "active",
            )
        )
    ).scalars().all()
    return list(rows)


@router.get("/children", response_model=list[ChildOut])
async def children(
    principal: CurrentUser = Depends(require_role(UserRole.parent)),
    session: AsyncSession = Depends(get_session),
) -> list[ChildOut]:
    return [
        ChildOut(
            student_id=s.id,
            full_name=s.full_name,
            grade=s.grade,
            is_dropper=s.is_dropper,
            exam_date=s.exam_date,
            current_streak_days=s.current_streak_days,
        )
        for s in await _linked_students(principal, session)
    ]


@router.get("/children/{student_id}/summary", response_model=ChildSummaryOut)
async def child_summary(
    student_id: UUID,
    principal: CurrentUser = Depends(require_role(UserRole.parent)),
    session: AsyncSession = Depends(get_session),
) -> ChildSummaryOut:
    """A week in the life, in language a parent can act on.

    Aggregates and trends only — never tutor conversations, never individual
    questions. A parent given a surveillance feed turns the product into
    something a student learns to route around, and a deleted app measures
    nothing at all.
    """
    student = await _linked_child(principal, session, student_id)
    return ChildSummaryOut(**await child_report(session, student))


async def _linked_child(
    principal: CurrentUser, session: AsyncSession, student_id: UUID
) -> StudentProfile:
    students = await _linked_students(principal, session)
    student = next((s for s in students if s.id == student_id), None)
    if student is None:
        raise AuthorizationError("You are not linked to this student", code="not_linked")
    return student
