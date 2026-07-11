"""Repository ports (interfaces) for the content module.

The domain declares WHAT persistence it needs; infrastructure provides HOW
(SOLID Dependency Inversion). Services depend on these Protocols, so they can be
tested with in-memory fakes and the storage engine can change without touching
business logic.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.modules.content.domain.entities import Chapter, Concept, Subject


class SubjectRepository(Protocol):
    async def get(self, subject_id: UUID) -> Subject | None: ...
    async def list(self) -> list[Subject]: ...
    async def add(self, subject: Subject) -> Subject: ...


class ChapterRepository(Protocol):
    async def get(self, chapter_id: UUID) -> Chapter | None: ...
    async def list_by_subject(self, subject_id: UUID) -> list[Chapter]: ...
    async def add(self, chapter: Chapter) -> Chapter: ...


class ConceptRepository(Protocol):
    async def get(self, concept_id: UUID) -> Concept | None: ...
    async def list_by_chapter(self, chapter_id: UUID) -> list[Concept]: ...
    async def add(self, concept: Concept) -> Concept: ...
