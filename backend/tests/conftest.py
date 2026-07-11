"""Shared test fixtures.

The integration tests deliberately avoid a real Postgres: they inject in-memory
fake repositories through FastAPI's dependency-override system. This proves the
ports/adapters seam works and keeps unit+integration tests fast and hermetic.
A separate DB-backed test suite (real Postgres via testcontainers) is added in
Phase 15.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest

# Ensure deterministic settings before any app import reads the environment.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-32-bytes-xxxxxxxxxxxx")
# Boot the app on SQLite so integration tests need no Postgres/asyncpg. The
# content integration tests still inject fake repos, so no real DB I/O runs;
# this only lets the DI container build an engine without asyncpg installed.
os.environ.setdefault("DATABASE_URL_OVERRIDE", "sqlite+aiosqlite:///./test_app.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.content.application.services import ContentService  # noqa: E402
from app.modules.content.domain.entities import (  # noqa: E402
    BioBranch,
    Chapter,
    Concept,
    NcertClass,
    NeetSubject,
    Subject,
)
from app.modules.content.interface.dependencies import get_content_service  # noqa: E402


class FakeSubjectRepository:
    def __init__(self, subjects: list[Subject]) -> None:
        self._items = {s.id: s for s in subjects}

    async def get(self, subject_id):  # type: ignore[no-untyped-def]
        return self._items.get(subject_id)

    async def list(self):  # type: ignore[no-untyped-def]
        return list(self._items.values())

    async def add(self, subject):  # type: ignore[no-untyped-def]
        self._items[subject.id] = subject
        return subject


class FakeChapterRepository:
    def __init__(self, chapters: list[Chapter]) -> None:
        self._items = {c.id: c for c in chapters}

    async def get(self, chapter_id):  # type: ignore[no-untyped-def]
        return self._items.get(chapter_id)

    async def list_by_subject(self, subject_id):  # type: ignore[no-untyped-def]
        return [c for c in self._items.values() if c.subject_id == subject_id]

    async def add(self, chapter):  # type: ignore[no-untyped-def]
        self._items[chapter.id] = chapter
        return chapter


class FakeConceptRepository:
    def __init__(self, concepts: list[Concept]) -> None:
        self._items = {c.id: c for c in concepts}

    async def get(self, concept_id):  # type: ignore[no-untyped-def]
        return self._items.get(concept_id)

    async def list_by_chapter(self, chapter_id):  # type: ignore[no-untyped-def]
        return [c for c in self._items.values() if c.chapter_id == chapter_id]

    async def add(self, concept):  # type: ignore[no-untyped-def]
        self._items[concept.id] = concept
        return concept


@pytest.fixture
def seed_data() -> dict:
    biology = Subject(
        id=uuid.uuid4(), name=NeetSubject.biology, branch=BioBranch.botany,
        neet_weightage_marks=360, display_order=1,
    )
    chapter = Chapter(
        id=uuid.uuid4(), subject_id=biology.id, ncert_class=NcertClass.class_11,
        title="The Living World", slug="the-living-world", chapter_number=1,
    )
    concept = Concept(
        id=uuid.uuid4(), chapter_id=chapter.id, title="Taxonomy",
        slug="taxonomy", difficulty_baseline=2,
    )
    return {"subject": biology, "chapter": chapter, "concept": concept}


@pytest.fixture
def content_service(seed_data: dict) -> ContentService:
    return ContentService(
        subjects=FakeSubjectRepository([seed_data["subject"]]),
        chapters=FakeChapterRepository([seed_data["chapter"]]),
        concepts=FakeConceptRepository([seed_data["concept"]]),
    )


@pytest.fixture
def client(content_service: ContentService) -> Iterator[TestClient]:
    app = create_app(Settings())
    app.dependency_overrides[get_content_service] = lambda: content_service
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
