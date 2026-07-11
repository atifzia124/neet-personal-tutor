"""Error notebook + bookmarks routes.

The error notebook is derived, not stored: a question is "in the notebook"
while the student's most recent attempt at it is wrong. Re-attempting it
correctly clears it automatically — the same learning-model spine records
the new attempt, so mastery/retention/streak all update consistently.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    Attempt,
    Chapter,
    Concept,
    Evaluation,
    Misconception,
    Question,
    QuestionBookmark,
    Subject,
)
from app.modules.assessment.service import AssessmentService
from app.shared.deps import CurrentUser, get_current_student, get_session

router = APIRouter(tags=["notebook"])


# ------------------------------------------------------------------ schemas
class OptionOut(BaseModel):
    id: UUID
    label: str
    text: str


class NotebookQuestionOut(BaseModel):
    question_id: UUID
    stem: str
    passage: str | None
    difficulty: str
    q_type: str
    options: list[OptionOut]
    concept_id: UUID
    concept_title: str
    subject: str
    chapter: str
    # review context
    correct_option_id: UUID | None
    explanation: str
    error_category: str | None = None
    misconception: str | None = None
    times_wrong: int = 0
    last_attempted_at: datetime | None = None
    bookmarked: bool = False


class ReattemptIn(BaseModel):
    question_id: UUID
    selected_option_id: UUID | None = None
    time_taken_seconds: int | None = Field(default=None, ge=0, le=3600)


class ReattemptOut(BaseModel):
    is_correct: bool
    correct_option_id: UUID | None
    feedback: str
    misconception: str | None
    cleared: bool  # correct answer removes it from the notebook


class BookmarkToggleOut(BaseModel):
    question_id: UUID
    bookmarked: bool


class NotebookSummaryOut(BaseModel):
    mistakes: int
    bookmarks: int


# ------------------------------------------------------------------ helpers
async def _question_context(
    session: AsyncSession, question_ids: list[UUID]
) -> dict[UUID, tuple[str, str, str]]:
    """question_id -> (concept_title, subject, chapter)."""
    if not question_ids:
        return {}
    rows = (
        await session.execute(
            select(Question.id, Concept.title, Subject.name, Chapter.title)
            .join(Concept, Concept.id == Question.concept_id)
            .join(Chapter, Chapter.id == Concept.chapter_id)
            .join(Subject, Subject.id == Chapter.subject_id)
            .where(Question.id.in_(question_ids))
        )
    ).all()
    return {qid: (ct, sn.value, cht) for qid, ct, sn, cht in rows}


def _base_out(q: Question, ctx: tuple[str, str, str]) -> dict:
    correct = next((o for o in q.options if o.is_correct), None)
    return {
        "question_id": q.id,
        "stem": q.stem,
        "passage": q.passage,
        "difficulty": q.difficulty.value,
        "q_type": q.q_type.value,
        "options": [OptionOut(id=o.id, label=o.label, text=o.text) for o in q.options],
        "concept_id": q.concept_id,
        "concept_title": ctx[0],
        "subject": ctx[1],
        "chapter": ctx[2],
        "correct_option_id": correct.id if correct else None,
        "explanation": q.correct_explanation,
    }


async def _latest_wrong_attempts(
    session: AsyncSession, student_id: UUID
) -> list[tuple[UUID, datetime, int]]:
    """Questions whose LATEST attempt is wrong: (question_id, last_at, times_wrong)."""
    latest = (
        select(
            Attempt.question_id,
            func.max(Attempt.created_at).label("last_at"),
        )
        .where(Attempt.student_id == student_id)
        .group_by(Attempt.question_id)
        .subquery()
    )
    last_rows = (
        await session.execute(
            select(Attempt.question_id, Attempt.created_at, Attempt.is_correct)
            .join(
                latest,
                (Attempt.question_id == latest.c.question_id)
                & (Attempt.created_at == latest.c.last_at),
            )
            .where(Attempt.student_id == student_id)
        )
    ).all()
    # Timestamps can tie (second precision on SQLite): a question stays a
    # "mistake" only if NO attempt at the latest timestamp was correct.
    any_correct_at_last: dict[UUID, bool] = {}
    at_by_qid: dict[UUID, datetime] = {}
    for qid, at, ok in last_rows:
        at_by_qid[qid] = at
        any_correct_at_last[qid] = any_correct_at_last.get(qid, False) or bool(ok)
    wrong_ids = [qid for qid, ok in any_correct_at_last.items() if not ok]
    if not wrong_ids:
        return []
    wrong_counts = dict(
        (
            await session.execute(
                select(Attempt.question_id, func.count(Attempt.id))
                .where(
                    Attempt.student_id == student_id,
                    Attempt.question_id.in_(wrong_ids),
                    Attempt.is_correct.is_(False),
                )
                .group_by(Attempt.question_id)
            )
        ).all()
    )
    out = [(qid, at_by_qid[qid], int(wrong_counts.get(qid, 1))) for qid in wrong_ids]
    out.sort(key=lambda r: r[1], reverse=True)
    return out


# ------------------------------------------------------------------- routes
@router.get("/notebook/summary", response_model=NotebookSummaryOut)
async def notebook_summary(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> NotebookSummaryOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    mistakes = await _latest_wrong_attempts(session, student_id)
    bookmarks = (
        await session.execute(
            select(func.count(QuestionBookmark.id)).where(
                QuestionBookmark.student_id == student_id
            )
        )
    ).scalar_one()
    return NotebookSummaryOut(mistakes=len(mistakes), bookmarks=int(bookmarks))


@router.get("/notebook/mistakes", response_model=list[NotebookQuestionOut])
async def list_mistakes(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[NotebookQuestionOut]:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    wrong = await _latest_wrong_attempts(session, student_id)
    qids = [qid for qid, _at, _n in wrong]
    if not qids:
        return []

    questions = (
        (
            await session.execute(
                select(Question)
                .where(Question.id.in_(qids))
                .options(selectinload(Question.options))
            )
        )
        .scalars()
        .all()
    )
    q_by_id = {q.id: q for q in questions}
    ctx = await _question_context(session, qids)
    bookmarked = set(
        (
            await session.execute(
                select(QuestionBookmark.question_id).where(
                    QuestionBookmark.student_id == student_id,
                    QuestionBookmark.question_id.in_(qids),
                )
            )
        )
        .scalars()
        .all()
    )

    # Diagnosis from the latest wrong attempt's evaluation.
    eval_rows = (
        await session.execute(
            select(Attempt.question_id, Evaluation.error_category, Misconception.name)
            .join(Evaluation, Evaluation.attempt_id == Attempt.id)
            .outerjoin(Misconception, Misconception.id == Evaluation.misconception_id)
            .where(
                Attempt.student_id == student_id,
                Attempt.question_id.in_(qids),
                Attempt.is_correct.is_(False),
            )
            .order_by(Attempt.created_at)
        )
    ).all()
    diagnosis = {qid: (cat, mname) for qid, cat, mname in eval_rows}  # latest wins

    out: list[NotebookQuestionOut] = []
    for qid, last_at, times_wrong in wrong:
        q = q_by_id.get(qid)
        if q is None or qid not in ctx:
            continue
        cat, mname = diagnosis.get(qid, (None, None))
        out.append(
            NotebookQuestionOut(
                **_base_out(q, ctx[qid]),
                error_category=cat,
                misconception=mname,
                times_wrong=times_wrong,
                last_attempted_at=last_at,
                bookmarked=qid in bookmarked,
            )
        )
    return out


@router.post("/notebook/reattempt", response_model=ReattemptOut)
async def reattempt(
    body: ReattemptIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ReattemptOut:
    """Re-attempt a notebook/bookmarked question outside any session.

    Goes through the same Evaluation Agent so mastery, retention, streak and
    misconception tracking update exactly like normal practice.
    """
    assert principal.student_profile is not None
    service = AssessmentService(session)
    _attempt, evaluation, question, _sel = await service.evaluate_attempt(
        student_id=principal.student_profile.id,
        question_id=body.question_id,
        selected_option_id=body.selected_option_id,
        time_taken_seconds=body.time_taken_seconds,
    )
    correct_option = next((o for o in question.options if o.is_correct), None)
    return ReattemptOut(
        is_correct=evaluation.is_correct,
        correct_option_id=correct_option.id if correct_option else None,
        feedback=evaluation.feedback_text or "",
        misconception=await service.misconception_name(evaluation.misconception_id),
        cleared=evaluation.is_correct,
    )


@router.get("/bookmarks", response_model=list[NotebookQuestionOut])
async def list_bookmarks(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[NotebookQuestionOut]:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    rows = (
        await session.execute(
            select(QuestionBookmark)
            .where(QuestionBookmark.student_id == student_id)
            .order_by(QuestionBookmark.created_at.desc())
        )
    ).scalars().all()
    qids = [b.question_id for b in rows]
    if not qids:
        return []
    questions = (
        (
            await session.execute(
                select(Question)
                .where(Question.id.in_(qids))
                .options(selectinload(Question.options))
            )
        )
        .scalars()
        .all()
    )
    q_by_id = {q.id: q for q in questions}
    ctx = await _question_context(session, qids)
    out: list[NotebookQuestionOut] = []
    for b in rows:
        q = q_by_id.get(b.question_id)
        if q is None or b.question_id not in ctx:
            continue
        out.append(
            NotebookQuestionOut(**_base_out(q, ctx[b.question_id]), bookmarked=True)
        )
    return out


@router.put("/bookmarks/{question_id}", response_model=BookmarkToggleOut)
async def toggle_bookmark(
    question_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> BookmarkToggleOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    existing = (
        await session.execute(
            select(QuestionBookmark).where(
                QuestionBookmark.student_id == student_id,
                QuestionBookmark.question_id == question_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await session.execute(
            delete(QuestionBookmark).where(QuestionBookmark.id == existing.id)
        )
        await session.flush()
        return BookmarkToggleOut(question_id=question_id, bookmarked=False)

    # validate the question exists (404 via service pattern kept simple here)
    q = await session.get(Question, question_id)
    if q is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Question not found", code="question_not_found")
    session.add(QuestionBookmark(student_id=student_id, question_id=question_id))
    await session.flush()
    return BookmarkToggleOut(question_id=question_id, bookmarked=True)
