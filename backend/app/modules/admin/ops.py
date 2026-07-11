"""Admin observability endpoints (biology-beta 08).

Aggregates the AI-call telemetry persisted on every tutor message (cost, tokens,
latency, grounding, prompt version) plus feedback quality signals into the two
numbers a bootstrapper checks daily: is cost under control, and is quality high?
At beta scale this reads from Postgres/SQLite directly — no Prometheus needed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Feedback,
    FeedbackRating,
    MessageRole,
    TutorMessage,
    UserRole,
)
from app.shared.deps import CurrentUser, get_session, require_role

router = APIRouter(prefix="/admin/ops", tags=["admin"])


class AIOpsOut(BaseModel):
    window_days: int
    tutor_messages: int
    grounded_rate: float
    total_tokens: int
    total_cost_usd: float
    cost_per_message_usd: float
    avg_latency_ms: float
    by_prompt_version: dict[str, int]
    by_model: dict[str, int]
    thumbs_up: int
    thumbs_down: int
    reports: int
    helpful_rate: float | None
    report_rate: float | None


@router.get("/ai", response_model=AIOpsOut)
async def ai_ops(
    window_days: int = 30,
    principal: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> AIOpsOut:
    since = datetime.now(timezone.utc) - timedelta(days=window_days)

    rows = (
        await session.execute(
            select(TutorMessage.token_usage).where(
                TutorMessage.role == MessageRole.tutor,
                TutorMessage.created_at >= since,
            )
        )
    ).scalars().all()

    n = 0
    grounded = 0
    total_tokens = 0
    total_cost = 0.0
    total_latency = 0
    by_prompt: dict[str, int] = {}
    by_model: dict[str, int] = {}
    for tel in rows:
        if not tel:
            continue
        n += 1
        if tel.get("grounding", tel.get("grounded")) not in (None, "none", False):
            grounded += 1
        total_tokens += int(tel.get("total_tokens", 0) or 0)
        total_cost += float(tel.get("estimated_cost_usd", 0.0) or 0.0)
        total_latency += int(tel.get("latency_ms", 0) or 0)
        pv = tel.get("prompt_ref", "unknown")
        by_prompt[pv] = by_prompt.get(pv, 0) + 1
        model = tel.get("model", "unknown")
        by_model[model] = by_model.get(model, 0) + 1

    async def fb_count(rating: FeedbackRating) -> int:
        return int(
            (
                await session.execute(
                    select(func.count(Feedback.id)).where(
                        Feedback.rating == rating, Feedback.created_at >= since
                    )
                )
            ).scalar_one()
        )

    up = await fb_count(FeedbackRating.up)
    down = await fb_count(FeedbackRating.down)
    reports = await fb_count(FeedbackRating.report)
    thumbs_total = up + down

    return AIOpsOut(
        window_days=window_days,
        tutor_messages=n,
        grounded_rate=round(grounded / n, 3) if n else 0.0,
        total_tokens=total_tokens,
        total_cost_usd=round(total_cost, 4),
        cost_per_message_usd=round(total_cost / n, 6) if n else 0.0,
        avg_latency_ms=round(total_latency / n, 1) if n else 0.0,
        by_prompt_version=by_prompt,
        by_model=by_model,
        thumbs_up=up,
        thumbs_down=down,
        reports=reports,
        helpful_rate=round(up / thumbs_total, 3) if thumbs_total else None,
        report_rate=round(reports / n, 3) if n else None,
    )
