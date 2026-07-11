"""Async SQLAlchemy engine + session management.

Provides an async session factory and a FastAPI-friendly dependency that yields
a session scoped to a single request, committing on success and rolling back on
error. Infrastructure repositories receive this session via DI; domain and
application layers never see it (Clean Architecture — Phase 2 §1.2).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


class Database:
    """Owns the engine and session factory for one application instance."""

    def __init__(self, settings: Settings) -> None:
        url = settings.database_url
        engine_kwargs: dict = {
            "pool_pre_ping": True,       # drop dead connections (resilience)
            "echo": settings.app_debug,
            "future": True,
        }
        # SQLite (dev/demo fallback) uses a file-based single-connection pool;
        # pool sizing only applies to server databases like Postgres.
        if not url.startswith("sqlite"):
            engine_kwargs["pool_size"] = settings.db_pool_size
            engine_kwargs["max_overflow"] = settings.db_max_overflow
        self._engine: AsyncEngine = create_async_engine(url, **engine_kwargs)
        self._session_factory = async_sessionmaker(
            bind=self._engine, expire_on_commit=False, autoflush=False
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Transactional scope: commit on success, rollback on exception."""
        session = self._session_factory()
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

    async def dispose(self) -> None:
        await self._engine.dispose()
