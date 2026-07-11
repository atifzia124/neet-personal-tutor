"""Admin routes: AI-question review queue (human-in-the-loop QA gate),
question generation, user overview, platform stats.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.container import Container
from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Attempt,
    Concept,
    Difficulty,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    StudentProfile,
    UserRole,
)
from app.shared.deps import CurrentUser, get_container, get_session, require_role

router = APIRouter(prefix="/admin", tags=["admin"])

_admin = Depends(require_role(UserRole.admin))


class ReviewQuestionOut(BaseModel):
    id: UUID
    concept_id: UUID
    concept_title: str
    q_type: str
    difficulty: str
    origin: str
    status: str
    stem: str
    options: list[dict]
    correct_explanation: str
    generation_meta: dict | None
    created_at: datetime


class GenerateQuestionIn(BaseModel):
    concept_id: UUID
    difficulty: str = Field(pattern="^(easy|medium|hard|neet_level)$")
    count: int = Field(default=1, ge=1, le=10)


class StatsOut(BaseModel):
    students: int
    questions_total: int
    questions_pending_review: int
    attempts_total: int


@router.get("/questions", response_model=list[ReviewQuestionOut])
async def review_queue(
    status: str = "pending_review",
    principal: CurrentUser = _admin,
    session: AsyncSession = Depends(get_session),
) -> list[ReviewQuestionOut]:
    rows = (
        await session.execute(
            select(Question, Concept.title)
            .join(Concept, Concept.id == Question.concept_id)
            .where(Question.status == QuestionStatus(status), Question.deleted_at.is_(None))
            .options(selectinload(Question.options))
            .order_by(Question.created_at.desc())
            .limit(100)
        )
    ).all()
    return [
        ReviewQuestionOut(
            id=q.id,
            concept_id=q.concept_id,
            concept_title=title,
            q_type=q.q_type.value,
            difficulty=q.difficulty.value,
            origin=q.origin.value,
            status=q.status.value,
            stem=q.stem,
            options=[
                {
                    "label": o.label,
                    "text": o.text,
                    "is_correct": o.is_correct,
                    "rationale": o.rationale,
                }
                for o in q.options
            ],
            correct_explanation=q.correct_explanation,
            generation_meta=q.generation_meta,
            created_at=q.created_at,
        )
        for q, title in rows
    ]


@router.post("/questions/generate", response_model=list[ReviewQuestionOut], status_code=201)
async def generate_questions(
    body: GenerateQuestionIn,
    principal: CurrentUser = _admin,
    session: AsyncSession = Depends(get_session),
    container: Container = Depends(get_container),
) -> list[ReviewQuestionOut]:
    concept = await session.get(Concept, body.concept_id)
    if concept is None:
        raise NotFoundError("Concept not found", code="concept_not_found")

    created: list[Question] = []
    for _ in range(body.count):
        try:
            generated = await container.ai.generate_question(
                session, concept_id=str(body.concept_id), difficulty=body.difficulty
            )
        except ValueError as exc:
            raise DomainRuleError(str(exc), code="generation_failed") from exc
        question = Question(
            concept_id=body.concept_id,
            q_type=QuestionType(generated.q_type),
            origin=QuestionOrigin.ai_generated,
            status=QuestionStatus.pending_review,  # human QA gate — PRD §12
            difficulty=Difficulty(generated.difficulty),
            bloom_level=generated.bloom_level,
            stem=generated.stem,
            correct_explanation=generated.correct_explanation,
            common_mistakes=generated.common_mistakes,
            estimated_seconds=generated.estimated_seconds,
            generation_meta=generated.generation_meta,
        )
        session.add(question)
        await session.flush()
        option_dicts = []
        for i, opt in enumerate(generated.options):
            session.add(
                QuestionOption(
                    question_id=question.id,
                    label=opt["label"],
                    text=opt["text"],
                    is_correct=opt["is_correct"],
                    rationale=opt.get("rationale"),
                    display_order=i,
                )
            )
            option_dicts.append(
                {
                    "label": opt["label"],
                    "text": opt["text"],
                    "is_correct": opt["is_correct"],
                    "rationale": opt.get("rationale"),
                }
            )
        await session.flush()
        # Build the DTO from the values we just persisted — avoids a lazy load
        # of the options relationship in async context.
        created.append(
            ReviewQuestionOut(
                id=question.id,
                concept_id=question.concept_id,
                concept_title=concept.title,
                q_type=question.q_type.value,
                difficulty=question.difficulty.value,
                origin=question.origin.value,
                status=question.status.value,
                stem=question.stem,
                options=option_dicts,
                correct_explanation=question.correct_explanation,
                generation_meta=question.generation_meta,
                created_at=datetime.now(timezone.utc),
            )
        )

    await session.flush()
    return created


@router.post("/questions/{question_id}/approve", status_code=204, response_class=Response)
async def approve_question(
    question_id: UUID,
    principal: CurrentUser = _admin,
    session: AsyncSession = Depends(get_session),
) -> Response:
    await _set_status(question_id, QuestionStatus.approved, session)
    return Response(status_code=204)


@router.post("/questions/{question_id}/reject", status_code=204, response_class=Response)
async def reject_question(
    question_id: UUID,
    principal: CurrentUser = _admin,
    session: AsyncSession = Depends(get_session),
) -> Response:
    await _set_status(question_id, QuestionStatus.rejected, session)
    return Response(status_code=204)


@router.get("/stats", response_model=StatsOut)
async def stats(
    principal: CurrentUser = _admin,
    session: AsyncSession = Depends(get_session),
) -> StatsOut:
    students = (await session.execute(select(func.count(StudentProfile.id)))).scalar_one()
    questions_total = (
        await session.execute(
            select(func.count(Question.id)).where(Question.deleted_at.is_(None))
        )
    ).scalar_one()
    pending = (
        await session.execute(
            select(func.count(Question.id)).where(
                Question.status == QuestionStatus.pending_review
            )
        )
    ).scalar_one()
    attempts = (await session.execute(select(func.count(Attempt.id)))).scalar_one()
    return StatsOut(
        students=students,
        questions_total=questions_total,
        questions_pending_review=pending,
        attempts_total=attempts,
    )


async def _set_status(
    question_id: UUID, status: QuestionStatus, session: AsyncSession
) -> None:
    question = await session.get(Question, question_id)
    if question is None:
        raise NotFoundError("Question not found", code="question_not_found")
    if question.status != QuestionStatus.pending_review:
        raise DomainRuleError("Question is not awaiting review", code="not_in_review")
    question.status = status
    await session.flush()
