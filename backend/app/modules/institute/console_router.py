"""The institute console — the surface the buyer actually logs into.

  GET   /institute/dashboard                    everything, one screen
  GET   /institute/tests/{id}/live              who is sitting it right now
  GET   /institute/compare                      batch against batch
  GET   /institute/batches/{id}/report-cards    one row per student, printable
  PATCH /institute/me                           name, logo, colour

Two rules run through all of it.

**Withhold rather than caveat.** A rank from four students and an accuracy from
three answers both read as fact and are not. Every threshold here is the same
one the batch dashboard already uses, so two screens never disagree about
whether a number is knowable.

**Never leak the shape of another institute.** Every query is scoped by the
teacher's own organisation, taken from their profile rather than from anything
in the request, and a miss is a 404 rather than a 403 — a 403 confirms the thing
exists.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import (
    AttemptAnswerState,
    Batch,
    BatchMembership,
    MembershipStatus,
    MockTest,
    MockTestAttempt,
    Organisation,
    ScheduledTest,
    StudentProfile,
    TeacherProfile,
)
from app.modules.institute.analytics import BatchAnalytics
from app.shared.cohort_thresholds import MIN_STUDENTS_FOR_BATCH_STAT, SAT_STATUSES
from app.shared.deps import get_session
from app.shared.scheduled_tests import window_for
from app.shared.tenancy import assert_batch_in_org, get_current_teacher
from app.shared.timeutil import as_utc_or_none, utcnow

router = APIRouter(prefix="/institute", tags=["institute-console"])

# A student who has not pinged in this long is not sitting the paper any more —
# they have closed the laptop, lost the connection, or walked out. Shown as a
# distinct state rather than counted as active, because "42 students writing"
# when nine of them left is the kind of number that gets a teacher to trust a
# screen they should not.
STALE_AFTER_SECONDS = 120


async def _batches(session: AsyncSession, organisation_id: uuid.UUID) -> list[Batch]:
    return list(
        (
            await session.execute(
                select(Batch)
                .where(
                    Batch.organisation_id == organisation_id,
                    Batch.deleted_at.is_(None),
                )
                .order_by(Batch.name)
            )
        )
        .scalars()
        .all()
    )


# ------------------------------------------------------------------ dashboard
class DashboardBatch(BaseModel):
    id: uuid.UUID
    name: str
    students: int
    average_score: float | None
    completion_rate: float | None


class LiveTest(BaseModel):
    id: uuid.UUID
    title: str
    batch_id: uuid.UUID | None
    batch_name: str | None
    opens_at: datetime
    closes_at: datetime
    state: str
    sitting_now: int
    sat: int
    expected: int


class DashboardOut(BaseModel):
    organisation: str
    batches: list[DashboardBatch]
    students: int
    seats: int | None
    tests_this_week: int
    live_now: list[LiveTest]
    upcoming: list[LiveTest]
    # Across every batch, so an owner sees the institute rather than one class.
    weak_chapters: list[dict]
    needs_attention: list[dict]


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> DashboardOut:
    """One screen for "what is happening in my institute today".

    The old landing page was a bare list of batches, which answers a question
    nobody asks first. What a head of department opens the app to find out is
    whether a test is running, who has not turned up, and which topic is
    costing the institute the most marks this week.
    """
    org = await session.get(Organisation, teacher.organisation_id)
    batches = await _batches(session, teacher.organisation_id)
    analytics = BatchAnalytics(session)

    rows: list[DashboardBatch] = []
    counts: dict[uuid.UUID, int] = {}
    for batch in batches:
        overview = await analytics.overview(batch.id)
        counts[batch.id] = overview.students
        rows.append(
            DashboardBatch(
                id=batch.id,
                name=batch.name,
                students=overview.students,
                average_score=overview.average_score,
                completion_rate=overview.completion_rate,
            )
        )

    # A student in two batches is one student. Counting rows would flatter the
    # number, and the seat count is a commercial figure.
    distinct_students = int(
        await session.scalar(
            select(func.count(func.distinct(BatchMembership.student_id)))
            .join(Batch, Batch.id == BatchMembership.batch_id)
            .where(
                Batch.organisation_id == teacher.organisation_id,
                BatchMembership.status == MembershipStatus.active,
            )
        )
        or 0
    )

    tests = list(
        (
            await session.execute(
                select(ScheduledTest)
                .where(ScheduledTest.organisation_id == teacher.organisation_id)
                .order_by(ScheduledTest.opens_at)
            )
        )
        .scalars()
        .all()
    )
    names = {b.id: b.name for b in batches}
    now = utcnow()
    week_ago = now - timedelta(days=7)

    async def _as_live(test: ScheduledTest) -> LiveTest:
        window = window_for(test)
        sat = int(
            await session.scalar(
                select(func.count(MockTestAttempt.id)).where(
                    MockTestAttempt.scheduled_test_id == test.id,
                    MockTestAttempt.status.in_(SAT_STATUSES),
                )
            )
            or 0
        )
        sitting = int(
            await session.scalar(
                select(func.count(MockTestAttempt.id)).where(
                    MockTestAttempt.scheduled_test_id == test.id,
                    MockTestAttempt.status.notin_(SAT_STATUSES),
                )
            )
            or 0
        )
        return LiveTest(
            id=test.id,
            title=test.title,
            batch_id=test.batch_id,
            batch_name=names.get(test.batch_id) if test.batch_id else None,
            opens_at=window.opens_at,
            closes_at=window.closes_at,
            state=window.state,
            sitting_now=sitting,
            sat=sat,
            expected=counts.get(test.batch_id, 0) if test.batch_id else 0,
        )

    live = [await _as_live(t) for t in tests if window_for(t).state == "live"]
    upcoming = [await _as_live(t) for t in tests if window_for(t).state == "upcoming"][:5]
    this_week = sum(
        1 for t in tests if week_ago <= (as_utc_or_none(t.opens_at) or now) <= now
    )

    # Institute-wide weakness, taken from the largest batch that has enough
    # students to say anything. Averaging small batches together would let one
    # class of six decide what the whole institute revises on Monday.
    weak: list[dict] = []
    attention: list[dict] = []
    biggest = max(
        (b for b in batches if counts.get(b.id, 0) >= MIN_STUDENTS_FOR_BATCH_STAT),
        key=lambda b: counts.get(b.id, 0),
        default=None,
    )
    if biggest is not None:
        weak = await analytics.weak_chapters(biggest.id, limit=5)
        attention = await analytics.needs_attention(biggest.id, limit=6)

    return DashboardOut(
        organisation=org.name if org else "",
        batches=rows,
        students=distinct_students,
        seats=org.seats if org else None,
        tests_this_week=this_week,
        live_now=live,
        upcoming=upcoming,
        weak_chapters=weak,
        needs_attention=attention,
    )


# --------------------------------------------------------------- live monitor
class LiveStudent(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_number: str | None
    status: str  # "writing" | "idle" | "submitted" | "not started"
    answered: int
    total: int
    minutes_left: int | None
    last_seen_seconds: int | None


class LiveMonitorOut(BaseModel):
    test_id: uuid.UUID
    title: str
    state: str
    opens_at: datetime
    closes_at: datetime
    total_questions: int
    writing: int
    idle: int
    submitted: int
    not_started: int
    students: list[LiveStudent]


@router.get("/tests/{test_id}/live", response_model=LiveMonitorOut)
async def live_monitor(
    test_id: uuid.UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> LiveMonitorOut:
    """Who is sitting this paper, right now.

    **Deliberately not invigilation.** There is no tab-switch alarm and no
    webcam here: a teacher watching a live grid will act on it, and acting on a
    focus-loss count that has innocent explanations — a notification, a dropped
    connection, a phone call — punishes the wrong students. What this shows is
    the thing a teacher can actually act on during a test: who never started,
    and who has gone quiet.
    """
    test = await session.get(ScheduledTest, test_id)
    if test is None or test.organisation_id != teacher.organisation_id:
        raise NotFoundError("Test not found", code="scheduled_test_not_found")

    total = 0
    if test.mock_test_id:
        mock = await session.get(MockTest, test.mock_test_id)
        total = mock.total_questions if mock else 0

    roster = (
        await session.execute(
            select(StudentProfile, BatchMembership.roll_number)
            .join(BatchMembership, BatchMembership.student_id == StudentProfile.id)
            .where(
                BatchMembership.batch_id == test.batch_id,
                BatchMembership.status == MembershipStatus.active,
            )
        )
    ).all()

    attempts = {
        a.student_id: a
        for a in (
            await session.execute(
                select(MockTestAttempt).where(
                    MockTestAttempt.scheduled_test_id == test_id
                )
            )
        )
        .scalars()
        .all()
    }
    # Questions with an option actually committed to the server. Not the
    # client's idea of progress — the same saved state the grader will use, so
    # "31 of 90" on this screen is the number the student will be marked on.
    answered = dict(
        (
            await session.execute(
                select(
                    AttemptAnswerState.mock_attempt_id, func.count(AttemptAnswerState.id)
                )
                .join(
                    MockTestAttempt,
                    MockTestAttempt.id == AttemptAnswerState.mock_attempt_id,
                )
                .where(
                    MockTestAttempt.scheduled_test_id == test_id,
                    AttemptAnswerState.selected_option_id.isnot(None),
                )
                .group_by(AttemptAnswerState.mock_attempt_id)
            )
        ).all()
    )

    now = utcnow()
    students: list[LiveStudent] = []
    tally = {"writing": 0, "idle": 0, "submitted": 0, "not started": 0}

    for profile, roll in roster:
        attempt = attempts.get(profile.id)
        if attempt is None:
            state, done, left, seen = "not started", 0, None, None
        elif attempt.status in SAT_STATUSES:
            state, done, left, seen = "submitted", answered.get(attempt.id, 0), None, None
        else:
            last_seen = as_utc_or_none(attempt.last_seen_at)
            seen = int((now - last_seen).total_seconds()) if last_seen else None
            state = "writing" if seen is not None and seen <= STALE_AFTER_SECONDS else "idle"
            deadline = as_utc_or_none(attempt.deadline_at)
            left = (
                max(0, int((deadline - now).total_seconds() // 60))
                if deadline is not None
                else None
            )
            done = answered.get(attempt.id, 0)
        tally[state] += 1
        students.append(
            LiveStudent(
                student_id=profile.id,
                full_name=profile.full_name,
                roll_number=roll,
                status=state,
                answered=done,
                total=total,
                minutes_left=left,
                last_seen_seconds=seen,
            )
        )

    # Not started first, then idle: the two a teacher can still do something
    # about while the window is open.
    order = {"not started": 0, "idle": 1, "writing": 2, "submitted": 3}
    students.sort(key=lambda s: (order[s.status], s.full_name))

    window = window_for(test)
    return LiveMonitorOut(
        test_id=test.id,
        title=test.title,
        state=window.state,
        opens_at=window.opens_at,
        closes_at=window.closes_at,
        total_questions=total,
        writing=tally["writing"],
        idle=tally["idle"],
        submitted=tally["submitted"],
        not_started=tally["not started"],
        students=students,
    )


# ------------------------------------------------------------------- compare
class BatchComparison(BaseModel):
    id: uuid.UUID
    name: str
    students: int
    tests_run: int
    average_score: float | None
    average_accuracy: float | None
    completion_rate: float | None
    withheld: bool
    weak_chapters: list[dict]


@router.get("/compare", response_model=list[BatchComparison])
async def compare_batches(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[BatchComparison]:
    """Batch against batch, on the same paper wherever they sat one.

    The comparison a head of department wants is between *teachers*, and this
    screen is the closest honest approximation of it. So the withholding
    threshold matters more here than anywhere else: a batch of four with one
    strong student would otherwise appear to be the best-taught class in the
    institute, and somebody's appraisal would quote it.
    """
    analytics = BatchAnalytics(session)
    out: list[BatchComparison] = []
    for batch in await _batches(session, teacher.organisation_id):
        overview = await analytics.overview(batch.id)
        withheld = overview.students < MIN_STUDENTS_FOR_BATCH_STAT
        out.append(
            BatchComparison(
                id=batch.id,
                name=batch.name,
                students=overview.students,
                tests_run=overview.tests_run,
                average_score=None if withheld else overview.average_score,
                average_accuracy=None if withheld else overview.average_accuracy,
                completion_rate=overview.completion_rate,
                withheld=withheld,
                weak_chapters=(
                    [] if withheld else await analytics.weak_chapters(batch.id, limit=3)
                ),
            )
        )
    return out


# --------------------------------------------------------------- report cards
class ReportCardRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_number: str | None
    tests_taken: int
    tests_set: int
    average_score: float | None
    best_score: int | None
    average_accuracy: float | None
    rank: int | None
    weak_chapters: list[str]


class ReportCardsOut(BaseModel):
    batch_name: str
    students: int
    tests_set: int
    ranks_withheld: bool
    rows: list[ReportCardRow]


@router.get("/batches/{batch_id}/report-cards", response_model=ReportCardsOut)
async def report_cards(
    batch_id: uuid.UUID,
    limit: int = Query(default=200, ge=1, le=500),
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ReportCardsOut:
    """One row per student, for the sheet that goes home.

    `tests_taken` against `tests_set` is the column that earns this screen its
    place. A parent shown "average 412" learns nothing they can act on; a parent
    shown "sat 3 of 7" learns the only thing that explains it.
    """
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    batch = await session.get(Batch, batch_id)

    tests_set = int(
        await session.scalar(
            select(func.count(ScheduledTest.id)).where(ScheduledTest.batch_id == batch_id)
        )
        or 0
    )
    roster = (
        await session.execute(
            select(StudentProfile, BatchMembership.roll_number)
            .join(BatchMembership, BatchMembership.student_id == StudentProfile.id)
            .where(
                BatchMembership.batch_id == batch_id,
                BatchMembership.status == MembershipStatus.active,
            )
            .order_by(StudentProfile.full_name)
            .limit(limit)
        )
    ).all()

    stats = {
        student_id: (int(n or 0), avg, best, acc)
        for student_id, n, avg, best, acc in (
            await session.execute(
                select(
                    MockTestAttempt.student_id,
                    func.count(MockTestAttempt.id),
                    func.avg(MockTestAttempt.score),
                    func.max(MockTestAttempt.score),
                    func.avg(MockTestAttempt.accuracy_pct),
                )
                .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
                .where(
                    ScheduledTest.batch_id == batch_id,
                    MockTestAttempt.status.in_(SAT_STATUSES),
                )
                .group_by(MockTestAttempt.student_id)
            )
        ).all()
    }

    withheld = len(roster) < MIN_STUDENTS_FOR_BATCH_STAT
    ranked = sorted(
        (sid for sid, (n, avg, _, _) in stats.items() if n and avg is not None),
        key=lambda sid: float(stats[sid][1] or 0),
        reverse=True,
    )
    rank_of = {sid: i + 1 for i, sid in enumerate(ranked)}

    rows: list[ReportCardRow] = []
    for profile, roll in roster:
        taken, avg, best, acc = stats.get(profile.id, (0, None, None, None))
        rows.append(
            ReportCardRow(
                student_id=profile.id,
                full_name=profile.full_name,
                roll_number=roll,
                tests_taken=taken,
                tests_set=tests_set,
                average_score=round(float(avg), 1) if avg is not None else None,
                best_score=int(best) if best is not None else None,
                average_accuracy=round(float(acc), 1) if acc is not None else None,
                rank=None if withheld else rank_of.get(profile.id),
                weak_chapters=[],
            )
        )
    return ReportCardsOut(
        batch_name=batch.name if batch else "",
        students=len(rows),
        tests_set=tests_set,
        ranks_withheld=withheld,
        rows=rows,
    )


# ------------------------------------------------------------------ settings
class OrganisationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    logo_url: str | None = Field(default=None, max_length=2000)
    primary_colour: str | None = Field(default=None, pattern="^#[0-9a-fA-F]{6}$")


@router.patch("/me", status_code=204)
async def update_organisation(
    body: OrganisationPatch,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Institute name, logo and brand colour. Owner only.

    Seats and the contract date are deliberately *not* here. They are what the
    institute is billed on, and a customer editing their own seat count is not
    a settings screen — it is an invoice dispute waiting to happen.
    """
    if not teacher.is_owner:
        raise NotFoundError("Not found", code="not_owner")
    org = await session.get(Organisation, teacher.organisation_id)
    if org is None:
        raise NotFoundError("Institute not found", code="organisation_not_found")

    if body.logo_url is not None:
        url = body.logo_url.strip()
        # Same reasoning as the content library: a `javascript:` URL rendered
        # as a logo on every page of the app is a stored XSS.
        if url and not url.lower().startswith(("http://", "https://")):
            raise NotFoundError("Not found", code="bad_logo_url")
        org.logo_url = url or None
    if body.name is not None:
        org.name = body.name.strip()
    if body.primary_colour is not None:
        org.primary_colour = body.primary_colour
    await session.commit()
