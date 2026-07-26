"""CBT exam-engine HTTP routes.

Shape of the contract, and why:

  GET  /exam/patterns              the blueprint is public config, not a secret
  POST /exam/mocks/{id}/start      opens an attempt, stamps the server deadline
  GET  /exam/attempts/active       resume after a crash, refresh or dead battery
  GET  /exam/attempts/{id}         the paper + saved state + authoritative clock
  POST /exam/attempts/{id}/sync    batched interactions -> server state + events
  POST /exam/attempts/{id}/submit  grades from server state; carries no answers
  GET  /exam/attempts/{id}/report  the behavioural diagnosis
  GET  /exam/reports               recent CBT reports for trend views

The submit endpoint deliberately accepts no answers. Everything the student did
is already on the server, which is what makes a refresh survivable and a
tampered client pointless.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    CbtReport,
    ExamPattern,
    MockAttemptStatus,
    MockTest,
    MockTestAttempt,
)
from app.modules.assessment.cbt_report import CbtReportBuilder
from app.modules.assessment.cbt_service import CbtService, SyncAction, navigation_for
from app.shared.deps import CurrentUser, get_current_student, get_session

router = APIRouter(prefix="/exam", tags=["exam-cbt"])


# ------------------------------------------------------------------ schemas
class SectionOut(BaseModel):
    key: str
    label: str
    subject: str | None = None
    question_count: int | None = None


class PatternOut(BaseModel):
    id: UUID
    code: str
    version: int
    label: str
    mode: str
    duration_minutes: int
    total_questions: int
    total_marks: int
    marks_correct: int
    marks_incorrect: int
    sections: list[SectionOut]
    navigation: dict
    is_provisional: bool
    is_default: bool
    source_note: str | None


class OptionOut(BaseModel):
    id: UUID
    label: str
    text: str


class ExamQuestionOut(BaseModel):
    id: UUID
    display_order: int
    section_key: str | None
    q_type: str
    stem: str
    passage: str | None
    options: list[OptionOut]


class AnswerStateOut(BaseModel):
    question_id: UUID
    display_order: int
    section_key: str | None
    selected_option_id: UUID | None
    palette_state: str
    visit_count: int
    change_count: int


class AttemptOut(BaseModel):
    id: UUID
    mock_test_id: UUID
    title: str
    status: str
    pattern: PatternOut | None
    navigation: dict
    questions: list[ExamQuestionOut]
    state: list[AnswerStateOut]
    remaining_seconds: int
    duration_minutes: int
    server_now: datetime
    resumed: bool


class StartExamIn(BaseModel):
    pattern_code: str | None = None
    # Viewport/device the attempt runs on. "CBT realism" is only a claim we can
    # make if we know the student practised at exam-centre screen size.
    client_meta: dict[str, Any] | None = None


class SyncActionIn(BaseModel):
    event_type: str = Field(max_length=40)
    question_id: UUID | None = None
    option_id: UUID | None = None
    section_key: str | None = Field(default=None, max_length=40)
    client_elapsed_ms: int | None = Field(default=None, ge=0)
    dwell_ms: int | None = Field(default=None, ge=0)
    payload: dict[str, Any] | None = None


class SyncIn(BaseModel):
    actions: list[SyncActionIn] = Field(default_factory=list, max_length=500)


class SyncOut(BaseModel):
    remaining_seconds: int
    server_now: datetime
    status: str
    auto_submitted: bool = False


class ResultOut(BaseModel):
    id: UUID
    score: int
    max_score: int
    accuracy_pct: float
    correct: int
    incorrect: int
    unattempted: int
    subject_breakdown: dict
    status: str
    auto_submitted: bool = False


class FindingOut(BaseModel):
    code: str
    severity: str
    title: str
    detail: str
    drill: str


class ReportOut(BaseModel):
    mock_attempt_id: UUID
    generated_at: datetime
    changes_total: int
    changed_right_to_wrong: int
    changed_wrong_to_right: int
    changed_wrong_to_wrong: int
    marks_delta_from_changes: int
    avg_seconds_per_question: float | None
    seconds_on_unanswered: int
    avg_seconds_to_abandon: float | None
    slowest_questions: list
    marked_total: int
    marked_revisited: int
    marked_left_unanswered: int
    thrashed_questions: int
    fatigue_blocks: list
    section_pacing: list
    focus_losses: int
    palette_jumps: int
    findings: list[FindingOut]
    score: int | None = None
    max_score: int | None = None
    title: str | None = None


def _pattern_out(pattern: ExamPattern | None) -> PatternOut | None:
    if pattern is None:
        return None
    return PatternOut(
        id=pattern.id,
        code=pattern.code,
        version=pattern.version,
        label=pattern.label,
        mode=pattern.mode.value,
        duration_minutes=pattern.duration_minutes,
        total_questions=pattern.total_questions,
        total_marks=pattern.total_marks,
        marks_correct=pattern.marks_correct,
        marks_incorrect=pattern.marks_incorrect,
        sections=[SectionOut(**s) for s in (pattern.sections or [])],
        navigation=navigation_for(pattern),
        is_provisional=pattern.is_provisional,
        is_default=pattern.is_default,
        source_note=pattern.source_note,
    )


def _report_out(report: CbtReport, *, attempt: MockTestAttempt, title: str | None) -> ReportOut:
    return ReportOut(
        mock_attempt_id=report.mock_attempt_id,
        generated_at=report.generated_at,
        changes_total=report.changes_total,
        changed_right_to_wrong=report.changed_right_to_wrong,
        changed_wrong_to_right=report.changed_wrong_to_right,
        changed_wrong_to_wrong=report.changed_wrong_to_wrong,
        marks_delta_from_changes=report.marks_delta_from_changes,
        avg_seconds_per_question=(
            float(report.avg_seconds_per_question)
            if report.avg_seconds_per_question is not None
            else None
        ),
        seconds_on_unanswered=report.seconds_on_unanswered,
        avg_seconds_to_abandon=(
            float(report.avg_seconds_to_abandon)
            if report.avg_seconds_to_abandon is not None
            else None
        ),
        slowest_questions=report.slowest_questions or [],
        marked_total=report.marked_total,
        marked_revisited=report.marked_revisited,
        marked_left_unanswered=report.marked_left_unanswered,
        thrashed_questions=report.thrashed_questions,
        fatigue_blocks=report.fatigue_blocks or [],
        section_pacing=report.section_pacing or [],
        focus_losses=report.focus_losses,
        palette_jumps=report.palette_jumps,
        findings=[FindingOut(**f) for f in (report.findings or [])],
        score=attempt.score,
        max_score=None,
        title=title,
    )


# ----------------------------------------------------------------- patterns
@router.get("/patterns", response_model=list[PatternOut])
async def list_patterns(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[PatternOut]:
    """The blueprints the simulator can deliver.

    Exposed rather than hard-coded so the UI can show students exactly what
    pattern they are training against — including that the 2027 CBT pattern is
    provisional until NTA publishes the notification.
    """
    patterns = await CbtService(session).list_patterns()
    return [p for p in (_pattern_out(x) for x in patterns) if p is not None]


# -------------------------------------------------------------------- start
@router.post("/mocks/{mock_id}/start", response_model=AttemptOut, status_code=201)
async def start_exam(
    mock_id: UUID,
    body: StartExamIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AttemptOut:
    assert principal.student_profile is not None
    service = CbtService(session)
    attempt, mock, pattern, questions = await service.start(
        student_id=principal.student_profile.id,
        mock_id=mock_id,
        pattern_code=body.pattern_code,
        client_meta=body.client_meta,
    )
    return await _attempt_payload(
        session, service, attempt, mock, pattern, questions, resumed=False
    )


# ------------------------------------------------------------------- resume
@router.get("/attempts/active", response_model=AttemptOut | None)
async def active_attempt(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AttemptOut | None:
    """Resume point. A mock that loses ninety minutes of work to a closed laptop
    destroys trust permanently, so the client asks for this on every load."""
    assert principal.student_profile is not None
    service = CbtService(session)
    attempt = await service.active_attempt(principal.student_profile.id)
    if attempt is None:
        return None
    if await service.expire_if_due(attempt, principal.student_profile.id):
        await CbtReportBuilder(session).build(attempt)
        return None
    return await _load_attempt(session, service, attempt, resumed=True)


@router.get("/attempts/{attempt_id}", response_model=AttemptOut)
async def get_attempt(
    attempt_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AttemptOut:
    assert principal.student_profile is not None
    service = CbtService(session)
    attempt = await service.owned_attempt(attempt_id, principal.student_profile.id)
    return await _load_attempt(session, service, attempt, resumed=True)


# --------------------------------------------------------------------- sync
@router.post("/attempts/{attempt_id}/sync", response_model=SyncOut)
async def sync_attempt(
    attempt_id: UUID,
    body: SyncIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> SyncOut:
    """Persist a batch of interactions and return the authoritative clock.

    Batched on purpose: a round trip per click is unusable on the connections
    our students actually have, and the event stream has to survive a bad
    network to be worth recording at all.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    service = CbtService(session)
    attempt = await service.owned_attempt(attempt_id, student_id)

    if attempt.status != MockAttemptStatus.in_progress:
        return SyncOut(
            remaining_seconds=0,
            server_now=datetime.now(timezone.utc),
            status=attempt.status.value,
        )

    actions = [
        SyncAction(
            event_type=a.event_type,
            question_id=a.question_id,
            option_id=a.option_id,
            section_key=a.section_key,
            client_elapsed_ms=a.client_elapsed_ms,
            dwell_ms=a.dwell_ms,
            payload=a.payload,
        )
        for a in body.actions
    ]
    remaining = await service.sync(attempt=attempt, student_id=student_id, actions=actions)

    # The clock is the server's: if it ran out while the client was still
    # counting, the attempt grades itself right here.
    if remaining <= 0:
        await service.submit(attempt=attempt, student_id=student_id, reason="time_expired")
        await CbtReportBuilder(session).build(attempt)
        return SyncOut(
            remaining_seconds=0,
            server_now=datetime.now(timezone.utc),
            status=attempt.status.value,
            auto_submitted=True,
        )

    return SyncOut(
        remaining_seconds=remaining,
        server_now=datetime.now(timezone.utc),
        status=attempt.status.value,
    )


