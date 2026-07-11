"""Generic async repository base for SQLAlchemy-backed infrastructure adapters.

This lives in the infrastructure concern: domain layers declare *interfaces*
(ports) with only the methods they need; concrete repositories inherit this base
to avoid re-implementing boilerplate CRUD (DRY). Domain code never imports this.
"""

from __future__ import annotations

from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class SqlAlchemyRepository(Generic[ModelT]):
    """Base CRUD operations against a single ORM model."""

    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, entity_id: UUID) -> ModelT | None:
        return await self._session.get(self.model, entity_id)

    async def add(self, instance: ModelT) -> ModelT:
        self._session.add(instance)
        await self._session.flush()  # populate PK/defaults without committing
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self._session.delete(instance)
        await self._session.flush()

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(self.model))
        return int(result.scalar_one())

    async def list(self, *, offset: int = 0, limit: int = 20) -> list[ModelT]:
        result = await self._session.execute(select(self.model).offset(offset).limit(limit))
        return list(result.scalars().all())
