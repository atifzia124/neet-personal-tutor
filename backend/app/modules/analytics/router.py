"""Analytics routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.analytics.readiness import ReadinessService, sure_but_wrong_concepts
from app.modules.analytics.service import AnalyticsService
from app.shared.deps import CurrentUser, get_current_student, get_session, get_settings_dep

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard")
async def dashboard(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    assert principal.student_profile is not None
    service = AnalyticsService(session, enabled_subjects=settings.enabled_subjects_list)
    return await service.dashboard(principal.student_profile)


@router.get("/weekly")
async def weekly(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    assert principal.student_profile is not None
    service = AnalyticsService(session, enabled_subjects=settings.enabled_subjects_list)
    return await service.weekly(principal.student_profile)


@router.get("/readiness")
async def readiness(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """The two numbers a serious aspirant actually acts on.

    `quadrant` answers "what do I believe that is wrong?" — sure-and-wrong is
    the expensive quadrant, because a student never revises what they think they
    already know. `marks_at_risk` answers "where does my next hour go?" by
    ranking chapters on marks lost rather than on mastery percentage.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    service = ReadinessService(session)
    data = await service.readiness(student_id)
    # A count of dangerous misconceptions with no list of what they are is just
    # anxiety, so the worklist ships alongside the number.
    data["confident_errors_by_concept"] = await sure_but_wrong_concepts(session, student_id)
    return data
