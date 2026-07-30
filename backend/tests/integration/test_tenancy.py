"""Institute isolation — the promise made to two customers at once.

Two coaching institutes on this platform are very likely competitors in the same
town. Everything here defends one sentence:

> A teacher may see a student only through an active membership in a batch
> belonging to their own organisation.

The tests are written adversarially rather than happy-path, because the failure
that matters is not "the roster screen is empty" — it is a teacher at one
institute reading a rival's roster by pasting an id. Every lookup therefore
returns *not found* rather than *forbidden*: a teacher must not even be able to
learn that another institute's batch exists.

The second promise is to the student: **the account is theirs.** A student who
already uses the app and is then uploaded in a roster keeps their history, and a
student removed from a batch loses nothing.
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.errors import DomainRuleError, NotFoundError
from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    Attempt,
    Batch,
    BatchMembership,
    Chapter,
    Concept,
    MembershipStatus,
    NcertClass,
    Organisation,
    ScheduledTestStatus,
    StudentProfile,
    TeacherProfile,
    UserRole,
)
from app.modules.institute.roster import import_roster, parse_roster_csv
from app.shared.tenancy import (
    assert_batch_in_org,
    assert_student_visible,
    student_ids_in,
)


@pytest_asyncio.fixture
async def session():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with factory() as s:
        yield s
    await engine.dispose()


async def _org(session: AsyncSession, name: str) -> tuple[Organisation, Batch, TeacherProfile]:
    org = Organisation(name=name, slug=name.lower().replace(" ", "-"), is_active=True)
    session.add(org)
    await session.flush()
    batch = Batch(organisation_id=org.id, name="NEET 2027", slug="neet-2027")
    session.add(batch)
    user = AppUser(
        email=f"teacher-{uuid.uuid4().hex[:6]}@test.local",
        password_hash="x",
        role=UserRole.teacher,
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    teacher = TeacherProfile(
        user_id=user.id, organisation_id=org.id, full_name=f"{name} Teacher", is_owner=True
    )
    session.add(teacher)
    await session.flush()
    return org, batch, teacher


CSV = """roll_number,full_name,email
101,Priya Sharma,priya@example.com
102,Rahul Verma,rahul@example.com
"""


@pytest_asyncio.fixture
async def two_institutes(session: AsyncSession):  # type: ignore[no-untyped-def]
    a = await _org(session, "Sunrise Academy")
    b = await _org(session, "Rival Classes")
    rows, errors = parse_roster_csv(CSV)
    await import_roster(session, a[1], rows, errors)
    await session.flush()
    return {"a": a, "b": b}


# ------------------------------------------------------------------ isolation
@pytest.mark.asyncio
async def test_an_institute_cannot_open_a_rivals_batch(
    session: AsyncSession, two_institutes: dict
) -> None:
    (_, batch_a, _), (org_b, _, _) = two_institutes["a"], two_institutes["b"]
    with pytest.raises(NotFoundError) as exc:
        await assert_batch_in_org(session, batch_a.id, org_b.id)
    # Not "forbidden": a rival must not learn that this batch exists at all.
    assert exc.value.code == "batch_not_found"


@pytest.mark.asyncio
async def test_an_institute_cannot_read_a_rivals_student(
    session: AsyncSession, two_institutes: dict
) -> None:
    org_b = two_institutes["b"][0]
    student = (await session.execute(select(StudentProfile))).scalars().first()
    assert student is not None
    with pytest.raises(NotFoundError):
        await assert_student_visible(session, student.id, org_b.id)


@pytest.mark.asyncio
async def test_the_visible_student_set_is_exactly_the_shared_batches(
    session: AsyncSession, two_institutes: dict
) -> None:
    org_a, org_b = two_institutes["a"][0], two_institutes["b"][0]
    visible_a = set((await session.execute(student_ids_in(org_a.id))).scalars().all())
    visible_b = set((await session.execute(student_ids_in(org_b.id))).scalars().all())
    assert len(visible_a) == 2
    assert visible_b == set()
    assert not (visible_a & visible_b)


@pytest.mark.asyncio
async def test_a_removed_student_disappears_from_the_institutes_view(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Removal revokes the institute's view. It does not touch the student."""
    org_a, batch_a, _ = two_institutes["a"]
    membership = (await session.execute(select(BatchMembership))).scalars().first()
    assert membership is not None
    student_id = membership.student_id

    membership.status = MembershipStatus.removed
    await session.flush()

    visible = set((await session.execute(student_ids_in(org_a.id))).scalars().all())
    assert student_id not in visible
    # The account and profile are untouched.
    assert await session.get(StudentProfile, student_id) is not None


