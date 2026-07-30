"""Scheduled test series — the window is a rule, not a UI state.

A scheduled test is only worth more than self-serve practice if everyone sat the
same paper in the same window. Every test here defends one half of that:

  * the same paper — built once at publish, deterministic, never per-student
  * the same window — enforced on the server, before and after, and a late
    start gets the time that remains rather than a fresh clock

The window check is the one piece of logic in this feature that must never fail
open, so it is tested from both sides of both boundaries.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.errors import DomainRuleError
from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    BioBranch,
    Chapter,
    Concept,
    Difficulty,
    MockTestAttempt,
    MockTestQuestion,
    NcertClass,
    NeetSubject,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    ScheduledTestStatus,
    StudentProfile,
    Subject,
    UserRole,
)
from app.modules.assessment.cbt_service import CbtService
from app.shared.paper_builder import ChapterDraw, build_paper
from app.shared.scheduled_tests import (
    ScheduledTestService,
    clamp_deadline,
    window_for,
)

POOL = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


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
    user = AppUser(
        email=f"s-{uuid.uuid4().hex[:8]}@test.local",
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
        subject_id=subject.id, ncert_class=NcertClass.class_11, title="Cell", slug="cell"
    )
    session.add(chapter)
    await session.flush()
    concept = Concept(chapter_id=chapter.id, title="Cell theory", slug="cell-theory")
    session.add(concept)
    await session.flush()

    for i in range(POOL):
        q = Question(
            concept_id=concept.id,
            q_type=QuestionType.mcq_single,
            origin=QuestionOrigin.curated,
            status=QuestionStatus.approved,
            difficulty=Difficulty.medium,
            stem=f"Question {i}?",
            correct_explanation="Because.",
            estimated_seconds=60,
        )
        session.add(q)
        await session.flush()
        session.add_all(
            [
                QuestionOption(
                    question_id=q.id, label="A", text="right", is_correct=True, display_order=0
                ),
                QuestionOption(
                    question_id=q.id, label="B", text="wrong", is_correct=False, display_order=1
                ),
            ]
        )
    await session.flush()
    return {"student": student, "user": user, "chapter": chapter}


async def _make(
    session: AsyncSession,
    world: dict,
    *,
    opens_in_minutes: float,
    window_minutes: float = 240,
    duration: int = 60,
    count: int = 10,
    publish: bool = True,
):
    service = ScheduledTestService(session)
    opens = _now() + timedelta(minutes=opens_in_minutes)
    test = await service.create(
        title="Weekly Mock 1",
        description=None,
        opens_at=opens,
        closes_at=opens + timedelta(minutes=window_minutes),
        duration_minutes=duration,
        blueprint={"chapters": [{"chapter_id": str(world["chapter"].id), "count": count}]},
        created_by_id=world["user"].id,
    )
    if publish:
        test = await service.publish(test.id)
    return service, test


# ------------------------------------------------------------------ the window
@pytest.mark.asyncio
async def test_a_test_that_has_not_opened_cannot_be_started(
    session: AsyncSession, world: dict
) -> None:
    service, test = await _make(session, world, opens_in_minutes=60)
    assert window_for(test).state == "upcoming"
    with pytest.raises(DomainRuleError) as exc:
        await service.assert_startable(test.id, world["student"].id)
    assert exc.value.code == "test_not_open_yet"


@pytest.mark.asyncio
async def test_a_closed_test_cannot_be_started(session: AsyncSession, world: dict) -> None:
    """The failure mode this prevents: a student leaves the tab open through the
    closing time and presses Start. The browser has no say in it."""
    service, test = await _make(session, world, opens_in_minutes=-300, window_minutes=120)
    assert window_for(test).state == "closed"
    with pytest.raises(DomainRuleError) as exc:
        await service.assert_startable(test.id, world["student"].id)
    assert exc.value.code == "test_closed"


@pytest.mark.asyncio
async def test_a_live_test_can_be_started(session: AsyncSession, world: dict) -> None:
    service, test = await _make(session, world, opens_in_minutes=-10)
    assert window_for(test).state == "live"
    assert await service.assert_startable(test.id, world["student"].id) is not None


@pytest.mark.asyncio
async def test_an_unpublished_test_is_invisible_to_students(
    session: AsyncSession, world: dict
) -> None:
    service, test = await _make(session, world, opens_in_minutes=-10, publish=False)
    with pytest.raises(DomainRuleError) as exc:
        await service.assert_startable(test.id, world["student"].id)
    assert exc.value.code == "test_not_published"
    assert await service.list_for_student(world["student"].id) == []


@pytest.mark.asyncio
async def test_a_student_may_sit_a_test_only_once(session: AsyncSession, world: dict) -> None:
    service, test = await _make(session, world, opens_in_minutes=-10)
    session.add(
        MockTestAttempt(
            mock_test_id=test.mock_test_id,
            student_id=world["student"].id,
            scheduled_test_id=test.id,
        )
    )
    await session.flush()
    with pytest.raises(DomainRuleError) as exc:
        await service.assert_startable(test.id, world["student"].id)
    assert exc.value.code == "already_attempted"


@pytest.mark.asyncio
async def test_a_late_start_gets_the_time_that_is_left(session: AsyncSession, world: dict) -> None:
    """Starting 10 minutes before closing gives 10 minutes, not the full hour —
    the same as walking into an exam hall late. Otherwise a student could game
    the window by starting at the last moment."""
    service, test = await _make(
        session, world, opens_in_minutes=-110, window_minutes=120, duration=60
    )
    naive_deadline = _now() + timedelta(minutes=60)
    clamped = clamp_deadline(test, naive_deadline)
    assert clamped < naive_deadline
    assert clamped <= test.closes_at.replace(tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_the_sitting_uses_the_admins_duration_not_the_patterns(
    session: AsyncSession, world: dict
) -> None:
    """A pattern is the blueprint for a *full* 180-minute NEET paper. Letting it
    win here gave a 40-question scheduled sitting the full NEET clock, which is
    how this was caught."""
    service, test = await _make(
        session, world, opens_in_minutes=-5, window_minutes=180, duration=45, count=10
    )
    attempt, _, _, questions = await CbtService(session).start(
        student_id=world["student"].id,
        mock_id=test.mock_test_id,
        pattern_code=None,
        client_meta=None,
        scheduled_test=test,
    )
    assert len(questions) == 10
    minutes = (attempt.deadline_at.replace(tzinfo=timezone.utc) - _now()).total_seconds() / 60
    assert 44 <= minutes <= 45


@pytest.mark.asyncio
async def test_a_self_serve_paper_gets_its_own_clock_not_the_patterns(
    session: AsyncSession, world: dict
) -> None:
    """A pattern's duration describes a full 180-question NEET paper. Applying
    it to every mock gave a 20-question chapter test three hours — caught twice
    now, so it is pinned rather than re-reasoned about."""
    mock = await build_paper(
        session,
        title="Chapter test",
        draws=[ChapterDraw(world["chapter"].id, 20)],
        salt="fixed",
    )
    assert mock.duration_minutes == 20  # one minute per question

    attempt, _, _, questions = await CbtService(session).start(
        student_id=world["student"].id,
        mock_id=mock.id,
        pattern_code=None,
        client_meta=None,
    )
    assert len(questions) == 20
    minutes = (attempt.deadline_at.replace(tzinfo=timezone.utc) - _now()).total_seconds() / 60
    assert 19 <= minutes <= 20


@pytest.mark.asyncio
async def test_two_builds_of_the_same_paper_draw_different_questions(
    session: AsyncSession, world: dict
) -> None:
    """A retake must be a fresh paper. Re-serving the same 20 questions turns
    the second sitting into a memory test."""
    a = await build_paper(
        session, title="T", draws=[ChapterDraw(world["chapter"].id, 20)], salt="attempt-1"
    )
    b = await build_paper(
        session, title="T", draws=[ChapterDraw(world["chapter"].id, 20)], salt="attempt-2"
    )

    async def ids(mock_id):
        rows = await session.execute(
            select(MockTestQuestion.question_id).where(MockTestQuestion.mock_test_id == mock_id)
        )
        return {str(x) for x in rows.scalars().all()}

    first, second = await ids(a.id), await ids(b.id)
    assert first != second


# ------------------------------------------------------------------ the paper
@pytest.mark.asyncio
async def test_the_paper_is_built_once_and_is_the_same_for_everyone(
    session: AsyncSession, world: dict
) -> None:
    service, test = await _make(session, world, opens_in_minutes=-10, count=10)
    first = test.mock_test_id
    again = await service.publish(test.id)
    assert again.mock_test_id == first  # publishing twice does not redraw


@pytest.mark.asyncio
async def test_rebuilding_the_same_blueprint_draws_the_same_questions(
    session: AsyncSession, world: dict
) -> None:
    """Deterministic selection means an admin who rebuilds after a typo gets the
    paper they reviewed, not a new one."""
    service, test = await _make(session, world, opens_in_minutes=-10, count=10, publish=False)
    a = await service.build_paper(test)
    b = await service.build_paper(test)

    async def question_ids(mock_id) -> list[str]:
        rows = await session.execute(
            select(MockTestQuestion.question_id).where(MockTestQuestion.mock_test_id == mock_id)
        )
        return sorted(str(x) for x in rows.scalars().all())

    ids_a = await question_ids(a.id)
    assert ids_a == await question_ids(b.id)
    assert len(ids_a) == 10


@pytest.mark.asyncio
async def test_publishing_fails_loudly_when_the_bank_is_too_thin(
    session: AsyncSession, world: dict
) -> None:
    """A short paper is the kind of error nobody notices until the results look
    strange, so it must stop the publish rather than quietly produce 12 of 40."""
    service, test = await _make(session, world, opens_in_minutes=-10, count=POOL + 5, publish=False)
    with pytest.raises(DomainRuleError) as exc:
        await service.publish(test.id)
    assert exc.value.code == "insufficient_questions"
    assert "asked 35" in str(exc.value)


# ------------------------------------------------------------------ authoring
@pytest.mark.asyncio
async def test_a_window_shorter_than_the_paper_is_refused(
    session: AsyncSession, world: dict
) -> None:
    """Otherwise a student who starts on time runs out of window before running
    out of clock, and loses marks to the admin's arithmetic."""
    service = ScheduledTestService(session)
    opens = _now()
    with pytest.raises(DomainRuleError) as exc:
        await service.create(
            title="Impossible",
            description=None,
            opens_at=opens,
            closes_at=opens + timedelta(minutes=30),
            duration_minutes=180,
            blueprint={"chapters": [{"chapter_id": str(world["chapter"].id), "count": 5}]},
            created_by_id=world["user"].id,
        )
    assert exc.value.code == "window_shorter_than_paper"


