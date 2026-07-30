"""Ranking chapters by the marks a student stands to lose.

Shared because two modules need the same ranking and modules never import each
other's internals: **analytics** shows it, and **assessment** builds a targeted
paper from it. Two copies of this arithmetic would drift, and then the test the
student is told targets their weak areas would target different chapters from
the ones the dashboard calls weak.

The measure is weightage × (1 − mastery), not accuracy. A 60% in a 4-mark
chapter loses 1.6 marks; an 85% in a 20-mark chapter loses 3. Ranking by
accuracy sends the student to the first one, which is the wrong place. A chapter
never touched counts as zero mastery rather than being skipped — an unstudied
chapter is the *most* at risk, and excluding it would rank it as if it were
fine.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chapter, Concept, ConceptMastery, Subject


async def chapter_risk(session: AsyncSession, student_id: uuid.UUID) -> list[dict]:
    """Every weighted chapter, most at risk first."""
    rows = (
        await session.execute(
            select(
                Chapter.id,
                Chapter.title,
                Chapter.ncert_class,
                Subject.name,
                Subject.branch,
                Chapter.neet_weightage_marks,
                func.count(Concept.id),
                func.coalesce(func.sum(ConceptMastery.mastery_score), 0.0),
                func.count(ConceptMastery.id),
            )
            .select_from(Chapter)
            .join(Subject, Subject.id == Chapter.subject_id)
            .join(Concept, Concept.chapter_id == Chapter.id, isouter=True)
            .join(
                ConceptMastery,
                (ConceptMastery.concept_id == Concept.id)
                & (ConceptMastery.student_id == student_id),
                isouter=True,
            )
            .where(Chapter.deleted_at.is_(None), Concept.deleted_at.is_(None))
            .group_by(
                Chapter.id,
                Chapter.title,
                Chapter.ncert_class,
                Subject.name,
                Subject.branch,
                Chapter.neet_weightage_marks,
            )
        )
    ).all()

    chapters: list[dict] = []
    for (
        chapter_id,
        title,
        ncert_class,
        subject,
        branch,
        weightage,
        concept_count,
        mastery_sum,
        mastered_rows,
    ) in rows:
        if not concept_count:
            continue
        weight = int(weightage or 0)
        if not weight:
            continue
        mastery = float(mastery_sum or 0.0) / concept_count
        chapters.append(
            {
                "chapter_id": str(chapter_id),
                "title": title,
                "ncert_class": ncert_class.value,
                "subject": subject.value,
                "branch": branch.value,
                "weightage_marks": weight,
                "mastery": round(mastery, 4),
                "marks_at_risk": round(weight * (1.0 - mastery), 1),
                "concepts": int(concept_count),
                "concepts_started": int(mastered_rows or 0),
            }
        )

    chapters.sort(key=lambda c: c["marks_at_risk"], reverse=True)
    return chapters
