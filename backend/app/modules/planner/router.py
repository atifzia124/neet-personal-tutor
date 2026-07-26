"""Planner routes: today's adaptive plan, item completion, regeneration."""

from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import PlanItemStatus, StudyPlan, StudyPlanItem
from app.modules.planner.service import PlannerService
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.learning_model import LearningModelService

router = APIRouter(prefix="/planner", tags=["planner"])


class PlanItemOut(BaseModel):
    id: UUID
    item_type: str
    concept_id: UUID | None
    title: str | None
    estimated_minutes: int | None
    status: str


class PlanOut(BaseModel):
    id: UUID
    plan_date: date
    status: str
    rationale: dict | None
    items: list[PlanItemOut]


def _plan_out(plan, items) -> PlanOut:  # type: ignore[no-untyped-def]
    return PlanOut(
        id=plan.id,
        plan_date=plan.plan_date,
        status=plan.status.value,
        rationale=plan.rationale,
        items=[
            PlanItemOut(
                id=i.id,
                item_type=i.item_type.value,
                concept_id=i.concept_id,
                title=i.title,
                estimated_minutes=i.estimated_minutes,
                status=i.status.value,
            )
            for i in items
        ],
    )


@router.get("/today", response_model=PlanOut)
async def today_plan(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> PlanOut:
    assert principal.student_profile is not None
    service = PlannerService(session)
    plan = await service.get_or_generate_today(principal.student_profile)
    return _plan_out(plan, await service.load_items(plan))


class NextActionOut(BaseModel):
    has_action: bool
    headline: str
    detail: str
    item_type: str | None = None
    item_id: str | None = None
    concept_id: str | None = None
    minutes: int
    progress: dict


@router.get("/next-action", response_model=NextActionOut)
async def next_action(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> NextActionOut:
    """The single proactive 'do this now' (panel B6) - the dashboard leads with
    this instead of asking the student to decide what to study."""
    assert principal.student_profile is not None
    service = PlannerService(session)
    action = await service.next_best_action(principal.student_profile)
    return NextActionOut(**action)


@router.post("/today/regenerate", response_model=PlanOut)
async def regenerate(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> PlanOut:
    assert principal.student_profile is not None
    service = PlannerService(session)
    plan = await service.regenerate_today(principal.student_profile)
    return _plan_out(plan, await service.load_items(plan))


@router.post("/items/{item_id}/complete", response_model=PlanItemOut)
async def complete_item(
    item_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> PlanItemOut:
    assert principal.student_profile is not None
    item = await session.get(StudyPlanItem, item_id)
    if item is None:
        raise NotFoundError("Plan item not found", code="plan_item_not_found")
    plan = await session.get(StudyPlan, item.study_plan_id)
    if plan is None or plan.student_id != principal.student_profile.id:
        raise NotFoundError("Plan item not found", code="plan_item_not_found")
    item.status = PlanItemStatus.completed
    item.completed_at = datetime.now(timezone.utc)
    await session.flush()
    await LearningModelService(session).touch_streak(principal.student_profile.id)
    return PlanItemOut(
        id=item.id,
        item_type=item.item_type.value,
        concept_id=item.concept_id,
        title=item.title,
        estimated_minutes=item.estimated_minutes,
        status=item.status.value,
    )
