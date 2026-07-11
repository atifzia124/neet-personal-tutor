"""Parent routes: weekly-oriented, non-technical oversight of linked students.

Privacy: parents see aggregates and trends only — never raw tutor conversations
(PRD §7.12). Resource-level authorization: a parent can read only linked students.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthorizationError
from app.db.models import (
    Attempt,
    ParentStudentLink,
    ScorePrediction,
    StudentProfile,
    UserRole,
)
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
    student_id: UUID
    full_name: str
    week_questions_attempted: int
    week_accuracy: float | None
    week_active_days: int
    week_study_minutes: int
    current_streak_days: int
    predicted_score: int | None
    predicted_band: list[int] | None
    prediction_direction: str | None
    on_track: bool
    target_score: int | None
    days_to_exam: int | None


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
    students = await _linked_students(principal, session)
    student = next((s for s in students if s.id == student_id), None)
    if student is None:
        raise AuthorizationError(
            "You are not linked to this student", code="not_linked"
        )

    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    total, correct, time_sum, active_days = (
        await session.execute(
            select(
                func.count(Attempt.id),
                func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                func.coalesce(func.sum(Attempt.time_taken_seconds), 0),
                func.count(func.distinct(func.date(Attempt.created_at))),
            ).where(Attempt.student_id == student.id, Attempt.created_at >= week_ago)
        )
    ).one()

    predictions = (
        await session.execute(
            select(ScorePrediction)
            .where(ScorePrediction.student_id == student.id)
            .order_by(ScorePrediction.created_at.desc())
            .limit(2)
        )
    ).scalars().all()
    latest = predictions[0] if predictions else None
    previous = predictions[1] if len(predictions) > 1 else None
    direction = None
    if latest and previous:
        if latest.predicted_score > previous.predicted_score:
            direction = "improving"
        elif latest.predicted_score < previous.predicted_score:
            direction = "declining"
        else:
            direction = "steady"

    on_track = bool(
        active_days >= 4
        and (
            latest is None
            or student.target_score is None
            or latest.predicted_score >= student.target_score * 0.6
            or direction == "improving"
        )
    )

    return ChildSummaryOut(
        student_id=student.id,
        full_name=student.full_name,
        week_questions_attempted=int(total),
        week_accuracy=round(correct / total, 4) if total else None,
        week_active_days=int(active_days),
        week_study_minutes=int(time_sum or 0) // 60,
        current_streak_days=student.current_streak_days,
        predicted_score=latest.predicted_score if latest else None,
        predicted_band=[latest.confidence_low, latest.confidence_high] if latest else None,
        prediction_direction=direction,
        on_track=on_track,
        target_score=student.target_score,
        days_to_exam=(student.exam_date - date.today()).days if student.exam_date else None,
    )
