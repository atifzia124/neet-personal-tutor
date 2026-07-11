"""Feedback routes: students rate/report AI output; admins triage the queue."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import (
    Feedback,
    FeedbackRating,
    FeedbackStatus,
    FeedbackTargetType,
    TutorConversation,
    TutorMessage,
    UserRole,
)
from app.shared.deps import CurrentUser, get_current_user, get_session, require_role

router = APIRouter(prefix="/feedback", tags=["feedback"])
_log = get_logger(__name__)


class FeedbackIn(BaseModel):
    target_type: str = Field(pattern="^(tutor_message|question)$")
    target_id: UUID
    rating: str = Field(pattern="^(up|down|report)$")
    reason: str | None = Field(default=None, max_length=40)
    comment: str | None = Field(default=None, max_length=2000)


class FeedbackOut(BaseModel):
    id: UUID
    target_type: str
    target_id: UUID
    rating: str
    reason: str | None
    comment: str | None
    status: str
    created_at: datetime
    context_snapshot: dict | None = None


@router.post("", response_model=FeedbackOut, status_code=201)
async def submit_feedback(
    body: FeedbackIn,
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> FeedbackOut:
    # Snapshot the target so triage doesn't depend on mutable rows, and validate
    # ownership for tutor messages (a student can only rate their own thread).
    snapshot: dict | None = None
    if body.target_type == "tutor_message":
        msg = await session.get(TutorMessage, body.target_id)
        if msg is None:
            raise NotFoundError("Message not found", code="message_not_found")
        convo = await session.get(TutorConversation, msg.conversation_id)
        if convo is None or (
            principal.student_profile is not None
            and convo.student_id != principal.student_profile.id
        ):
            raise NotFoundError("Message not found", code="message_not_found")
        snapshot = {
            "content": msg.content[:1000],
            "citations": msg.citations,
            "prompt_ref": (msg.token_usage or {}).get("prompt_ref"),
            "grounding": (msg.token_usage or {}).get("grounding"),
        }

    fb = Feedback(
        user_id=principal.user.id,
        target_type=FeedbackTargetType(body.target_type),
        target_id=body.target_id,
        rating=FeedbackRating(body.rating),
        reason=body.reason,
        comment=body.comment,
        context_snapshot=snapshot,
    )
    session.add(fb)
    await session.flush()

    _log.info(
        "feedback_submitted",
        rating=body.rating,
        target_type=body.target_type,
        reason=body.reason,
        prompt_ref=(snapshot or {}).get("prompt_ref"),
    )
    return _out(fb)


# ------------------------------------------------------------------- admin
admin_router = APIRouter(prefix="/admin/feedback", tags=["admin"])


class FeedbackStatsOut(BaseModel):
    total: int
    open: int
    reports: int
    thumbs_up: int
    thumbs_down: int


@admin_router.get("/stats", response_model=FeedbackStatsOut)
async def feedback_stats(
    principal: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> FeedbackStatsOut:
    async def count(*conds) -> int:  # type: ignore[no-untyped-def]
        stmt = select(func.count(Feedback.id))
        for c in conds:
            stmt = stmt.where(c)
        return int((await session.execute(stmt)).scalar_one())

    return FeedbackStatsOut(
        total=await count(),
        open=await count(Feedback.status == FeedbackStatus.open),
        reports=await count(Feedback.rating == FeedbackRating.report),
        thumbs_up=await count(Feedback.rating == FeedbackRating.up),
        thumbs_down=await count(Feedback.rating == FeedbackRating.down),
    )


@admin_router.get("", response_model=list[FeedbackOut])
async def list_feedback(
    status: str = "open",
    rating: str | None = None,
    principal: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> list[FeedbackOut]:
    stmt = select(Feedback).where(Feedback.status == FeedbackStatus(status))
    if rating:
        stmt = stmt.where(Feedback.rating == FeedbackRating(rating))
    stmt = stmt.order_by(Feedback.created_at.desc()).limit(200)
    rows = (await session.execute(stmt)).scalars().all()
    return [_out(f) for f in rows]


@admin_router.post("/{feedback_id}/resolve", response_model=FeedbackOut)
async def resolve_feedback(
    feedback_id: UUID,
    status: str = "reviewed",
    principal: CurrentUser = Depends(require_role(UserRole.admin)),
    session: AsyncSession = Depends(get_session),
) -> FeedbackOut:
    fb = await session.get(Feedback, feedback_id)
    if fb is None:
        raise NotFoundError("Feedback not found", code="feedback_not_found")
    fb.status = FeedbackStatus(status)
    fb.reviewed_at = datetime.now(timezone.utc)
    await session.flush()
    return _out(fb)


def _out(f: Feedback) -> FeedbackOut:
    return FeedbackOut(
        id=f.id,
        target_type=f.target_type.value,
        target_id=f.target_id,
        rating=f.rating.value,
        reason=f.reason,
        comment=f.comment,
        status=f.status.value,
        created_at=f.created_at,
        context_snapshot=f.context_snapshot,
    )