@pytest.mark.asyncio
async def test_a_student_can_belong_to_two_institutes_at_once(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Common in this market — a school programme and an evening coaching class.
    A single organisation_id on the student would have made this impossible."""
    org_a, _, _ = two_institutes["a"]
    org_b, batch_b, _ = two_institutes["b"]
    student = (await session.execute(select(StudentProfile))).scalars().first()
    assert student is not None

    session.add(BatchMembership(batch_id=batch_b.id, student_id=student.id))
    await session.flush()

    assert student.id in set((await session.execute(student_ids_in(org_a.id))).scalars().all())
    assert student.id in set((await session.execute(student_ids_in(org_b.id))).scalars().all())


# ------------------------------------------------------------- test series
@pytest.mark.asyncio
async def test_a_students_test_list_contains_only_their_own_institutes_papers(
    session: AsyncSession, two_institutes: dict
) -> None:
    from datetime import datetime, timedelta, timezone

    from app.shared.scheduled_tests import ScheduledTestService

    org_a, batch_a, _ = two_institutes["a"]
    org_b, batch_b, _ = two_institutes["b"]
    service = ScheduledTestService(session)
    now = datetime.now(timezone.utc)

    async def schedule(title, org, batch):
        return await service.create(
            title=title,
            description=None,
            opens_at=now - timedelta(minutes=5),
            closes_at=now + timedelta(hours=3),
            duration_minutes=30,
            blueprint={"chapters": []},
            created_by_id=None,
            organisation_id=org.id if org else None,
            batch_id=batch.id if batch else None,
        )

    mine = await schedule("Sunrise Weekly Mock", org_a, batch_a)
    theirs = await schedule("Rival Weekly Mock", org_b, batch_b)
    platform = await schedule("Open National Mock", None, None)
    for t in (mine, theirs, platform):
        t.status = ScheduledTestStatus.published
    await session.flush()

    student = (
        await session.execute(
            select(StudentProfile).join(
                BatchMembership, BatchMembership.student_id == StudentProfile.id
            ).where(BatchMembership.batch_id == batch_a.id)
        )
    ).scalars().first()
    assert student is not None

    titles = {row["test"].title for row in await service.list_for_student(student.id)}
    assert titles == {"Sunrise Weekly Mock", "Open National Mock"}


@pytest.mark.asyncio
async def test_a_student_cannot_sit_a_rivals_test_by_pasting_its_id(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Filtering the list is presentation. This is the rule — and it is the one
    that stops a leaked link becoming a leaked paper."""
    from datetime import datetime, timedelta, timezone

    from app.shared.scheduled_tests import ScheduledTestService

    org_b, batch_b, _ = two_institutes["b"]
    service = ScheduledTestService(session)
    now = datetime.now(timezone.utc)
    theirs = await service.create(
        title="Rival Weekly Mock",
        description=None,
        opens_at=now - timedelta(minutes=5),
        closes_at=now + timedelta(hours=3),
        duration_minutes=30,
        blueprint={"chapters": []},
        created_by_id=None,
        organisation_id=org_b.id,
        batch_id=batch_b.id,
    )
    theirs.status = ScheduledTestStatus.published
    await session.flush()

    outsider = (
        await session.execute(
            select(StudentProfile).join(
                BatchMembership, BatchMembership.student_id == StudentProfile.id
            ).where(BatchMembership.batch_id == two_institutes["a"][1].id)
        )
    ).scalars().first()
    assert outsider is not None

    with pytest.raises(NotFoundError) as exc:
        await service.assert_startable(theirs.id, outsider.id)
    assert exc.value.code == "scheduled_test_not_found"


# ------------------------------------------------------------------ analytics
@pytest.mark.asyncio
async def test_batch_analytics_never_reaches_another_institutes_students(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Analytics is where a scoping shortcut is most tempting, because the
    joins are nicer without it. Institute B's batch is empty; if its overview
    ever reports students, the aggregate queries have escaped the batch."""
    from app.modules.institute.analytics import BatchAnalytics

    batch_a, batch_b = two_institutes["a"][1], two_institutes["b"][1]
    analytics = BatchAnalytics(session)

    a = await analytics.overview(batch_a.id)
    b = await analytics.overview(batch_b.id)
    assert a.students == 2
    assert b.students == 0
    assert await analytics.weak_chapters(batch_b.id) == []
    assert await analytics.needs_attention(batch_b.id) == []
    assert await analytics.leaderboard(batch_b.id) == []


def test_a_graded_paper_counts_as_sat() -> None:
    """The submit path sets `evaluated`, not `submitted`. Filtering on
    `submitted` alone made the whole dashboard read as an empty batch while the
    per-question numbers underneath it were correct — the worst kind of bug,
    because nothing errored."""
    from app.db.models import MockAttemptStatus
    from app.modules.institute.analytics import SAT_STATUSES

    assert MockAttemptStatus.evaluated in SAT_STATUSES
    assert MockAttemptStatus.submitted in SAT_STATUSES
    assert MockAttemptStatus.in_progress not in SAT_STATUSES
    assert MockAttemptStatus.expired not in SAT_STATUSES


@pytest.mark.asyncio
async def test_a_rank_is_withheld_until_the_cohort_is_big_enough(
    session: AsyncSession, two_institutes: dict
) -> None:
    """A rank out of two is not information — it is a way to demoralise one
    person. The list is empty rather than short."""
    from app.modules.institute.analytics import (
        MIN_STUDENTS_FOR_BATCH_STAT,
        BatchAnalytics,
    )

    batch_a = two_institutes["a"][1]
    assert MIN_STUDENTS_FOR_BATCH_STAT > 2
    assert await BatchAnalytics(session).leaderboard(batch_a.id) == []


@pytest.mark.asyncio
async def test_private_practice_is_invisible_to_the_institute(
    session: AsyncSession, two_institutes: dict
) -> None:
    """A student's own 11pm practice is theirs. Only work done inside the
    institute's scheduled tests feeds batch aggregates — which is both the
    promise made at signup and the only fair basis for comparing students."""
    from app.db.models import (
        BioBranch,
        Difficulty,
        NeetSubject,
        Question,
        QuestionOrigin,
        QuestionStatus,
        QuestionType,
        Subject,
    )
    from app.modules.institute.analytics import BatchAnalytics

    batch_a = two_institutes["a"][1]
    student = (await session.execute(select(StudentProfile))).scalars().first()
    assert student is not None

    subject = Subject(name=NeetSubject.biology, branch=BioBranch.botany, display_order=1)
    session.add(subject)
    await session.flush()
    chapter = Chapter(
        subject_id=subject.id,
        ncert_class=NcertClass.class_11,
        title="Cell",
        slug="cell-priv",
        neet_weightage_marks=16,
    )
    session.add(chapter)
    await session.flush()
    concept = Concept(chapter_id=chapter.id, title="C", slug="c-priv")
    session.add(concept)
    await session.flush()
    question = Question(
        concept_id=concept.id,
        q_type=QuestionType.mcq_single,
        origin=QuestionOrigin.curated,
        status=QuestionStatus.approved,
        difficulty=Difficulty.medium,
        stem="Private practice?",
        correct_explanation="x",
    )
    session.add(question)
    await session.flush()

    # 30 attempts with no mock_attempt_id at all — pure self-study.
    for _ in range(30):
        session.add(
            Attempt(
                student_id=student.id,
                question_id=question.id,
                is_correct=False,
                self_confidence=1,
                time_taken_seconds=5,
            )
        )
    await session.flush()

    analytics = BatchAnalytics(session)
    assert await analytics.weak_chapters(batch_a.id) == []
    # And the student is not flagged for guessing on work the institute cannot see.
    flags = await analytics.needs_attention(batch_a.id)
    guessing = [f for f in flags if any("guessing" in r for r in f["reasons"])]
    assert guessing == []


# ------------------------------------------------------------------- roster
@pytest.mark.asyncio
async def test_importing_the_same_file_twice_creates_nobody_twice(
    session: AsyncSession, two_institutes: dict
) -> None:
    """A teacher will upload the file once to try it and once "properly"."""
    batch_a = two_institutes["a"][1]
    rows, errors = parse_roster_csv(CSV)
    second = await import_roster(session, batch_a, rows, errors)

    assert second.created == []
    assert len(second.already_in_batch) == 2
    users = (await session.execute(select(AppUser).where(AppUser.role == UserRole.student)))
    assert len(users.scalars().all()) == 2


@pytest.mark.asyncio
async def test_a_re_import_never_resets_an_existing_password(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Resetting 800 passwords on a second upload would lock out a whole batch
    mid-week, and the teacher would have no way to know it had happened."""
    batch_a = two_institutes["a"][1]
    user = (
        await session.execute(select(AppUser).where(AppUser.email == "priya@example.com"))
    ).scalar_one()
    before = user.password_hash

    rows, errors = parse_roster_csv(CSV)
    await import_roster(session, batch_a, rows, errors)
    await session.refresh(user)
    assert user.password_hash == before


@pytest.mark.asyncio
async def test_an_existing_b2c_student_keeps_their_account_when_uploaded(
    session: AsyncSession, two_institutes: dict
) -> None:
    """The tenancy model, made concrete: a student who has been practising for
    months joins the batch and keeps everything."""
    batch_b = two_institutes["b"][1]
    user = AppUser(
        email="selfstudy@example.com",
        password_hash=hash_password("TheirOwnPassword1!"),
        role=UserRole.student,
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    profile = StudentProfile(user_id=user.id, full_name="Self Study")
    session.add(profile)
    await session.flush()
    original_profile_id = profile.id

    rows, errors = parse_roster_csv(
        "full_name,email\nSelf Study,selfstudy@example.com\n"
    )
    result = await import_roster(session, batch_b, rows, errors)

    assert len(result.joined) == 1
    assert result.joined[0].password is None  # nothing to hand out; not ours to reset
    assert verify_password("TheirOwnPassword1!", user.password_hash)
    # Same profile — so every attempt, card and mastery row still points at them.
    assert (
        await session.execute(
            select(StudentProfile).where(StudentProfile.user_id == user.id)
        )
    ).scalar_one().id == original_profile_id


@pytest.mark.asyncio
async def test_bad_rows_are_reported_and_the_rest_still_import(
    session: AsyncSession, two_institutes: dict
) -> None:
    """Failing a 200-row upload over three bad rows is how a teacher decides the
    software is not worth the trouble."""
    batch_b = two_institutes["b"][1]
    rows, errors = parse_roster_csv(
        "roll_number,full_name,email\n"
        "1,Good Student,good@example.com\n"
        "2,No Email,\n"
        "3,,noname@example.com\n"
        "4,Duplicate,good@example.com\n"
    )
    result = await import_roster(session, batch_b, rows, errors)
    assert result.total_ok == 1
    assert len(result.errors) == 3
    assert {e["reason"] for e in result.errors} == {
        "missing or invalid email",
        "missing name",
        "duplicate in file",
    }


def test_common_header_spellings_are_accepted() -> None:
    """Teachers export from Excel, Tally, or whatever came before. Rejecting
    "Name" instead of "full_name" is a support ticket, not a quality win."""
    rows, _ = parse_roster_csv("Roll No,Name,Email ID\n7,Asha,asha@example.com\n")
    assert rows == [{"email": "asha@example.com", "full_name": "Asha", "roll_number": "7"}]


def test_generated_passwords_avoid_characters_that_get_misread() -> None:
    """These are printed on a sheet and typed by a fifteen-year-old."""
    from app.modules.institute.roster import generate_password

    for _ in range(50):
        assert not (set(generate_password()) & set("Il1O0o"))


# ------------------------------------------------------------------- people
def test_only_an_owner_may_manage_people() -> None:
    """A faculty account writes questions and uploads material. Handing it the
    ability to add colleagues — or grant itself ownership — makes the split
    decorative."""
    from app.modules.institute.router import _require_owner

    faculty = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Faculty",
        is_owner=False,
        is_faculty=True,
    )
    with pytest.raises(DomainRuleError) as exc:
        _require_owner(faculty)
    assert exc.value.code == "not_owner"

    owner = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Owner",
        is_owner=True,
        is_faculty=False,
    )
    assert _require_owner(owner) is owner


def test_owner_and_faculty_are_independent_capabilities() -> None:
    """Not a ladder. The owner of a small institute usually teaches; a senior
    faculty member usually should not see billing."""
    from app.modules.institute.content_router import _require_faculty
    from app.modules.institute.router import _require_owner

    teaching_owner = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Both",
        is_owner=True,
        is_faculty=True,
    )
    assert _require_owner(teaching_owner) is teaching_owner
    assert _require_faculty(teaching_owner) is teaching_owner

    admin_only = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Admin",
        is_owner=True,
        is_faculty=False,
    )
    # An owner can still publish — refusing would lock out a one-person
    # institute on its first day.
    assert _require_faculty(admin_only) is admin_only
