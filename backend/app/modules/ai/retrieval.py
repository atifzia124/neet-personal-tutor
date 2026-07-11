"""Lightweight grounded retrieval over the published content (RAG-lite).

The production design (Phase 2 §5.4) is hybrid Qdrant + Neo4j retrieval; this
module implements the same contract with Postgres/SQLite keyword scoring so the
whole product works with zero external stores. It is the fallback path the
architecture demands anyway ("if Qdrant/Neo4j is down: degrade to
Postgres-backed content") — swap-in point for the vector stack later.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chapter,
    Concept,
    ConceptRelation,
    ConceptRelationType,
    ContentChunk,
    ContentStatus,
    ContentVersion,
    Subject,
)

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "what", "why", "how", "does", "do",
    "of", "in", "on", "to", "and", "or", "for", "with", "between", "explain",
    "me", "i", "my", "can", "you", "please", "about", "tell",
}


def _tokens(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9']+", text.lower()) if t not in _STOPWORDS and len(t) > 2
    }


@dataclass(slots=True)
class RetrievedConcept:
    concept: Concept
    chapter: Chapter
    subject: Subject
    score: float
    prerequisites: list[Concept]


@dataclass(slots=True)
class RetrievedChunk:
    chunk_id: str
    text: str
    chunk_type: str
    concept: Concept | None
    chapter: Chapter | None
    subject: Subject | None
    version_number: int
    score: float

    @property
    def citation_title(self) -> str:
        parts = []
        if self.subject is not None:
            parts.append(self.subject.name.value.title())
        if self.chapter is not None:
            parts.append(self.chapter.title)
        if self.concept is not None:
            parts.append(self.concept.title)
        return " › ".join(parts) or "NCERT"


async def retrieve_chunks(
    session: AsyncSession,
    query: str,
    *,
    limit: int = 4,
) -> list[RetrievedChunk]:
    """Score published NCERT chunks by token overlap. This is the real grounding
    path once content is ingested; returns chunk-level citations with version
    provenance. Empty until NCERT text is ingested (then the tutor cites chunks,
    not just concept summaries)."""
    q_tokens = _tokens(query)
    if not q_tokens:
        return []

    rows = (
        await session.execute(
            select(ContentChunk, ContentVersion.version_number, Concept, Chapter, Subject)
            .join(ContentVersion, ContentVersion.id == ContentChunk.content_version_id)
            .join(Concept, Concept.id == ContentChunk.concept_id, isouter=True)
            .join(Chapter, Chapter.id == Concept.chapter_id, isouter=True)
            .join(Subject, Subject.id == Chapter.subject_id, isouter=True)
            .where(ContentVersion.status == ContentStatus.published)
        )
    ).all()

    scored: list[RetrievedChunk] = []
    for chunk, version_number, concept, chapter, subject in rows:
        overlap = len(q_tokens & _tokens(chunk.text))
        if concept is not None:
            overlap += 2 * len(q_tokens & _tokens(concept.title))
        if overlap <= 0:
            continue
        # Normalize slightly by length so long chunks don't dominate purely on size.
        score = overlap / (1 + len(chunk.text.split()) / 200)
        scored.append(
            RetrievedChunk(
                chunk_id=str(chunk.id),
                text=chunk.text,
                chunk_type=chunk.chunk_type,
                concept=concept,
                chapter=chapter,
                subject=subject,
                version_number=version_number,
                score=score,
            )
        )
    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:limit]


async def retrieve_concepts(
    session: AsyncSession,
    query: str,
    *,
    limit: int = 3,
) -> list[RetrievedConcept]:
    """Score every concept by token overlap with title/summary/chapter, then
    expand the best hits with their prerequisite concepts (graph expansion)."""
    q_tokens = _tokens(query)
    if not q_tokens:
        return []

    rows = (
        await session.execute(
            select(Concept, Chapter, Subject)
            .join(Chapter, Chapter.id == Concept.chapter_id)
            .join(Subject, Subject.id == Chapter.subject_id)
            .where(Concept.deleted_at.is_(None))
        )
    ).all()

    scored: list[tuple[float, Concept, Chapter, Subject]] = []
    for concept, chapter, subject in rows:
        title_tokens = _tokens(concept.title)
        summary_tokens = _tokens(concept.summary or "")
        chapter_tokens = _tokens(chapter.title)
        score = (
            3.0 * len(q_tokens & title_tokens)
            + 1.0 * len(q_tokens & summary_tokens)
            + 1.5 * len(q_tokens & chapter_tokens)
        )
        if score > 0:
            scored.append((score, concept, chapter, subject))

    scored.sort(key=lambda t: t[0], reverse=True)
    results: list[RetrievedConcept] = []
    for score, concept, chapter, subject in scored[:limit]:
        prereq_rows = (
            await session.execute(
                select(Concept)
                .join(
                    ConceptRelation,
                    ConceptRelation.target_concept_id == Concept.id,
                )
                .where(
                    ConceptRelation.source_concept_id == concept.id,
                    ConceptRelation.relation_type == ConceptRelationType.requires,
                )
            )
        ).scalars().all()
        results.append(
            RetrievedConcept(
                concept=concept,
                chapter=chapter,
                subject=subject,
                score=score,
                prerequisites=list(prereq_rows),
            )
        )
    return results
