"""Application services (use-cases) for the content module — the module's public
facade. Orchestrates domain entities via repository ports. Contains no framework
or persistence code; receives repositories through constructor injection.
"""

from __future__ import annotations

from uuid import UUID

from app.core.errors import NotFoundError
from app.modules.content.domain.entities import Chapter, Concept, Subject
from app.modules.content.domain.repositories import (
    ChapterRepository,
    ConceptRepository,
    SubjectRepository,
)


class ContentService:
    """Read/browse use-cases over the syllabus hierarchy.

    Write use-cases (admin curation, ingestion publish) are added in Phase 6;
    kept read-first here to exercise the pattern without pre-empting later phases.
    """

    def __init__(
        self,
        subjects: SubjectRepository,
        chapters: ChapterRepository,
        concepts: ConceptRepository,
    ) -> None:
        self._subjects = subjects
        self._chapters = chapters
        self._concepts = concepts

    async def list_subjects(self) -> list[Subject]:
        return await self._subjects.list()

    async def get_subject(self, subject_id: UUID) -> Subject:
        subject = await self._subjects.get(subject_id)
        if subject is None:
            raise NotFoundError(f"Subject {subject_id} not found", code="subject_not_found")
        return subject

    async def list_chapters(self, subject_id: UUID) -> list[Chapter]:
        # Validates the subject exists first — clearer 404 than an empty list.
        await self.get_subject(subject_id)
        return await self._chapters.list_by_subject(subject_id)

    async def get_chapter(self, chapter_id: UUID) -> Chapter:
        chapter = await self._chapters.get(chapter_id)
        if chapter is None:
            raise NotFoundError(f"Chapter {chapter_id} not found", code="chapter_not_found")
        return chapter

    async def list_concepts(self, chapter_id: UUID) -> list[Concept]:
        await self.get_chapter(chapter_id)
        return await self._concepts.list_by_chapter(chapter_id)

    async def get_concept(self, concept_id: UUID) -> Concept:
        concept = await self._concepts.get(concept_id)
        if concept is None:
            raise NotFoundError(f"Concept {concept_id} not found", code="concept_not_found")
        return concept
