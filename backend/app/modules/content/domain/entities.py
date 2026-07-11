"""Domain entities and value objects for the content module.

Pure Python. NO imports from FastAPI, SQLAlchemy, Pydantic, or any I/O library
(Clean Architecture — Phase 2 §1.2). Business rules about the syllabus live here
and are unit-testable with zero infrastructure.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from uuid import UUID

from app.core.errors import DomainRuleError


class NeetSubject(str, enum.Enum):
    physics = "physics"
    chemistry = "chemistry"
    biology = "biology"


class BioBranch(str, enum.Enum):
    botany = "botany"
    zoology = "zoology"
    not_applicable = "not_applicable"


class NcertClass(str, enum.Enum):
    class_11 = "class_11"
    class_12 = "class_12"


@dataclass(slots=True)
class Concept:
    id: UUID
    chapter_id: UUID
    title: str
    slug: str
    summary: str | None = None
    difficulty_baseline: int | None = None
    estimated_learn_minutes: int | None = None
    display_order: int = 0

    def __post_init__(self) -> None:
        if self.difficulty_baseline is not None and not 1 <= self.difficulty_baseline <= 5:
            raise DomainRuleError(
                "difficulty_baseline must be between 1 and 5",
                code="invalid_difficulty",
            )


@dataclass(slots=True)
class Chapter:
    id: UUID
    subject_id: UUID
    ncert_class: NcertClass
    title: str
    slug: str
    chapter_number: int | None = None
    description: str | None = None
    display_order: int = 0
    concepts: list[Concept] = field(default_factory=list)


@dataclass(slots=True)
class Subject:
    id: UUID
    name: NeetSubject
    branch: BioBranch = BioBranch.not_applicable
    neet_weightage_marks: int | None = None
    display_order: int = 0

    @property
    def is_biology(self) -> bool:
        return self.name is NeetSubject.biology

    def __post_init__(self) -> None:
        # Domain rule: only biology may carry a botany/zoology branch.
        if self.branch is not BioBranch.not_applicable and not self.is_biology:
            raise DomainRuleError(
                "Only biology subjects may have a botany/zoology branch",
                code="invalid_branch",
            )
