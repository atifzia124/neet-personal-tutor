"""Content cluster ORM models (Phase 3 §4): Subject -> Chapter -> Concept ->
Learning Objective, plus the relational mirror of concept-graph edges.
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import GUID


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


class ConceptRelationType(str, enum.Enum):
    requires = "requires"
    related_to = "related_to"
    tested_in = "tested_in"
    explains = "explains"
    misconception_of = "misconception_of"
    part_of = "part_of"
    prerequisite_for = "prerequisite_for"


class Subject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "subject"
    __table_args__ = (UniqueConstraint("name", "branch", name="uq_subject_name_branch"),)

    name: Mapped[NeetSubject] = mapped_column(
        Enum(NeetSubject, name="neet_subject"), nullable=False
    )
    branch: Mapped[BioBranch] = mapped_column(
        Enum(BioBranch, name="bio_branch"), default=BioBranch.not_applicable, nullable=False
    )
    neet_weightage_marks: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    chapters: Mapped[list[Chapter]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )


class Chapter(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "chapter"
    __table_args__ = (
        UniqueConstraint("subject_id", "ncert_class", "slug", name="uq_chapter_subject_class_slug"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("subject.id", ondelete="RESTRICT"), nullable=False
    )
    ncert_class: Mapped[NcertClass] = mapped_column(
        Enum(NcertClass, name="ncert_class"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), nullable=False)
    chapter_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    # The NCERT unit this chapter belongs to ("Unit III — Cell: Structure and
    # Function"). Every NCERT science textbook groups its chapters into units,
    # so this is the one heading students, teachers and the syllabus document
    # all share — unlike Botany/Zoology, which is a NEET paper split rather than
    # a textbook one and has no counterpart in Physics or Chemistry.
    unit_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    unit_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Marks this chapter is typically worth in NEET. Drives "marks at risk",
    # which ranks the syllabus by what the student stands to lose rather than by
    # mastery percentage — a 60% in a 4-mark chapter is not the problem an 85%
    # in a 20-mark chapter is. Approximate and editable; see biology_catalogue.
    neet_weightage_marks: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    subject: Mapped[Subject] = relationship(back_populates="chapters")
    concepts: Mapped[list[Concept]] = relationship(
        back_populates="chapter", cascade="all, delete-orphan"
    )


class Concept(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "concept"
    __table_args__ = (UniqueConstraint("chapter_id", "slug", name="uq_concept_chapter_slug"),)

    chapter_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("chapter.id", ondelete="RESTRICT"), nullable=False
    )
    neo4j_node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty_baseline: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    estimated_learn_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    chapter: Mapped[Chapter] = relationship(back_populates="concepts")
    objectives: Mapped[list[LearningObjective]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )


class LearningObjective(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "learning_objective"

    concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="CASCADE"), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    bloom_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    concept: Mapped[Concept] = relationship(back_populates="objectives")


class ConceptRelation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "concept_relation"
    __table_args__ = (
        UniqueConstraint(
            "source_concept_id", "target_concept_id", "relation_type",
            name="uq_concept_relation",
        ),
        CheckConstraint(
            "source_concept_id <> target_concept_id", name="no_self_relation"
        ),
    )

    source_concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_concept_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("concept.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relation_type: Mapped[ConceptRelationType] = mapped_column(
        Enum(ConceptRelationType, name="concept_relation_type"), nullable=False
    )
    weight: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