# ------------------------------------------------------------------- submit
@router.post("/attempts/{attempt_id}/submit", response_model=ResultOut)
async def submit_exam(
    attempt_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ResultOut:
    """Grade from server-side state. Idempotent — a double click, a retried
    request or auto-submit racing the student all return the same result."""
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    service = CbtService(session)
    attempt = await service.owned_attempt(attempt_id, student_id)
    result = await service.submit(attempt=attempt, student_id=student_id)
    await CbtReportBuilder(session).build(attempt)
    return ResultOut(**result)


# ------------------------------------------------------------------- report
@router.get("/attempts/{attempt_id}/report", response_model=ReportOut)
async def get_report(
    attempt_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ReportOut:
    assert principal.student_profile is not None
    service = CbtService(session)
    attempt = await service.owned_attempt(attempt_id, principal.student_profile.id)
    if attempt.status == MockAttemptStatus.in_progress:
        raise DomainRuleError(
            "The exam is still in progress — submit it to see your report.",
            code="exam_in_progress",
        )
    report = await CbtReportBuilder(session).build(attempt)
    mock = await session.get(MockTest, attempt.mock_test_id)
    return _report_out(report, attempt=attempt, title=mock.title if mock else None)


@router.get("/reports", response_model=list[ReportOut])
async def list_reports(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[ReportOut]:
    """Recent CBT diagnoses — the trend view. Exam technique should improve
    across attempts, and that is only visible side by side."""
    assert principal.student_profile is not None
    rows = (
        await session.execute(
            select(CbtReport, MockTestAttempt, MockTest)
            .join(MockTestAttempt, MockTestAttempt.id == CbtReport.mock_attempt_id)
            .join(MockTest, MockTest.id == MockTestAttempt.mock_test_id)
            .where(CbtReport.student_id == principal.student_profile.id)
            .order_by(CbtReport.generated_at.desc())
            .limit(20)
        )
    ).all()
    return [
        _report_out(report, attempt=attempt, title=mock.title)
        for report, attempt, mock in rows
    ]


# -------------------------------------------------------------------- utils
async def _load_attempt(
    session: AsyncSession,
    service: CbtService,
    attempt: MockTestAttempt,
    *,
    resumed: bool,
) -> AttemptOut:
    mock = await session.get(MockTest, attempt.mock_test_id)
    if mock is None:
        raise NotFoundError("Mock test not found", code="mock_not_found")
    pattern = (
        await session.get(ExamPattern, attempt.exam_pattern_id)
        if attempt.exam_pattern_id
        else None
    )
    questions = await service.questions_for(attempt)
    return await _attempt_payload(
        session, service, attempt, mock, pattern, questions, resumed=resumed
    )


async def _attempt_payload(
    session: AsyncSession,
    service: CbtService,
    attempt: MockTestAttempt,
    mock: MockTest,
    pattern: ExamPattern | None,
    questions: list,
    *,
    resumed: bool,
) -> AttemptOut:
    states = await service.answer_states(attempt.id)
    section_by_question = {s.question_id: s.section_key for s in states}
    order_by_question = {s.question_id: s.display_order for s in states}

    return AttemptOut(
        id=attempt.id,
        mock_test_id=mock.id,
        title=mock.title,
        status=attempt.status.value,
        pattern=_pattern_out(pattern),
        navigation=navigation_for(pattern),
        questions=[
            ExamQuestionOut(
                id=q.id,
                display_order=order_by_question.get(q.id, i + 1),
                section_key=section_by_question.get(q.id),
                q_type=q.q_type.value,
                stem=q.stem,
                passage=q.passage,
                options=[OptionOut(id=o.id, label=o.label, text=o.text) for o in q.options],
            )
            for i, q in enumerate(questions)
        ],
        state=[
            AnswerStateOut(
                question_id=s.question_id,
                display_order=s.display_order,
                section_key=s.section_key,
                selected_option_id=s.selected_option_id,
                palette_state=s.palette_state.value,
                visit_count=s.visit_count,
                change_count=s.change_count,
            )
            for s in states
        ],
        remaining_seconds=service.remaining_seconds(attempt),
        duration_minutes=(
            pattern.duration_minutes if pattern else mock.duration_minutes
        ),
        server_now=datetime.now(timezone.utc),
        resumed=resumed,
    )
