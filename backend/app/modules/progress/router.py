"""Progress routes: syllabus coverage and per-subject progress rollup.

Distinct from analytics (which is diagnostic/predictive): progress answers
"how much of the syllabus have I covered and consolidated?" — the coverage and
retention spine that the planner and revision engine build on.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chapter, Concept, ConceptMastery, Subject
from app.shared.deps import CurrentUser, get_current_student, get_session

router = APIRouter(prefix="/progress", tags=["progress"])


class SubjectProgressOut(BaseModel):
    subject: str
    total_concepts: int
    started_concepts: int
    mastered_concepts: int
    coverage_pct: float
    avg_mastery: float
    avg_retention: float


class ProgressOut(BaseModel):
    overall_coverage_pct: float
    overall_mastery: float
    total_concepts: int
    started_concepts: int
    mastered_concepts: int
    subjects: list[SubjectProgressOut]


MASTERED_THRESHOLD = 0.75


@router.get("", response_model=ProgressOut)
async def get_progress(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ProgressOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id

    rows = (
        await session.execute(
            select(
                Subject.name,
                func.count(func.distinct(Concept.id)),
                func.count(func.distinct(ConceptMastery.concept_id)),
                func.avg(ConceptMastery.mastery_score),
                func.avg(ConceptMastery.retention_score),
            )
            .select_from(Subject)
            .join(Chapter, Chapter.subject_id == Subject.id)
            .join(Concept, (Concept.chapter_id == Chapter.id) & (Concept.deleted_at.is_(None)))
            .join(
                ConceptMastery,
                (ConceptMastery.concept_id == Concept.id)
                & (ConceptMastery.student_id == student_id),
                isouter=True,
            )
            .group_by(Subject.name)
            .order_by(Subject.name)
        )
    ).all()

    subjects: list[SubjectProgressOut] = []
    tot_concepts = tot_started = 0
    mastery_weighted = 0.0

    for name, total, started, avg_m, avg_r in rows:
        mastered = (
            await session.execute(
                select(func.count(ConceptMastery.concept_id))
                .join(Concept, Concept.id == ConceptMastery.concept_id)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .join(Subject, Subject.id == Chapter.subject_id)
                .where(
                    ConceptMastery.student_id == student_id,
                    Subject.name == name,
                    ConceptMastery.mastery_score >= MASTERED_THRESHOLD,
                )
            )
        ).scalar_one()
        avg_mastery = float(avg_m) if avg_m is not None else 0.0
        subjects.append(
            SubjectProgressOut(
                subject=name.value,
                total_concepts=int(total),
                started_concepts=int(started),
                mastered_concepts=int(mastered),
                coverage_pct=round(100 * started / total, 1) if total else 0.0,
                avg_mastery=round(avg_mastery, 4),
                avg_retention=round(float(avg_r) if avg_r is not None else 0.0, 4),
            )
        )
        tot_concepts += int(total)
        tot_started += int(started)
        mastery_weighted += avg_mastery * int(total)

    total_mastered = sum(s.mastered_concepts for s in subjects)
    return ProgressOut(
        overall_coverage_pct=round(100 * tot_started / tot_concepts, 1) if tot_concepts else 0.0,
        overall_mastery=round(mastery_weighted / tot_concepts, 4) if tot_concepts else 0.0,
        total_concepts=tot_concepts,
        started_concepts=tot_started,
        mastered_concepts=total_mastered,
        subjects=subjects,
    )
