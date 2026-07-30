"""Assessment HTTP routes: practice sessions and NEET-pattern mock tests."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.container import Container
from app.core.errors import DomainRuleError, NotFoundError, RateLimitError
from app.db.models import (
    Attempt,
    Chapter,
    Concept,
    ConceptMastery,
    MockAttemptStatus,
    MockTest,
    MockTestAttempt,
    PlanTier,
    PracticeSession,
    Question,
    QuestionStatus,
    SessionMode,
    SessionStatus,
    Subject,
)
from app.modules.assessment.service import AssessmentService
from app.shared.deps import (
    CurrentUser,
    get_container,
    get_current_student,
    get_session,
    get_settings_dep,
)
from app.shared.learning_model import LearningModelService

router = APIRouter(tags=["assessment"])


# ------------------------------------------------------------------ schemas
class StartSessionIn(BaseModel):
    mode: str = Field(pattern="^(adaptive|chapter|concept|custom)$")
    subject_id: UUID | None = None
    chapter_id: UUID | None = None
    concept_id: UUID | None = None


class OptionOut(BaseModel):
    id: UUID
    label: str
    text: str


class QuestionOut(BaseModel):
    id: UUID
    q_type: str
    difficulty: str
    bloom_level: str | None = None
    stem: str
    passage: str | None
    options: list[OptionOut]
    estimated_seconds: int | None
    concept_id: UUID
    # A short, proactive "watch out for X" surfaced when the student has a recurring
    # misconception on this question's concept (panel B7). None when there's none.
    preemptive_hint: str | None = None


class SessionOut(BaseModel):
    id: UUID
    mode: str
    status: str
    question_count: int
    correct_count: int
    question: QuestionOut | None = None


class SubmitAttemptIn(BaseModel):
    question_id: UUID
    selected_option_id: UUID | None = None
    time_taken_seconds: int | None = Field(default=None, ge=0, le=3600)
    self_confidence: int | None = Field(default=None, ge=1, le=5)


class EvaluationOut(BaseModel):
    attempt_id: UUID
    is_correct: bool
    error_category: str | None
    is_likely_guess: bool
    misconception: str | None
    feedback: str
    correct_option_id: UUID | None
    next_question: QuestionOut | None = None


class SessionSummaryOut(BaseModel):
    id: UUID
    question_count: int
    correct_count: int
    accuracy: float | None
    avg_time_seconds: float | None


class MockOut(BaseModel):
    id: UUID
    title: str
    mock_type: str
    total_questions: int
    duration_minutes: int
    total_marks: int
    negative_marking: float


class MockAttemptOut(BaseModel):
    id: UUID
    mock_test_id: UUID
    status: str
    questions: list[QuestionOut]
    duration_minutes: int
    started_at: datetime


class MockAnswerIn(BaseModel):
    question_id: UUID
    selected_option_id: UUID | None = None
    time_taken_seconds: int | None = Field(default=None, ge=0)


class MockSubmitIn(BaseModel):
    answers: list[MockAnswerIn]
    time_used_seconds: int | None = Field(default=None, ge=0)


class MockResultOut(BaseModel):
    id: UUID
    score: int
    max_score: int
    accuracy_pct: float
    correct: int
    incorrect: int
    unattempted: int
    subject_breakdown: dict
    status: str


def _question_out(q: Question, preemptive_hint: str | None = None) -> QuestionOut:
    return QuestionOut(
        id=q.id,
        q_type=q.q_type.value,
        difficulty=q.difficulty.value,
        bloom_level=q.bloom_level,
        stem=q.stem,
        passage=q.passage,
        options=[OptionOut(id=o.id, label=o.label, text=o.text) for o in q.options],
        estimated_seconds=q.estimated_seconds,
        concept_id=q.concept_id,
        preemptive_hint=preemptive_hint,
    )


async def _preemptive_hint(
    session: AsyncSession, student_id: uuid.UUID, concept_id: uuid.UUID
) -> str | None:
    """B7: if the student has a recurring misconception on this concept, surface a
    short heads-up BEFORE they answer - turning the error profile from a
    post-hoc diagnosis into proactive teaching."""
    mastery = (
        await session.execute(
            select(ConceptMastery).where(
                ConceptMastery.student_id == student_id,
                ConceptMastery.concept_id == concept_id,
            )
        )
    ).scalar_one_or_none()
    if mastery is None:
        return None
    top = mastery.top_misconception
    if not top:
        return None
    return f"Heads-up: you've slipped on '{top}' here before - watch for it."


# ----------------------------------------------------------------- practice
class PractiseChapterOut(BaseModel):
    id: UUID
    title: str
    subject: str
    # The NEET paper section (Botany/Zoology for Biology, "not_applicable"
    # elsewhere). Kept because section-wise scoring needs it — but the UI groups
    # by NCERT unit, which every subject has.
    branch: str
    ncert_class: str
    chapter_number: int | None
    unit_number: int | None
    unit_title: str | None
    weightage_marks: int | None
    question_count: int
    attempted: int
    accuracy: float | None


@router.get("/practice/chapters", response_model=list[PractiseChapterOut])
async def list_practice_chapters(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[PractiseChapterOut]:
    """Every chapter with a practisable question count and this student's record.

    The count is the honest one — it applies the same `approved` and not-deleted
    filter the question picker uses, so a chapter that shows 118 has 118 the
    session can actually serve. Reporting a chapter the picker would then find
    empty is how "Start" turns into "No questions available for this selection".
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id

    counts = dict(
        (
            await session.execute(
                select(Concept.chapter_id, func.count(Question.id))
                .join(Question, Question.concept_id == Concept.id)
                .where(
                    Concept.deleted_at.is_(None),
                    Question.status == QuestionStatus.approved,
                    Question.deleted_at.is_(None),
                )
                .group_by(Concept.chapter_id)
            )
        ).all()
    )

    # This student's history per chapter, so the picker can show where they
    # stand rather than 32 identical rows.
    history = {
        chapter_id: (int(n or 0), int(correct or 0))
        for chapter_id, n, correct in (
            await session.execute(
                select(
                    Concept.chapter_id,
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                )
                .select_from(Attempt)
                .join(Question, Question.id == Attempt.question_id)
                .join(Concept, Concept.id == Question.concept_id)
                .where(Attempt.student_id == student_id)
                .group_by(Concept.chapter_id)
            )
        ).all()
    }

    # Ordered the way the syllabus is read: subject, then Class 11 before Class
    # 12, then by unit, then by chapter number. The client can group without
    # re-sorting, and any subject added later lands in the right place for free.
    rows = (
        await session.execute(
            select(Chapter, Subject)
            .join(Subject, Subject.id == Chapter.subject_id)
            .where(Chapter.deleted_at.is_(None))
            .order_by(
                Subject.name,
                Chapter.ncert_class,
                Chapter.unit_number,
                Chapter.chapter_number,
            )
        )
    ).all()

    out = []
    for chapter, subject in rows:
        attempted, correct = history.get(chapter.id, (0, 0))
        out.append(
            PractiseChapterOut(
                id=chapter.id,
                title=chapter.title,
                subject=subject.name.value,
                branch=subject.branch.value,
                ncert_class=chapter.ncert_class.value,
                chapter_number=chapter.chapter_number,
                unit_number=chapter.unit_number,
                unit_title=chapter.unit_title,
                weightage_marks=chapter.neet_weightage_marks,
                question_count=int(counts.get(chapter.id, 0)),
                attempted=attempted,
                accuracy=round(correct / attempted, 4) if attempted else None,
            )
        )
    return out


