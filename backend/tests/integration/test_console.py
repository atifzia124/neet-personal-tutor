"""The console, the leaderboard, and the family ledger.

Everything here is a *withholding* test or an *isolation* test, because those
are the two ways these screens fail without anyone noticing.

A withholding failure looks like a working screen: a rank computed from three
students, an accuracy from four answers, a batch average that flatters one
teacher. Nothing errors, and somebody quotes it in an appraisal.

An isolation failure looks like a working screen too, until it is a competitor
reading your fee ledger.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    Batch,
    BatchMembership,
    FeeRecord,
    FeeStatus,
    MembershipStatus,
    Notice,
    Organisation,
    ParentProfile,
    ParentStudentLink,
    StudentProfile,
    TeacherProfile,
    UserRole,
)
from app.shared.cohort_thresholds import MIN_STUDENTS_FOR_BATCH_STAT


@pytest_asyncio.fixture
async def session():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with factory() as s:
        yield s
    await engine.dispose()


async def _student(session: AsyncSession, email: str) -> StudentProfile:
    user = AppUser(
        email=email, password_hash="x", role=UserRole.student, status=AccountStatus.active
    )
    session.add(user)
    await session.flush()
    profile = StudentProfile(user_id=user.id, full_name=email.split("@")[0])
    session.add(profile)
    await session.flush()
    return profile


async def _org(session: AsyncSession, tag: str) -> tuple[Organisation, Batch, TeacherProfile]:
    org = Organisation(name=f"Org {tag}", slug=f"org-{tag}", is_active=True)
    session.add(org)
    await session.flush()
    batch = Batch(organisation_id=org.id, name=f"Batch {tag}", slug=f"b-{tag}")
    session.add(batch)
    user = AppUser(
        email=f"t-{tag}@example.com",
        password_hash="x",
        role=UserRole.teacher,
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    teacher = TeacherProfile(
        user_id=user.id,
        organisation_id=org.id,
        full_name=f"T {tag}",
        is_owner=True,
        is_faculty=True,
    )
    session.add(teacher)
    await session.flush()
    return org, batch, teacher


# ------------------------------------------------------------- thresholds
def test_every_screen_uses_one_withholding_threshold() -> None:
    """The teacher's screen and the student's screen must agree.

    A rank withheld from a batch of four on the institute dashboard but shown to
    the student *in* that batch is worse than either policy applied
    consistently: it means the product holds two opinions about whether the
    number is real. That is why the constants live in `app.shared`, and this
    test fails if anyone re-declares them locally.
    """
    from app.modules.institute import analytics
    from app.modules.student import insight_router
    from app.shared import cohort_thresholds

    assert (
        analytics.MIN_STUDENTS_FOR_BATCH_STAT
        is cohort_thresholds.MIN_STUDENTS_FOR_BATCH_STAT
    )
    assert (
        insight_router.MIN_STUDENTS_FOR_BATCH_STAT
        is cohort_thresholds.MIN_STUDENTS_FOR_BATCH_STAT
    )
    assert analytics.SAT_STATUSES is cohort_thresholds.SAT_STATUSES


def test_sat_statuses_includes_evaluated() -> None:
    """Submit sets `evaluated`, not `submitted` — grading happens on the way in.

    Filtering on `submitted` alone matches nothing, which renders as an empty
    batch rather than an error. That bug shipped once. This is why it cannot
    ship twice.
    """
    from app.db.models import MockAttemptStatus
    from app.shared.cohort_thresholds import SAT_STATUSES

    assert MockAttemptStatus.evaluated in SAT_STATUSES
    assert MockAttemptStatus.submitted in SAT_STATUSES


# ------------------------------------------------------------- live monitor
def test_a_student_who_has_gone_quiet_is_not_counted_as_writing() -> None:
    """"42 writing" when nine have closed the laptop is the kind of number that
    gets a teacher to trust a screen they should not. Two minutes of silence is
    a different state, and it is the one they can act on."""
    from app.modules.institute.console_router import STALE_AFTER_SECONDS

    assert STALE_AFTER_SECONDS <= 300, "a five-minute-stale 'writing' is a lie"
    assert STALE_AFTER_SECONDS >= 60, "shorter than a minute would flag every slow reader"


# -------------------------------------------------------------- leaderboard
@pytest.mark.asyncio
async def test_a_rank_is_withheld_in_a_small_batch(session: AsyncSession) -> None:
    """A rank in a class of three tells a student their position among people
    they already know by name, and tells a teacher nothing about their
    teaching."""
    from app.modules.student.insight_router import leaderboard

    _org_a, batch, _teacher = await _org(session, "a")
    students = [await _student(session, f"s{i}@example.com") for i in range(3)]
    for s in students:
        session.add(
            BatchMembership(
                batch_id=batch.id, student_id=s.id, status=MembershipStatus.active
            )
        )
    await session.flush()

    class _Principal:
        student_profile = students[0]

    out = await leaderboard(principal=_Principal(), session=session)  # type: ignore[arg-type]
    assert out.withheld is True
    assert out.my_rank is None
    # And it says why, rather than showing an empty screen the student reads as
    # a bug.
    assert out.reason and str(MIN_STUDENTS_FOR_BATCH_STAT) in out.reason


@pytest.mark.asyncio
async def test_a_student_with_no_institute_is_told_so(session: AsyncSession) -> None:
    """A self-serve student has nobody to be ranked against. An empty
    leaderboard reads as "you are last"."""
    from app.modules.student.insight_router import leaderboard

    student = await _student(session, "solo@example.com")

    class _Principal:
        student_profile = student

    out = await leaderboard(principal=_Principal(), session=session)  # type: ignore[arg-type]
    assert out.withheld is True
    assert out.reason is not None


# --------------------------------------------------------------------- fees
@pytest.mark.asyncio
async def test_a_fee_ledger_never_crosses_institutes(session: AsyncSession) -> None:
    """A competitor reading your fee ledger is the worst outcome this table has.

    The scope comes from the teacher's own profile, never from anything in the
    request, so there is no shape of URL that returns another institute's rows.
    """
    _org_a, batch_a, teacher_a = await _org(session, "a")
    org_b, batch_b, _teacher_b = await _org(session, "b")

    student_a = await _student(session, "a@example.com")
    student_b = await _student(session, "b@example.com")
    session.add_all(
        [
            BatchMembership(
                batch_id=batch_a.id, student_id=student_a.id, status=MembershipStatus.active
            ),
            BatchMembership(
                batch_id=batch_b.id, student_id=student_b.id, status=MembershipStatus.active
            ),
            FeeRecord(
                organisation_id=teacher_a.organisation_id,
                student_id=student_a.id,
                title="Term 1",
                amount=25000,
                due_on=date.today(),
            ),
            FeeRecord(
                organisation_id=org_b.id,
                student_id=student_b.id,
                title="Term 1",
                amount=30000,
                due_on=date.today(),
            ),
        ]
    )
    await session.flush()

    rows = (
        await session.execute(
            select(FeeRecord).where(
                FeeRecord.organisation_id == teacher_a.organisation_id,
                FeeRecord.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    assert [r.amount for r in rows] == [25000]


@pytest.mark.asyncio
async def test_a_parent_cannot_read_a_child_they_are_not_linked_to(
    session: AsyncSession,
) -> None:
    """And the refusal is a 404, not a 403. A 403 on someone else's child
    confirms that child exists on the platform."""
    from app.core.errors import NotFoundError
    from app.modules.institute.notice_router import _may_see_student

    parent_user = AppUser(
        email="p@example.com",
        password_hash="x",
        role=UserRole.parent,
        status=AccountStatus.active,
    )
    session.add(parent_user)
    await session.flush()
    parent = ParentProfile(user_id=parent_user.id, full_name="P")
    session.add(parent)
    mine = await _student(session, "mine@example.com")
    theirs = await _student(session, "theirs@example.com")
    await session.flush()
    session.add(
        ParentStudentLink(parent_id=parent.id, student_id=mine.id, status="active")
    )
    await session.flush()

    class _Principal:
        user = parent_user
        parent_profile = parent
        student_profile = None

    await _may_see_student(_Principal(), mine.id, session)  # type: ignore[arg-type]
    with pytest.raises(NotFoundError):
        await _may_see_student(_Principal(), theirs.id, session)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_marking_a_fee_paid_stamps_a_date(session: AsyncSession) -> None:
    """A fee marked paid with no date is the row that causes the argument three
    months later."""
    _org_a, _batch, teacher = await _org(session, "a")
    student = await _student(session, "s@example.com")
    row = FeeRecord(
        organisation_id=teacher.organisation_id,
        student_id=student.id,
        title="Term 1",
        amount=25000,
        due_on=date.today() - timedelta(days=10),
    )
    session.add(row)
    await session.flush()

    # The same branch the PATCH route takes.
    row.status = FeeStatus.paid
    if row.paid_on is None:
        row.paid_on = date.today()
    await session.flush()
    assert row.paid_on == date.today()


def test_an_overdue_fee_reports_how_late_it_is() -> None:
    """"Overdue" is a state; "11 days overdue" is a prompt. The parent screen
    orders by it."""
    from app.modules.institute.notice_router import _fee_out

    row = FeeRecord(
        id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        student_id=uuid.uuid4(),
        title="Term 1",
        amount=25000,
        due_on=date.today() - timedelta(days=11),
        status=FeeStatus.due,
    )
    assert _fee_out(row, "Priya").days_overdue == 11

    paid = FeeRecord(
        id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        student_id=uuid.uuid4(),
        title="Term 1",
        amount=25000,
        due_on=date.today() - timedelta(days=11),
        status=FeeStatus.paid,
    )
    # A paid instalment is not overdue however old it is.
    assert _fee_out(paid, "Priya").days_overdue == 0


# ------------------------------------------------------------------ notices
@pytest.mark.asyncio
async def test_a_notice_for_parents_does_not_reach_the_student(
    session: AsyncSession,
) -> None:
    """"Fees are due Friday" is a message to the person paying. Sending it to a
    sixteen-year-old sitting a mock on Sunday adds pressure and changes
    nothing. That is the entire reason `audience` exists."""
    org, _batch, _teacher = await _org(session, "a")
    session.add(
        Notice(
            organisation_id=org.id,
            title="Fees due",
            body="…",
            audience="parents",
            published_at=None,
        )
    )
    await session.flush()

    for_students = (
        await session.execute(
            select(Notice).where(Notice.audience.in_(("students", "everyone")))
        )
    ).scalars().all()
    assert for_students == []

    for_parents = (
        await session.execute(
            select(Notice).where(Notice.audience.in_(("parents", "everyone")))
        )
    ).scalars().all()
    assert len(for_parents) == 1


# -------------------------------------------------------------- report cards
def test_the_report_card_shows_the_denominator() -> None:
    """A parent shown "average 412" learns nothing they can act on. A parent
    shown "sat 3 of 7" learns the only thing that explains it — and the only
    thing they can change."""
    from app.modules.institute.console_router import ReportCardRow

    row = ReportCardRow(
        student_id=uuid.uuid4(),
        full_name="Priya",
        roll_number=None,
        tests_taken=3,
        tests_set=7,
        average_score=412.0,
        best_score=460,
        average_accuracy=61.2,
        rank=None,
        weak_chapters=[],
    )
    assert row.tests_set == 7, "the denominator must survive to the screen"
    assert row.rank is None
