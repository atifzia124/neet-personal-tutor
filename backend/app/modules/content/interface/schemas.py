"""Pydantic request/response DTOs for the content API (interface layer).

Separate from domain entities on purpose: the wire contract can evolve
independently of internal business objects. Mappers convert domain -> schema.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.content.domain import entities as domain


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    branch: str
    neet_weightage_marks: int | None
    display_order: int

    @classmethod
    def from_domain(cls, s: domain.Subject) -> SubjectOut:
        return cls(
            id=s.id,
            name=s.name.value,
            branch=s.branch.value,
            neet_weightage_marks=s.neet_weightage_marks,
            display_order=s.display_order,
        )


class ChapterOut(BaseModel):
    id: UUID
    subject_id: UUID
    ncert_class: str
    title: str
    slug: str
    chapter_number: int | None
    display_order: int

    @classmethod
    def from_domain(cls, c: domain.Chapter) -> ChapterOut:
        return cls(
            id=c.id,
            subject_id=c.subject_id,
            ncert_class=c.ncert_class.value,
            title=c.title,
            slug=c.slug,
            chapter_number=c.chapter_number,
            display_order=c.display_order,
        )


class ConceptOut(BaseModel):
    id: UUID
    chapter_id: UUID
    title: str
    slug: str
    summary: str | None
    difficulty_baseline: int | None
    estimated_learn_minutes: int | None
    display_order: int

    @classmethod
    def from_domain(cls, c: domain.Concept) -> ConceptOut:
        return cls(
            id=c.id,
            chapter_id=c.chapter_id,
            title=c.title,
            slug=c.slug,
            summary=c.summary,
            difficulty_baseline=c.difficulty_baseline,
            estimated_learn_minutes=c.estimated_learn_minutes,
            display_order=c.display_order,
        )
