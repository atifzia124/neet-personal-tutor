"""CBT exam engine — end-to-end guards against a real (SQLite) database.

The properties tested here are the ones that separate a simulator from a mock
screen, and every one of them is a promise made to a student sitting a
three-hour paper:

  * the clock belongs to the server, and running out grades the paper
  * answers survive a crash because they were never only in the browser
  * the submit endpoint cannot be talked into a different score
  * submitting twice does not grade twice
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.errors import ConflictError
from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    AttemptAnswerState,
    BioBranch,
    Chapter,
    Concept,
    Difficulty,
    ExamMode,
    ExamPattern,
    MockAttemptStatus,
    MockTest,
    MockTestQuestion,
    MockType,
    NcertClass,
    NeetSubject,
    PaletteState,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    StudentProfile,
    Subject,
    UserRole,
)
from app.modules.assessment.cbt_report import CbtReportBuilder
from app.modules.assessment.cbt_service import CbtService, SyncAction

QUESTION_COUNT = 6


@pytest_asyncio.fixture
async def session():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with factory() as s:
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def world(session: AsyncSession):  # type: ignore[no-untyped-def]
    """A minimal but realistic paper: one subject, one chapter, six questions."""
    user = AppUser(
        email=f"student-{uuid.uuid4().hex[:8]}@test.local",
        password_hash="x",
        role=UserRole.student,
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    student = StudentProfile(user_id=user.id, full_name="Test Student")
    session.add(student)

    subject = Subject(name=NeetSubject.biology, branch=BioBranch.botany, display_order=1)
    session.add(subject)
    await session.flush()
    chapter = Chapter(
        subject_id=subject.id, ncert_class=NcertClass.class_12, title="Cell", slug="cell"
    )
    session.add(chapter)
    await session.flush()
    concept = Concept(chapter_id=chapter.id, title="Cell theory", slug="cell-theory")
    session.add(concept)
    await session.flush()

    pattern = ExamPattern(
        code="test_cbt",
        version=1,
        label="Test CBT",
        mode=ExamMode.cbt,
        duration_minutes=60,
        total_questions=QUESTION_COUNT,
        total_marks=QUESTION_COUNT * 4,
        marks_correct=4,
        marks_incorrect=-1,
        sections=[
            {
                "key": "botany",
                "label": "Botany",
                "subject": "biology",
                "question_count": QUESTION_COUNT,
            }
        ],
        navigation={},
        is_provisional=True,
        is_default=True,
        is_active=True,
    )
    session.add(pattern)

    mock = MockTest(
        title="Test paper",
        mock_type=MockType.custom,
        total_questions=QUESTION_COUNT,
        duration_minutes=60,
        total_marks=QUESTION_COUNT * 4,
        negative_marking=1,
    )
    session.add(mock)
    await session.flush()

    questions: list[Question] = []
    for i in range(QUESTION_COUNT):
        question = Question(
            concept_id=concept.id,
            q_type=QuestionType.mcq_single,
            origin=QuestionOrigin.curated,
            status=QuestionStatus.approved,
            difficulty=Difficulty.medium,
            stem=f"Question {i + 1}?",
            correct_explanation="Because.",
            estimated_seconds=60,
        )
        session.add(question)
        await session.flush()
        for j, label in enumerate(["A", "B", "C", "D"]):
            session.add(
                QuestionOption(
                    question_id=question.id,
                    label=label,
                    text=f"Option {label}",
                    is_correct=(j == 0),  # option A is always correct
                    display_order=j,
                )
            )
        session.add(
            MockTestQuestion(
                mock_test_id=mock.id, question_id=question.id, display_order=i, marks=4
            )
        )
        questions.append(question)
    await session.flush()

    return {"student_id": student.id, "mock": mock, "pattern": pattern, "questions": questions}


async def _options(session: AsyncSession, question: Question) -> list[QuestionOption]:
    await session.refresh(question, ["options"])
    return sorted(question.options, key=lambda o: o.display_order)


# ------------------------------------------------------------------ start
@pytest.mark.asyncio
async def test_start_stamps_a_server_deadline_and_materialises_state(session, world) -> None:
    service = CbtService(session)
    attempt, _, pattern, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code="test_cbt",
        client_meta={"viewport": "1366x768"},
    )

    assert attempt.deadline_at is not None
    assert 3540 <= service.remaining_seconds(attempt) <= 3600
    assert pattern is not None and pattern.code == "test_cbt"
    assert len(questions) == QUESTION_COUNT

    states = await service.answer_states(attempt.id)
    assert len(states) == QUESTION_COUNT
    assert [s.display_order for s in states] == list(range(1, QUESTION_COUNT + 1))
    assert all(s.palette_state is PaletteState.not_visited for s in states)
    # Subject-tagged sections must claim their own questions.
    assert all(s.section_key == "botany" for s in states)


@pytest.mark.asyncio
async def test_a_second_concurrent_exam_is_refused(session, world) -> None:
    """Two live clocks is never what the student meant."""
    service = CbtService(session)
    await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    with pytest.raises(ConflictError):
        await service.start(
            student_id=world["student_id"],
            mock_id=world["mock"].id,
            pattern_code=None,
            client_meta=None,
        )


# ------------------------------------------------------------------- sync
@pytest.mark.asyncio
async def test_sync_persists_answers_so_a_crash_loses_nothing(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    opts = await _options(session, questions[0])

    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(event_type="question_viewed", question_id=questions[0].id),
            SyncAction(
                event_type="answer_saved", question_id=questions[0].id, option_id=opts[0].id
            ),
        ],
    )

    states = {s.question_id: s for s in await service.answer_states(attempt.id)}
    saved = states[questions[0].id]
    assert saved.selected_option_id == opts[0].id
    assert saved.first_option_id == opts[0].id
    assert saved.palette_state is PaletteState.answered
    assert saved.visit_count == 1

    # A question that was only *viewed* stays unanswered — selecting is not saving.
    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[SyncAction(event_type="question_viewed", question_id=questions[1].id)],
    )
    states = {s.question_id: s for s in await service.answer_states(attempt.id)}
    assert states[questions[1].id].selected_option_id is None
    assert states[questions[1].id].palette_state is PaletteState.not_answered


@pytest.mark.asyncio
async def test_answer_changes_are_counted_and_the_first_answer_is_kept(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    q0 = questions[0]
    opts = await _options(session, q0)

    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(
                event_type="answer_saved", question_id=q0.id, option_id=opts[0].id
            ),
            SyncAction(
                event_type="answer_changed", question_id=q0.id, option_id=opts[1].id
            ),
            SyncAction(
                event_type="answer_changed", question_id=q0.id, option_id=opts[2].id
            ),
        ],
    )

    state = {s.question_id: s for s in await service.answer_states(attempt.id)}[q0.id]
    assert state.first_option_id == opts[0].id  # the first instinct, kept forever
    assert state.selected_option_id == opts[2].id
    assert state.change_count == 2


@pytest.mark.asyncio
async def test_an_option_from_another_question_is_rejected(session, world) -> None:
    """The server validates every option id — a tampered client gains nothing."""
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    foreign = (await _options(session, questions[1]))[0]

    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(
            event_type="answer_saved", question_id=questions[0].id, option_id=foreign.id
        )
        ],
    )

    state = {s.question_id: s for s in await service.answer_states(attempt.id)}[questions[0].id]
    assert state.selected_option_id is None


@pytest.mark.asyncio
async def test_marking_and_clearing_move_through_the_five_palette_states(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    q = questions[0]
    opts = await _options(session, q)

    async def run(*actions: SyncAction) -> AttemptAnswerState:
        await service.sync(
            attempt=attempt, student_id=world["student_id"], actions=list(actions)
        )
        return {s.question_id: s for s in await service.answer_states(attempt.id)}[q.id]

    viewed = await run(SyncAction(event_type="question_viewed", question_id=q.id))
    assert viewed.palette_state is PaletteState.not_answered

    answered = await run(
        SyncAction(event_type="answer_saved", question_id=q.id, option_id=opts[0].id)
    )
    assert answered.palette_state is PaletteState.answered

    # Answered AND marked must stay counted as answered — a rule students get wrong.
    marked = await run(SyncAction(event_type="marked_for_review", question_id=q.id))
    assert marked.palette_state is PaletteState.answered_marked

    cleared = await run(SyncAction(event_type="answer_cleared", question_id=q.id))
    assert cleared.palette_state is PaletteState.marked

    unmarked = await run(SyncAction(event_type="unmarked", question_id=q.id))
    assert unmarked.palette_state is PaletteState.not_answered


@pytest.mark.asyncio
async def test_unknown_client_events_are_ignored_not_fatal(session, world) -> None:
    """An older or newer client must never be able to break a live exam."""
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    remaining = await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[SyncAction(event_type="teleported", question_id=questions[0].id)],
    )
    assert remaining > 0


# ----------------------------------------------------------------- submit
@pytest.mark.asyncio
async def test_submit_grades_from_server_state_not_from_the_client(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    # Two right (option A), one wrong, three untouched.
    actions = []
    for i in (0, 1):
        opts = await _options(session, questions[i])
        actions.append(
            SyncAction(
                event_type="answer_saved", question_id=questions[i].id, option_id=opts[0].id
            )
        )
    wrong = await _options(session, questions[2])
    actions.append(
        SyncAction(
            event_type="answer_saved", question_id=questions[2].id, option_id=wrong[1].id
        )
    )
    await service.sync(attempt=attempt, student_id=world["student_id"], actions=actions)

    result = await service.submit(attempt=attempt, student_id=world["student_id"])

    assert result["correct"] == 2
    assert result["incorrect"] == 1
    assert result["unattempted"] == 3
    assert result["score"] == 2 * 4 - 1  # marking comes from the pattern
    assert result["max_score"] == QUESTION_COUNT * 4
    assert attempt.status is MockAttemptStatus.evaluated


@pytest.mark.asyncio
async def test_submitting_twice_does_not_grade_twice(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    opts = await _options(session, questions[0])
    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(
                event_type="answer_saved", question_id=questions[0].id, option_id=opts[0].id
            )
        ],
    )

    first = await service.submit(attempt=attempt, student_id=world["student_id"])
    second = await service.submit(attempt=attempt, student_id=world["student_id"])

    assert first["score"] == second["score"] == 4
    assert first["correct"] == second["correct"] == 1


@pytest.mark.asyncio
async def test_an_expired_attempt_grades_itself(session, world) -> None:
    """A student who closes the laptop must not find a frozen clock waiting."""
    service = CbtService(session)
    attempt, _, _, _ = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    attempt.deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.flush()

    assert service.is_expired(attempt)
    result = await service.expire_if_due(attempt, world["student_id"])

    assert result is not None
    assert result["auto_submitted"] is True
    assert attempt.status is MockAttemptStatus.evaluated
    assert service.remaining_seconds(attempt) == 0


@pytest.mark.asyncio
async def test_writes_after_the_deadline_are_refused_but_the_sync_still_answers(
    session, world
) -> None:
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    attempt.deadline_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    await session.flush()
    opts = await _options(session, questions[0])

    remaining = await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(
                event_type="answer_saved", question_id=questions[0].id, option_id=opts[0].id
            )
        ],
    )

    assert remaining == 0
    state = {s.question_id: s for s in await service.answer_states(attempt.id)}[questions[0].id]
    assert state.selected_option_id is None  # too late to score


# ----------------------------------------------------------------- resume
@pytest.mark.asyncio
async def test_resume_returns_the_same_paper_in_the_same_order(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, original = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    resumed = await service.questions_for(attempt)
    assert [q.id for q in resumed] == [q.id for q in original]

    active = await service.active_attempt(world["student_id"])
    assert active is not None and active.id == attempt.id


# ----------------------------------------------------------------- report
@pytest.mark.asyncio
async def test_report_prices_a_costly_answer_change_end_to_end(session, world) -> None:
    """The headline CBT number, derived from real events rather than a fixture."""
    service = CbtService(session)
    attempt, _, _, questions = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    opts = await _options(session, questions[0])

    await service.sync(
        attempt=attempt,
        student_id=world["student_id"],
        actions=[
            SyncAction(event_type="question_viewed", question_id=questions[0].id),
            SyncAction(
                event_type="answer_saved",
                question_id=questions[0].id,
                option_id=opts[0].id,  # correct
                client_elapsed_ms=10_000,
            ),
            SyncAction(event_type="question_viewed", question_id=questions[0].id),
            SyncAction(
                event_type="answer_changed",
                question_id=questions[0].id,
                option_id=opts[1].id,  # talked themselves out of it
                client_elapsed_ms=400_000,
            ),
            SyncAction(event_type="focus_lost"),
            SyncAction(event_type="focus_regained"),
        ],
    )
    await service.submit(attempt=attempt, student_id=world["student_id"])
    report = await CbtReportBuilder(session).build(attempt)

    assert report.changes_total == 1
    assert report.changed_right_to_wrong == 1
    assert report.marks_delta_from_changes == -5  # +4 surrendered for -1
    assert report.focus_losses == 1
    assert any(f["code"] == "over_revision" for f in report.findings) is False  # only 1 change
    assert report.findings  # but the report is never empty


@pytest.mark.asyncio
async def test_report_is_built_once_and_reused(session, world) -> None:
    service = CbtService(session)
    attempt, _, _, _ = await service.start(
        student_id=world["student_id"],
        mock_id=world["mock"].id,
        pattern_code=None,
        client_meta=None,
    )
    await service.submit(attempt=attempt, student_id=world["student_id"])

    builder = CbtReportBuilder(session)
    first = await builder.build(attempt)
    second = await builder.build(attempt)
    assert first.id == second.id
