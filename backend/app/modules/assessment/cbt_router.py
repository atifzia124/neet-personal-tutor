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
  GET  /exam/papers                the paper catalogue, derived from the syllabus
  POST /exam/papers/{key}/build    draw a fresh paper; retakes are new questions
  POST /exam/papers/custom         a paper over exactly the chapters chosen
  POST /exam/papers/targeted       a paper aimed at where marks are being lost
  GET  /exam/scheduled             published test series, with window state
  POST /exam/scheduled/{id}/start  sit one — the window is checked server-side

The submit endpoint deliberately accepts no answers. Everything the student did
is already on the server, which is what makes a refresh survivable and a
tampered client pointless.
"""

from __future__ import annotations

import uuid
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
    Chapter,
    ExamPattern,
    MockAttemptStatus,
    MockTest,
    MockTestAttempt,
)
from app.modules.assessment.cbt_report import CbtReportBuilder
from app.modules.assessment.cbt_service import CbtService, SyncAction, navigation_for
from app.modules.assessment.paper_catalogue import PaperCatalogue, allocate
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.guess_audit import guess_audit
from app.shared.marks_at_risk import chapter_risk
from app.shared.paper_builder import ChapterDraw, available_by_chapter, build_paper
from app.shared.scheduled_tests import ScheduledTestService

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


class PaperOut(BaseModel):
    key: str
    kind: str  # "full" | "unit" | "chapter"
    title: str
    subtitle: str
    question_count: int
    duration_minutes: int
    available: int
    buildable: bool
    ncert_class: str | None
    unit_number: int | None


class BuiltPaperOut(BaseModel):
    mock_test_id: UUID
    title: str
    total_questions: int
    duration_minutes: int


class CustomPaperIn(BaseModel):
    chapter_ids: list[UUID] = Field(min_length=1, max_length=40)
    question_count: int = Field(default=30, ge=5, le=180)
    duration_minutes: int | None = Field(default=None, ge=5, le=360)
    title: str | None = Field(default=None, max_length=200)


class TargetedPaperIn(BaseModel):
    question_count: int = Field(default=30, ge=5, le=180)


def _paper_salt(student_id: uuid.UUID, key: str) -> str:
    """Fresh questions on every build.

    Salting on the moment as well as the student is what makes a retake a new
    paper. A stable salt would re-serve the same 45 questions and turn the
    second sitting into a test of memory rather than of biology.
    """
    return f"{student_id}:{key}:{datetime.now(timezone.utc).timestamp()}"


class ScheduledTestOut(BaseModel):
    id: UUID
    title: str
    description: str | None
    opens_at: datetime
    closes_at: datetime
    duration_minutes: int
    total_questions: int | None
    # "upcoming" | "live" | "closed" — decided by the server, never the browser.
    state: str
    # This student's standing, so the card can say "sat it" rather than making
    # them press Start to find out.
    attempt_id: UUID | None
    attempt_status: str | None
    score: int | None
    sat_count: int


def _scheduled_out(row: dict) -> ScheduledTestOut:
    test, window, attempt = row["test"], row["window"], row["attempt"]
    return ScheduledTestOut(
        id=test.id,
        title=test.title,
        description=test.description,
        opens_at=window.opens_at,
        closes_at=window.closes_at,
        duration_minutes=test.duration_minutes,
        total_questions=(test.blueprint or {}).get("total_questions"),
        state=window.state,
        attempt_id=attempt.id if attempt else None,
        attempt_status=attempt.status.value if attempt else None,
        score=attempt.score if attempt else None,
        sat_count=row["sat_count"],
    )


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
    # Derived at read time from the attempt's own evaluations, so it needs no
    # column and cannot drift from the scoring rules.
    guess_audit: dict | None = None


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


@router.post(
    "/scheduled/{scheduled_test_id}/start", response_model=AttemptOut, status_code=201
)
async def start_scheduled_exam(
    scheduled_test_id: UUID,
    body: StartExamIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AttemptOut:
    """Sit a scheduled test.

    Separate from the self-serve start because the rules differ: the window is
    checked here, and it is checked on the server. A UI that hides a closed test
    is a courtesy; this is the part that makes "everyone sat it in the same
    window" true.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    scheduled = ScheduledTestService(session)
    test = await scheduled.assert_startable(scheduled_test_id, student_id)
    if test.mock_test_id is None:  # pragma: no cover - publish always sets it
        raise DomainRuleError("This test has no paper yet.", code="test_has_no_paper")

    service = CbtService(session)
    attempt, mock, pattern, questions = await service.start(
        student_id=student_id,
        mock_id=test.mock_test_id,
        pattern_code=body.pattern_code,
        client_meta=body.client_meta,
        scheduled_test=test,
    )
    return await _attempt_payload(
        session, service, attempt, mock, pattern, questions, resumed=False
    )


