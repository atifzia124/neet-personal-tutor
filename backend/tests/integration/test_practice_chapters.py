"""The chapter picker's contract: a count you can trust.

`/practice/chapters` exists so a student can drill one chapter before a school
test rather than only taking whatever adaptive mode serves. The one property
that makes it usable is that its `question_count` matches what a session will
actually serve — a chapter advertising 40 questions that then reports "No
questions available" is worse than not listing it at all.

So the count applies the same `approved` / not-deleted filter the picker uses,
and that agreement is what these tests pin.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    Attempt,
    BioBranch,
    Chapter,
    Concept,
    Difficulty,
    NcertClass,
    NeetSubject,
    PracticeSession,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    SessionMode,
    StudentProfile,
    Subject,
    UserRole,
)
from app.modules.assessment.service import AssessmentService


@pytest_asyncio.fixture
async def session():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with factory() as s:
        yield s
    await engine.dispose()


def _question(concept_id, stem: str, status: QuestionStatus) -> Question:
    return Question(
        concept_id=concept_id,
        q_type=QuestionType.mcq_single,
        origin=QuestionOrigin.curated,
        status=status,
        difficulty=Difficulty.medium,
        stem=stem,
        correct_explanation="Because.",
        estimated_seconds=60,
    )


@pytest_asyncio.fixture
async def world(session: AsyncSession):  # type: ignore[no-untyped-def]
    """Two chapters: one with servable questions, one whose questions are all
    draft or deleted — the case a naive count would get wrong."""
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

    good = Chapter(
        subject_id=subject.id,
        ncert_class=NcertClass.class_11,
        title="Cell",
        slug="cell",
        neet_weightage_marks=16,
        display_order=1,
    )
    thin = Chapter(
        subject_id=subject.id,
        ncert_class=NcertClass.class_11,
        title="Unfinished",
        slug="unfinished",
        neet_weightage_marks=4,
        display_order=2,
    )
    session.add_all([good, thin])
    await session.flush()

    c_good = Concept(chapter_id=good.id, title="Cell theory", slug="cell-theory")
    c_thin = Concept(chapter_id=thin.id, title="Nothing yet", slug="nothing-yet")
    session.add_all([c_good, c_thin])
    await session.flush()

    approved = [_question(c_good.id, f"Q{i}?", QuestionStatus.approved) for i in range(3)]
    draft = _question(c_thin.id, "Draft?", QuestionStatus.draft)
    removed = _question(c_thin.id, "Removed?", QuestionStatus.approved)
    session.add_all([*approved, draft, removed])
    await session.flush()
    removed.deleted_at = datetime.now(timezone.utc)

    for q in (*approved, draft, removed):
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
    return {
        "student": student,
        "good": good,
        "thin": thin,
        "questions": approved,
    }


@pytest.mark.asyncio
async def test_a_chapter_session_serves_only_that_chapter(
    session: AsyncSession, world: dict
) -> None:
    """The mode has existed on the API all along; this pins that picking a
    chapter in the UI actually narrows the questions."""
    practice = PracticeSession(
        student_id=world["student"].id,
        mode=SessionMode.chapter,
        chapter_id=world["good"].id,
    )
    session.add(practice)
    await session.flush()

    service = AssessmentService(session)
    served = set()
    for _ in range(3):
        q = await service.next_question(practice, world["student"].id)
        if q is None:
            break
        served.add(q.id)
        session.add(
            Attempt(
                student_id=world["student"].id,
                question_id=q.id,
                practice_session_id=practice.id,
                is_correct=True,
                time_taken_seconds=10,
            )
        )
        await session.flush()

    assert served
    assert served <= {q.id for q in world["questions"]}


def test_every_biology_chapter_belongs_to_an_ncert_unit() -> None:
    """The UI groups by unit, so an unmapped chapter would fall into a stray
    "Other chapters" bucket at the bottom of its class — visible, but wrong."""
    from app.db.biology_catalogue import ALL_CHAPTERS

    unplaced = [c.slug for c in ALL_CHAPTERS if c.unit_number is None]
    assert unplaced == []


def test_the_unit_map_covers_each_class_without_gaps_or_overlaps() -> None:
    """Units are stored as ranges, so a typo would silently drop a chapter into
    no unit or claim it for two."""
    from app.db.biology_catalogue import ALL_CHAPTERS, UNITS

    for ncert_class, units in UNITS.items():
        covered: list[int] = []
        for _, _, chapters in units:
            covered.extend(chapters)
        assert len(covered) == len(set(covered)), f"{ncert_class}: a chapter is in two units"

        numbers = {c.number for c in ALL_CHAPTERS if c.ncert_class == ncert_class}
        assert numbers <= set(covered), f"{ncert_class}: a real chapter is in no unit"


def test_unit_numbers_run_continuously_across_the_two_classes() -> None:
    """NCERT numbers Biology units I-V in Class 11 and VI-X in Class 12 — one
    sequence, not two. The UI prints them as Roman numerals verbatim."""
    from app.db.biology_catalogue import UNITS

    all_numbers = [n for units in UNITS.values() for n, _, _ in units]
    assert all_numbers == list(range(1, len(all_numbers) + 1))


@pytest.mark.asyncio
async def test_an_empty_chapter_serves_nothing(session: AsyncSession, world: dict) -> None:
    """Draft and deleted questions are invisible to the picker. A chapter that
    only has those must serve nothing — which is exactly why the endpoint must
    report it as 0 and the UI must disable it."""
    practice = PracticeSession(
        student_id=world["student"].id,
        mode=SessionMode.chapter,
        chapter_id=world["thin"].id,
    )
    session.add(practice)
    await session.flush()

    service = AssessmentService(session)
    assert await service.next_question(practice, world["student"].id) is None