@router.post("/practice/sessions", response_model=SessionOut, status_code=201)
async def start_session(
    body: StartSessionIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> SessionOut:
    assert principal.student_profile is not None
    await _enforce_practice_cap(principal, session, settings)
    practice = PracticeSession(
        student_id=principal.student_profile.id,
        mode=SessionMode(body.mode),
        subject_id=body.subject_id,
        chapter_id=body.chapter_id,
        concept_id=body.concept_id,
    )
    session.add(practice)
    await session.flush()
    service = AssessmentService(session)
    student_id = principal.student_profile.id
    question = await service.next_question(practice, student_id)
    hint = (
        await _preemptive_hint(session, student_id, question.concept_id)
        if question
        else None
    )
    return SessionOut(
        id=practice.id,
        mode=practice.mode.value,
        status=practice.status.value,
        question_count=practice.question_count,
        correct_count=practice.correct_count,
        question=_question_out(question, hint) if question else None,
    )


@router.post("/practice/sessions/{session_id}/attempts", response_model=EvaluationOut)
async def submit_attempt(
    session_id: UUID,
    body: SubmitAttemptIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> EvaluationOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    practice = await _owned_session(session_id, student_id, session)
    if practice.status != SessionStatus.in_progress:
        raise DomainRuleError("Session is not in progress", code="session_closed")

    service = AssessmentService(session)
    attempt, evaluation, question, _ = await service.evaluate_attempt(
        student_id=student_id,
        question_id=body.question_id,
        practice_session_id=practice.id,
        selected_option_id=body.selected_option_id,
        time_taken_seconds=body.time_taken_seconds,
        self_confidence=body.self_confidence,
    )
    practice.question_count += 1
    if evaluation.is_correct:
        practice.correct_count += 1
    await session.flush()

    correct_option = next((o for o in question.options if o.is_correct), None)
    next_q = await service.next_question(practice, student_id)
    next_hint = (
        await _preemptive_hint(session, student_id, next_q.concept_id) if next_q else None
    )
    return EvaluationOut(
        attempt_id=attempt.id,
        is_correct=evaluation.is_correct,
        error_category=evaluation.error_category,
        is_likely_guess=evaluation.is_likely_guess,
        misconception=await service.misconception_name(evaluation.misconception_id),
        feedback=evaluation.feedback_text or "",
        correct_option_id=correct_option.id if correct_option else None,
        next_question=_question_out(next_q, next_hint) if next_q else None,
    )


@router.post("/practice/sessions/{session_id}/complete", response_model=SessionSummaryOut)
async def complete_session(
    session_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> SessionSummaryOut:
    assert principal.student_profile is not None
    practice = await _owned_session(session_id, principal.student_profile.id, session)
    await AssessmentService(session).complete_session(practice)
    avg_time = (
        await session.execute(
            select(func.avg(Attempt.time_taken_seconds)).where(
                Attempt.practice_session_id == practice.id
            )
        )
    ).scalar_one()
    return SessionSummaryOut(
        id=practice.id,
        question_count=practice.question_count,
        correct_count=practice.correct_count,
        accuracy=(
            round(practice.correct_count / practice.question_count, 4)
            if practice.question_count
            else None
        ),
        avg_time_seconds=round(float(avg_time), 2) if avg_time is not None else None,
    )


# -------------------------------------------------------------- free recall
class FreeRecallIn(BaseModel):
    concept_id: UUID
    answer: str = Field(min_length=1, max_length=4000)


class FreeRecallOut(BaseModel):
    concept_id: UUID
    coverage: float
    quality: int
    recalled: list[str]
    missed: list[str]
    misconceptions: list[str]
    feedback: str
    citations: list[dict]
    next_revision_at: date
    mastery_score: float


@router.post("/practice/free-recall", response_model=FreeRecallOut)
async def grade_free_recall(
    body: FreeRecallIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
    container: Container = Depends(get_container),
) -> FreeRecallOut:
    """Free-recall practice (panel A2): the student writes everything they know
    about a concept from memory; the grounded grader scores coverage against NCERT
    and the result feeds the spaced-repetition model like any recall attempt.

    Free recall forces effortful retrieval (not mere recognition), which both
    teaches and diagnoses more strongly than MCQs - a deliberate-practice lever no
    generic chatbot schedules against the student's own model.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id

    concept = await session.get(Concept, body.concept_id)
    if concept is None or concept.deleted_at is not None:
        raise NotFoundError("Concept not found", code="concept_not_found")

    grade = await container.ai.grade_free_recall(
        session, concept_id=str(body.concept_id), student_answer=body.answer
    )

    # Route the recall quality through the same SM-2 spaced-repetition update the
    # revision engine uses, so free recall reschedules the concept correctly.
    model = LearningModelService(session)
    schedule = await model.review_concept(
        student_id=student_id, concept_id=body.concept_id, quality=grade.quality
    )
    await model.touch_streak(student_id)

    return FreeRecallOut(
        concept_id=body.concept_id,
        coverage=grade.coverage,
        quality=grade.quality,
        recalled=grade.recalled,
        missed=grade.missed,
        misconceptions=grade.misconceptions,
        feedback=grade.feedback,
        citations=[
            {"title": c.title, "source_type": c.source_type, "snippet": c.snippet}
            for c in grade.citations
        ],
        next_revision_at=schedule.next_revision_at,
        mastery_score=float(schedule.mastery_score),
    )


# ---------------------------------------------------------- onboarding diagnostic
class DiagnosticStartIn(BaseModel):
    subject_id: UUID | None = None
    question_count: int = Field(default=8, ge=3, le=20)


class DiagnosticStartOut(BaseModel):
    session_id: UUID
    questions: list[QuestionOut]


class DiagnosticResultOut(BaseModel):
    session_id: UUID
    answered: int
    correct: int
    seeded_concepts: int
    weak_concepts: list[str]
    message: str


@router.post("/practice/diagnostic/start", response_model=DiagnosticStartOut, status_code=201)
async def start_diagnostic(
    body: DiagnosticStartIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> DiagnosticStartOut:
    """Day-one adaptive placement test (panel B5). Samples breadth across the
    syllabus so the student model, first plan and score estimate start warm."""
    assert principal.student_profile is not None
    practice = PracticeSession(
        student_id=principal.student_profile.id,
        mode=SessionMode.adaptive,
        subject_id=body.subject_id,
    )
    session.add(practice)
    await session.flush()

    service = AssessmentService(session)
    questions = await service.diagnostic_questions(
        subject_id=body.subject_id, limit=body.question_count
    )
    return DiagnosticStartOut(
        session_id=practice.id,
        questions=[_question_out(q) for q in questions],
    )


@router.post("/practice/diagnostic/{session_id}/submit", response_model=DiagnosticResultOut)
async def submit_diagnostic(
    session_id: UUID,
    body: MockSubmitIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> DiagnosticResultOut:
    """Grade the diagnostic, seed per-concept mastery, and mark onboarding done."""
    assert principal.student_profile is not None
    student = principal.student_profile
    practice = await _owned_session(session_id, student.id, session)

    service = AssessmentService(session)
    correct = 0
    seeded: set[uuid.UUID] = set()
    for answer in body.answers:
        _, evaluation, question, _ = await service.evaluate_attempt(
            student_id=student.id,
            question_id=answer.question_id,
            practice_session_id=practice.id,
            selected_option_id=answer.selected_option_id,
            time_taken_seconds=answer.time_taken_seconds,
        )
        seeded.add(question.concept_id)
        if evaluation.is_correct:
            correct += 1
    practice.question_count = len(body.answers)
    practice.correct_count = correct
    await service.complete_session(practice)

    # Seeding the model IS the point of onboarding; flip the flag so the app stops
    # cold-starting plans/predictions for this student.
    student.onboarding_completed = True
    await session.flush()

    weak = (
        await session.execute(
            select(Concept.title)
            .join(ConceptMastery, ConceptMastery.concept_id == Concept.id)
            .where(
                ConceptMastery.student_id == student.id,
                ConceptMastery.is_weak.is_(True),
            )
            .order_by(ConceptMastery.mastery_score)
            .limit(5)
        )
    ).scalars().all()

    return DiagnosticResultOut(
        session_id=practice.id,
        answered=len(body.answers),
        correct=correct,
        seeded_concepts=len(seeded),
        weak_concepts=list(weak),
        message=(
            "Your starting profile is set. Your plan and score estimate now reflect "
            "these results - we'll sharpen them with every session."
        ),
    )


# -------------------------------------------------------------------- mocks
@router.get("/mocks", response_model=list[MockOut])
async def list_mocks(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[MockOut]:
    rows = (await session.execute(select(MockTest).order_by(MockTest.created_at))).scalars().all()
    return [
        MockOut(
            id=m.id,
            title=m.title,
            mock_type=m.mock_type.value,
            total_questions=m.total_questions,
            duration_minutes=m.duration_minutes,
            total_marks=m.total_marks,
            negative_marking=float(m.negative_marking),
        )
        for m in rows
    ]


@router.post("/mocks/{mock_id}/start", response_model=MockAttemptOut, status_code=201)
async def start_mock(
    mock_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> MockAttemptOut:
    assert principal.student_profile is not None
    mock = (
        await session.execute(
            select(MockTest)
            .where(MockTest.id == mock_id)
            .options(selectinload(MockTest.questions))
        )
    ).scalar_one_or_none()
    if mock is None:
        raise NotFoundError("Mock test not found", code="mock_not_found")
    attempt = MockTestAttempt(mock_test_id=mock.id, student_id=principal.student_profile.id)
    session.add(attempt)
    await session.flush()

    question_ids = [mq.question_id for mq in mock.questions]
    questions = (
        await session.execute(
            select(Question)
            .where(Question.id.in_(question_ids))
            .options(selectinload(Question.options))
        )
    ).scalars().all()
    by_id = {q.id: q for q in questions}
    ordered = [by_id[qid] for qid in question_ids if qid in by_id]
    return MockAttemptOut(
        id=attempt.id,
        mock_test_id=mock.id,
        status=attempt.status.value,
        questions=[_question_out(q) for q in ordered],
        duration_minutes=mock.duration_minutes,
        started_at=attempt.started_at,
    )


@router.post("/mock-attempts/{attempt_id}/submit", response_model=MockResultOut)
async def submit_mock(
    attempt_id: UUID,
    body: MockSubmitIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> MockResultOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    mock_attempt = await session.get(MockTestAttempt, attempt_id)
    if mock_attempt is None or mock_attempt.student_id != student_id:
        raise NotFoundError("Mock attempt not found", code="mock_attempt_not_found")
    if mock_attempt.status != MockAttemptStatus.in_progress:
        raise DomainRuleError("Mock already submitted", code="mock_closed")

    mock = (
        await session.execute(
            select(MockTest)
            .where(MockTest.id == mock_attempt.mock_test_id)
            .options(selectinload(MockTest.questions))
        )
    ).scalar_one_or_none()
    assert mock is not None
    marks_by_question = {mq.question_id: mq.marks for mq in mock.questions}

    service = AssessmentService(session)
    score = 0
    correct = incorrect = 0
    per_subject: dict[str, dict] = {}

    answered_ids = set()
    for answer in body.answers:
        if answer.question_id not in marks_by_question:
            continue
        answered_ids.add(answer.question_id)
        _, evaluation, question, _ = await service.evaluate_attempt(
            student_id=student_id,
            question_id=answer.question_id,
            mock_attempt_id=mock_attempt.id,
            selected_option_id=answer.selected_option_id,
            time_taken_seconds=answer.time_taken_seconds,
        )
        marks = marks_by_question[answer.question_id]
        subject_name = (
            await session.execute(
                select(Subject.name)
                .join(Chapter, Chapter.subject_id == Subject.id)
                .join(Concept, Concept.chapter_id == Chapter.id)
                .where(Concept.id == question.concept_id)
            )
        ).scalar_one()
        bucket = per_subject.setdefault(
            subject_name.value, {"correct": 0, "incorrect": 0, "unattempted": 0, "score": 0}
        )
        if answer.selected_option_id is None:
            bucket["unattempted"] += 1
        elif evaluation.is_correct:
            correct += 1
            score += marks
            bucket["correct"] += 1
            bucket["score"] += marks
        else:
            incorrect += 1
            score -= int(float(mock.negative_marking))
            bucket["incorrect"] += 1
            bucket["score"] -= int(float(mock.negative_marking))

    skipped_answers = sum(
        1
        for a in body.answers
        if a.selected_option_id is None and a.question_id in marks_by_question
    )
    unattempted = len(marks_by_question) - len(answered_ids) + skipped_answers
    attempted_count = correct + incorrect

    mock_attempt.status = MockAttemptStatus.evaluated
    mock_attempt.score = score
    mock_attempt.accuracy_pct = (
        round(100 * correct / attempted_count, 2) if attempted_count else 0.0
    )
    mock_attempt.time_used_seconds = body.time_used_seconds
    mock_attempt.subject_breakdown = per_subject
    mock_attempt.submitted_at = datetime.now(timezone.utc)
    await session.flush()

    return MockResultOut(
        id=mock_attempt.id,
        score=score,
        max_score=mock.total_marks,
        accuracy_pct=float(mock_attempt.accuracy_pct),
        correct=correct,
        incorrect=incorrect,
        unattempted=unattempted,
        subject_breakdown=per_subject,
        status=mock_attempt.status.value,
    )


@router.get("/mock-attempts", response_model=list[MockResultOut])
async def list_mock_attempts(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[MockResultOut]:
    assert principal.student_profile is not None
    rows = (
        await session.execute(
            select(MockTestAttempt, MockTest)
            .join(MockTest, MockTest.id == MockTestAttempt.mock_test_id)
            .where(
                MockTestAttempt.student_id == principal.student_profile.id,
                MockTestAttempt.status == MockAttemptStatus.evaluated,
            )
            .order_by(MockTestAttempt.started_at.desc())
        )
    ).all()
    out = []
    for attempt, mock in rows:
        breakdown = attempt.subject_breakdown or {}
        correct = sum(b.get("correct", 0) for b in breakdown.values())
        incorrect = sum(b.get("incorrect", 0) for b in breakdown.values())
        out.append(
            MockResultOut(
                id=attempt.id,
                score=attempt.score or 0,
                max_score=mock.total_marks,
                accuracy_pct=float(attempt.accuracy_pct or 0),
                correct=correct,
                incorrect=incorrect,
                unattempted=mock.total_questions - correct - incorrect,
                subject_breakdown=breakdown,
                status=attempt.status.value,
            )
        )
    return out


# -------------------------------------------------------------------- utils
async def _owned_session(
    session_id: UUID, student_id: uuid.UUID, session: AsyncSession
) -> PracticeSession:
    practice = await session.get(PracticeSession, session_id)
    if practice is None or practice.student_id != student_id:
        raise NotFoundError("Practice session not found", code="session_not_found")
    return practice


async def _enforce_practice_cap(
    principal: CurrentUser, session: AsyncSession, settings: Settings
) -> None:
    """Freemium metering: free tier gets a daily practice-question cap."""
    if principal.user.tier != PlanTier.free:
        return
    assert principal.student_profile is not None
    day_start = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    count = (
        await session.execute(
            select(func.count(Attempt.id)).where(
                Attempt.student_id == principal.student_profile.id,
                Attempt.created_at >= day_start,
                Attempt.practice_session_id.is_not(None),
            )
        )
    ).scalar_one()
    if count >= settings.free_practice_questions_per_day:
        raise RateLimitError(
            f"Free plan allows {settings.free_practice_questions_per_day} practice questions "
            "per day. Upgrade to Plus for unlimited practice.",
            code="practice_cap_reached",
        )