@router.get("/papers", response_model=list[PaperOut])
async def list_papers(
    _: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[PaperOut]:
    """Everything a student can sit, derived from the syllabus.

    `available` is computed with the same filter the draw uses, so a paper shown
    as buildable can always be built — the shortfall is surfaced here instead of
    after the student presses Start.
    """
    templates = await PaperCatalogue(session).templates()
    return [
        PaperOut(
            key=t.key,
            kind=t.kind,
            title=t.title,
            subtitle=t.subtitle,
            question_count=t.question_count,
            duration_minutes=t.duration_minutes,
            available=t.available,
            buildable=t.is_buildable,
            ncert_class=t.ncert_class,
            unit_number=t.unit_number,
        )
        for t in templates
    ]


@router.post("/papers/{key}/build", response_model=BuiltPaperOut, status_code=201)
async def build_catalogue_paper(
    key: str,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> BuiltPaperOut:
    """Draw a fresh paper from the bank and hand back its id to start.

    Built per request rather than seeded, and salted per student and moment, so
    retaking a unit test is a new paper rather than a memory test of the last
    one.
    """
    assert principal.student_profile is not None
    template = await PaperCatalogue(session).get(key)
    if template is None:
        raise NotFoundError("Paper not found", code="paper_not_found")

    mock = await build_paper(
        session,
        title=template.title,
        draws=template.draws,
        salt=_paper_salt(principal.student_profile.id, key),
        duration_minutes=template.duration_minutes,
        allow_shortfall=True,
    )
    await session.commit()
    return BuiltPaperOut(
        mock_test_id=mock.id,
        title=mock.title,
        total_questions=mock.total_questions,
        duration_minutes=mock.duration_minutes,
    )


@router.post("/papers/custom", response_model=BuiltPaperOut, status_code=201)
async def build_custom_paper(
    body: CustomPaperIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> BuiltPaperOut:
    """A paper over exactly the chapters the student chose.

    Questions are spread across the chosen chapters by NEET weightage, not
    evenly — picking Ecology and The Living World together should not give them
    equal airtime when NEET does not.
    """
    assert principal.student_profile is not None
    caps = await available_by_chapter(session)
    rows = (
        await session.execute(
            select(Chapter).where(
                Chapter.id.in_(body.chapter_ids), Chapter.deleted_at.is_(None)
            )
        )
    ).scalars().all()
    if not rows:
        raise NotFoundError("No such chapters", code="chapters_not_found")

    weights = {c.id: (c.neet_weightage_marks or 4) for c in rows}
    alloc = allocate(weights, body.question_count, caps)
    if not alloc:
        raise DomainRuleError(
            "Those chapters have no questions yet.", code="empty_paper"
        )

    mock = await build_paper(
        session,
        title=body.title or f"Custom paper · {len(rows)} chapters",
        draws=[ChapterDraw(cid, n) for cid, n in alloc.items()],
        salt=_paper_salt(principal.student_profile.id, "custom"),
        duration_minutes=body.duration_minutes or sum(alloc.values()),
        allow_shortfall=True,
    )
    await session.commit()
    return BuiltPaperOut(
        mock_test_id=mock.id,
        title=mock.title,
        total_questions=mock.total_questions,
        duration_minutes=mock.duration_minutes,
    )


@router.post("/papers/targeted", response_model=BuiltPaperOut, status_code=201)
async def build_targeted_paper(
    body: TargetedPaperIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> BuiltPaperOut:
    """A paper aimed at where this student is losing the most marks.

    Chapters are ranked by marks at risk — NEET weightage multiplied by how much
    of it the student is currently getting wrong — rather than by raw accuracy.
    A 60% in a 4-mark chapter is not the problem an 85% in a 20-mark chapter is,
    and a test built on accuracy alone would keep sending them to the former.

    A student with no history yet gets the heaviest chapters instead, which is
    the right place to start when nothing is known.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id

    ranked = await chapter_risk(session, student_id)
    chapter_ids = [uuid.UUID(r["chapter_id"]) for r in ranked[:8]]

    if not chapter_ids:
        chapter_ids = list(
            (
                await session.execute(
                    select(Chapter.id)
                    .where(Chapter.deleted_at.is_(None))
                    .order_by(Chapter.neet_weightage_marks.desc().nullslast())
                    .limit(8)
                )
            ).scalars().all()
        )
    rows = (
        await session.execute(select(Chapter).where(Chapter.id.in_(chapter_ids)))
    ).scalars().all()

    caps = await available_by_chapter(session)
    weights = {c.id: (c.neet_weightage_marks or 4) for c in rows}
    alloc = allocate(weights, body.question_count, caps)
    if not alloc:
        raise DomainRuleError("No questions available yet.", code="empty_paper")

    mock = await build_paper(
        session,
        title="Weak areas — targeted paper",
        draws=[ChapterDraw(cid, n) for cid, n in alloc.items()],
        salt=_paper_salt(student_id, "targeted"),
        duration_minutes=sum(alloc.values()),
        allow_shortfall=True,
    )
    await session.commit()
    return BuiltPaperOut(
        mock_test_id=mock.id,
        title=mock.title,
        total_questions=mock.total_questions,
        duration_minutes=mock.duration_minutes,
    )


@router.get("/scheduled", response_model=list[ScheduledTestOut])
async def list_scheduled_tests(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[ScheduledTestOut]:
    """Every published test with its window state and this student's standing.

    Closed tests stay in the list. A student who missed one should see that it
    happened rather than find a gap, and one who sat it needs the way back to
    their report.
    """
    assert principal.student_profile is not None
    rows = await ScheduledTestService(session).list_for_student(principal.student_profile.id)
    return [_scheduled_out(r) for r in rows]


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
    out = _report_out(report, attempt=attempt, title=mock.title if mock else None)
    out.guess_audit = await guess_audit(
        session, principal.student_profile.id, mock_attempt_id=attempt.id
    )
    return out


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
