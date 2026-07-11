"""In-app notifications: list + mark read."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import Notification, NotificationStatus
from app.shared.deps import CurrentUser, get_current_user, get_session

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: UUID
    type: str
    title: str
    body: str | None
    status: str
    created_at: datetime


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    unread_only: bool = False,
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[NotificationOut]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == principal.user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    if unread_only:
        stmt = stmt.where(Notification.status != NotificationStatus.read)
    rows = (await session.execute(stmt)).scalars().all()
    return [
        NotificationOut(
            id=n.id, type=n.type, title=n.title, body=n.body,
            status=n.status.value, created_at=n.created_at,
        )
        for n in rows
    ]


@router.post("/{notification_id}/read", status_code=204, response_class=Response)
async def mark_read(
    notification_id: UUID,
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    n = await session.get(Notification, notification_id)
    if n is None or n.user_id != principal.user.id:
        raise NotFoundError("Notification not found", code="notification_not_found")
    n.status = NotificationStatus.read
    n.read_at = datetime.now(timezone.utc)
    await session.flush()
    return Response(status_code=204)
