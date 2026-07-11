"""SQLAlchemy implementations of the content repository ports.

This is the ONLY layer that knows about both the domain entities and the ORM
models, mapping between them. If we swapped Postgres for another store, only
this file changes.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import content as orm
from app.modules.content.domain import entities as domain


def _to_subject(row: orm.Subject) -> domain.Subject:
    return domain.Subject(
        id=row.id,
        name=domain.NeetSubject(row.name.value),
        branch=domain.BioBranch(row.branch.value),
        neet_weightage_marks=row.neet_weightage_marks,
        display_order=row.display_order,
    )


def _to_chapter(row: orm.Chapter) -> domain.Chapter:
    return domain.Chapter(
        id=row.id,
        subject_id=row.subject_id,
        ncert_class=domain.NcertClass(row.ncert_class.value),
        title=row.title,
        slug=row.slug,
        chapter_number=row.chapter_number,
        description=row.description,
        display_order=row.display_order,
    )


def _to_concept(row: orm.Concept) -> domain.Concept:
    return domain.Concept(
        id=row.id,
        chapter_id=row.chapter_id,
        title=row.title,
        slug=row.slug,
        summary=row.summary,
        difficulty_baseline=row.difficulty_baseline,
        estimated_learn_minutes=row.estimated_learn_minutes,
        display_order=row.display_order,
    )


class SqlSubjectRepository:
    def __init__(
        self, session: AsyncSession, enabled_subjects: set[str] | None = None
    ) -> None:
        self._session = session
        # Product scope guard: restrict visible subjects (biology-beta). None = all.
        self._enabled = enabled_subjects

    async def get(self, subject_id: UUID) -> domain.Subject | None:
        row = await self._session.get(orm.Subject, subject_id)
        return _to_subject(row) if row else None

    async def list(self) -> list[domain.Subject]:
        stmt = select(orm.Subject).order_by(orm.Subject.display_order)
        if self._enabled is not None:
            valid = orm.NeetSubject._value2member_map_
            allowed = [orm.NeetSubject(n) for n in self._enabled if n in valid]
            stmt = stmt.where(orm.Subject.name.in_(allowed))
        result = await self._session.execute(stmt)
        return [_to_subject(r) for r in result.scalars().all()]

    async def add(self, subject: domain.Subject) -> domain.Subject:
        row = orm.Subject(
            id=subject.id,
            name=orm.NeetSubject(subject.name.value),
            branch=orm.BioBranch(subject.branch.value),
            neet_weightage_marks=subject.neet_weightage_marks,
            display_order=subject.display_order,
        )
        self._session.add(row)
        await self._session.flush()
        return _to_subject(row)


class SqlChapterRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, chapter_id: UUID) -> domain.Chapter | None:
        row = await self._session.get(orm.Chapter, chapter_id)
        return _to_chapter(row) if row else None

    async def list_by_subject(self, subject_id: UUID) -> list[domain.Chapter]:
        result = await self._session.execute(
            select(orm.Chapter)
            .where(orm.Chapter.subject_id == subject_id, orm.Chapter.deleted_at.is_(None))
            .order_by(orm.Chapter.display_order)
        )
        return [_to_chapter(r) for r in result.scalars().all()]

    async def add(self, chapter: domain.Chapter) -> domain.Chapter:
        row = orm.Chapter(
            id=chapter.id,
            subject_id=chapter.subject_id,
            ncert_class=orm.NcertClass(chapter.ncert_class.value),
            title=chapter.title,
            slug=chapter.slug,
            chapter_number=chapter.chapter_number,
            description=chapter.description,
            display_order=chapter.display_order,
        )
        self._session.add(row)
        await self._session.flush()
        return _to_chapter(row)


class SqlConceptRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, concept_id: UUID) -> domain.Concept | None:
        row = await self._session.get(orm.Concept, concept_id)
        return _to_concept(row) if row else None

    async def list_by_chapter(self, chapter_id: UUID) -> list[domain.Concept]:
        result = await self._session.execute(
            select(orm.Concept)
            .where(orm.Concept.chapter_id == chapter_id, orm.Concept.deleted_at.is_(None))
            .order_by(orm.Concept.display_order)
        )
        return [_to_concept(r) for r in result.scalars().all()]

    async def add(self, concept: domain.Concept) -> domain.Concept:
        row = orm.Concept(
            id=concept.id,
            chapter_id=concept.chapter_id,
            title=concept.title,
            slug=concept.slug,
            summary=concept.summary,
            difficulty_baseline=concept.difficulty_baseline,
            estimated_learn_minutes=concept.estimated_learn_minutes,
            display_order=concept.display_order,
        )
        self._session.add(row)
        await self._session.flush()
        return _to_concept(row)
