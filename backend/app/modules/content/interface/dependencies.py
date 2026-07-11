"""FastAPI dependency wiring for the content module.

Assembles a per-request `ContentService` from a request-scoped DB session and
the SQLAlchemy repositories. Tests override `get_content_service` to inject fakes
(demonstrated in tests/integration) — the whole point of the ports/adapters split.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import Container
from app.modules.content.application.services import ContentService
from app.modules.content.infrastructure.repositories import (
    SqlChapterRepository,
    SqlConceptRepository,
    SqlSubjectRepository,
)


def get_container(request: Request) -> Container:
    return request.app.state.container


async def get_session(
    container: Container = Depends(get_container),
) -> AsyncIterator[AsyncSession]:
    async with container.database.session() as session:
        yield session


async def get_content_service(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ContentService:
    enabled = set(request.app.state.settings.enabled_subjects_list)
    return ContentService(
        subjects=SqlSubjectRepository(session, enabled_subjects=enabled),
        chapters=SqlChapterRepository(session),
        concepts=SqlConceptRepository(session),
    )