@pytest.mark.asyncio
async def test_a_backwards_window_is_refused(session: AsyncSession, world: dict) -> None:
    service = ScheduledTestService(session)
    opens = _now()
    with pytest.raises(DomainRuleError) as exc:
        await service.create(
            title="Backwards",
            description=None,
            opens_at=opens,
            closes_at=opens - timedelta(hours=1),
            duration_minutes=30,
            blueprint={"chapters": [{"chapter_id": str(world["chapter"].id), "count": 5}]},
            created_by_id=world["user"].id,
        )
    assert exc.value.code == "invalid_window"


@pytest.mark.asyncio
async def test_a_cancelled_test_keeps_its_results_but_cannot_be_republished(
    session: AsyncSession, world: dict
) -> None:
    service, test = await _make(session, world, opens_in_minutes=-10)
    await service.cancel(test.id)
    assert test.status == ScheduledTestStatus.cancelled
    with pytest.raises(DomainRuleError) as exc:
        await service.publish(test.id)
    assert exc.value.code == "test_cancelled"


# -------------------------------------------------------------------- listing
@pytest.mark.asyncio
async def test_closed_tests_stay_in_the_students_list(session: AsyncSession, world: dict) -> None:
    """A student who missed one should see that it happened rather than find a
    gap where it was."""
    await _make(session, world, opens_in_minutes=-300, window_minutes=120)
    await _make(session, world, opens_in_minutes=-10)
    await _make(session, world, opens_in_minutes=600)

    rows = await ScheduledTestService(session).list_for_student(world["student"].id)
    assert [r["window"].state for r in rows] == ["closed", "live", "upcoming"]
    assert all(r["attempt"] is None for r in rows)
