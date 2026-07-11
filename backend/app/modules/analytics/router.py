"""Analytics routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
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
