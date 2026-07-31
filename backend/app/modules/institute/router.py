"""Teacher-facing routes. Every one of them is scoped to the teacher's institute.

  GET    /institute/me                  the organisation and its branding
  GET    /institute/batches             batches, with member counts
  POST   /institute/batches             create one
  GET    /institute/batches/{id}/roster who is in it
  POST   /institute/batches/{id}/import CSV in, credentials out
  DELETE /institute/batches/{id}/members/{student_id}   end a membership
  GET    /institute/batches/{id}/tests  the batch's scheduled CBT mocks
  POST   /institute/batches/{id}/tests  schedule one
  GET    /institute/batches/{id}/analytics          the cohort dashboard
  GET    /institute/batches/{id}/students/{sid}     one student's report
  GET    /institute/chapters            what a paper can be drawn from
  GET    /institute/teachers            your colleagues
  POST   /institute/teachers            invite one (owner only)
  PATCH  /institute/teachers/{id}       change capabilities (owner only)
  DELETE /institute/teachers/{id}       revoke access (owner only)

Scoping is never written inline here. Anything that reads a batch goes through
`assert_batch_in_org`, so a teacher cannot reach another institute's data by
guessing an id — see `app/shared/tenancy.py` for why that lives in one place.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError, NotFoundError
from app.core.security import hash_password
from app.db.models import (
    AccountStatus,
    AppUser,
    Attempt,
    Batch,
    BatchMembership,
    Chapter,
    MembershipStatus,
    MockTestAttempt,
    Organisation,
    ScheduledTest,
    Subject,
    TeacherProfile,
    UserRole,
)
from app.modules.institute.analytics import (
    MIN_STUDENTS_FOR_BATCH_STAT,
    SAT_STATUSES,
    BatchAnalytics,
)
from app.modules.institute.roster import (
    batch_roster,
    credentials_csv,
    generate_password,
    import_roster,
    parse_roster_csv,
)
from app.shared.deps import get_session
from app.shared.guess_audit import guess_audit
from app.shared.marks_at_risk import chapter_risk
from app.shared.paper_builder import available_by_chapter
from app.shared.readiness_band import readiness_band
from app.shared.scheduled_tests import ScheduledTestService, window_for
from app.shared.tenancy import (
    assert_batch_in_org,
    assert_student_visible,
    get_current_teacher,
)

router = APIRouter(prefix="/institute", tags=["institute"])

MAX_UPLOAD_BYTES = 2 * 1024 * 1024


# ------------------------------------------------------------------ schemas
class OrganisationOut(BaseModel):
    id: UUID
    name: str
    slug: str
    logo_url: str | None
    primary_colour: str | None
    seats: int | None
    seats_used: int
    contract_ends_on: date | None
    teacher_name: str
    is_owner: bool


class BatchOut(BaseModel):
    id: UUID
    name: str
    slug: str
    target_year: int | None
    description: str | None
    student_count: int
    is_active: bool


class CreateBatchIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    target_year: int | None = Field(default=None, ge=2026, le=2040)
    description: str | None = Field(default=None, max_length=500)


class RosterRowOut(BaseModel):
    student_id: UUID
    full_name: str
    email: str
    roll_number: str | None
    status: str
    joined_at: datetime
    last_active_date: date | None


class RosterUploadIn(BaseModel):
    # The file's text, read by the browser. `filename` is carried only so the
    # error messages can name the file the teacher chose.
    content: str = Field(min_length=1)
    filename: str | None = Field(default=None, max_length=255)


class ImportedStudentOut(BaseModel):
    email: str
    full_name: str
    roll_number: str | None
    password: str | None
    created: bool


class ImportResultOut(BaseModel):
    created: list[ImportedStudentOut]
    joined: list[ImportedStudentOut]
    already_in_batch: list[str]
    errors: list[dict]
    total_ok: int
    # Handed back inline so the teacher can save it immediately. Generated
    # passwords are shown exactly once and are not recoverable afterwards.
    credentials_csv: str


def _slugify(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")
    while "--" in out:
        out = out.replace("--", "-")
    return out[:160] or uuid.uuid4().hex[:8]


# ------------------------------------------------------------------ routes
@router.get("/me", response_model=OrganisationOut)
async def my_institute(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> OrganisationOut:
    org = await session.get(Organisation, teacher.organisation_id)
    assert org is not None  # get_current_teacher already refused a missing org

    # Distinct students, not memberships: a student in two of the institute's
    # batches occupies one seat, and billing that twice is the kind of error a
    # customer finds before you do.
    seats_used = await session.scalar(
        select(func.count(func.distinct(BatchMembership.student_id)))
        .join(Batch, Batch.id == BatchMembership.batch_id)
        .where(
            Batch.organisation_id == org.id,
            Batch.deleted_at.is_(None),
            BatchMembership.status == MembershipStatus.active,
        )
    )
    return OrganisationOut(
        id=org.id,
        name=org.name,
        slug=org.slug,
        logo_url=org.logo_url,
        primary_colour=org.primary_colour,
        seats=org.seats,
        seats_used=int(seats_used or 0),
        contract_ends_on=org.contract_ends_on,
        teacher_name=teacher.full_name,
        is_owner=teacher.is_owner,
    )


@router.get("/batches", response_model=list[BatchOut])
async def list_batches(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[BatchOut]:
    counts = dict(
        (
            await session.execute(
                select(BatchMembership.batch_id, func.count(BatchMembership.id))
                .join(Batch, Batch.id == BatchMembership.batch_id)
                .where(
                    Batch.organisation_id == teacher.organisation_id,
                    BatchMembership.status == MembershipStatus.active,
                )
                .group_by(BatchMembership.batch_id)
            )
        ).all()
    )
    batches = (
        await session.execute(
            select(Batch)
            .where(
                Batch.organisation_id == teacher.organisation_id,
                Batch.deleted_at.is_(None),
            )
            .order_by(Batch.created_at)
        )
    ).scalars().all()
    return [
        BatchOut(
            id=b.id,
            name=b.name,
            slug=b.slug,
            target_year=b.target_year,
            description=b.description,
            student_count=int(counts.get(b.id, 0)),
            is_active=b.is_active,
        )
        for b in batches
    ]


@router.post("/batches", response_model=BatchOut, status_code=201)
async def create_batch(
    body: CreateBatchIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> BatchOut:
    slug = _slugify(body.name)
    clash = (
        await session.execute(
            select(Batch).where(
                Batch.organisation_id == teacher.organisation_id, Batch.slug == slug
            )
        )
    ).scalar_one_or_none()
    if clash is not None:
        slug = f"{slug}-{uuid.uuid4().hex[:4]}"

    batch = Batch(
        organisation_id=teacher.organisation_id,
        name=body.name,
        slug=slug,
        target_year=body.target_year,
        description=body.description,
    )
    session.add(batch)
    await session.commit()
    return BatchOut(
        id=batch.id,
        name=batch.name,
        slug=batch.slug,
        target_year=batch.target_year,
        description=batch.description,
        student_count=0,
        is_active=batch.is_active,
    )


@router.get("/batches/{batch_id}/roster", response_model=list[RosterRowOut])
async def roster(
    batch_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[RosterRowOut]:
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    return [RosterRowOut(**row) for row in await batch_roster(session, batch_id)]


@router.post("/batches/{batch_id}/import", response_model=ImportResultOut)
async def import_students(
    batch_id: UUID,
    body: RosterUploadIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ImportResultOut:
    """CSV in, credentials out. Safe to run twice.

    A re-upload joins existing accounts rather than duplicating them and never
    resets a password — a teacher trying the file, then uploading it "properly",
    is the normal case, not the exception.

    The CSV arrives as **text in a JSON body**, not as a multipart upload. The
    browser still shows a normal file picker; it reads the file itself and posts
    the contents. That avoids `python-multipart`, and the reason is not
    dependency minimalism: FastAPI raises at *import* time when a route declares
    `UploadFile` without it, so one optional feature took the entire API down on
    a machine where it wasn't installed. A roster CSV is a few hundred KB of
    text, so there is nothing multipart was buying us.
    """
    batch = await assert_batch_in_org(session, batch_id, teacher.organisation_id)

    if len(body.content.encode("utf-8")) > MAX_UPLOAD_BYTES:
        raise DomainRuleError("That file is too large (2 MB limit).", code="file_too_large")

    rows, parse_errors = parse_roster_csv(body.content)
    result = await import_roster(session, batch, rows, parse_errors)
    await session.commit()

    return ImportResultOut(
        created=[ImportedStudentOut(**vars(s)) for s in result.created],
        joined=[ImportedStudentOut(**vars(s)) for s in result.joined],
        already_in_batch=result.already_in_batch,
        errors=result.errors,
        total_ok=result.total_ok,
        credentials_csv=credentials_csv(result),
    )


@router.get("/batches/{batch_id}/template.csv", response_class=PlainTextResponse)
async def roster_template(
    batch_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> str:
    """A file the teacher can fill in, so the first upload succeeds."""
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    return (
        "roll_number,full_name,email\n"
        "101,Priya Sharma,priya.sharma@example.com\n"
        "102,Rahul Verma,rahul.verma@example.com\n"
    )


@router.delete("/batches/{batch_id}/members/{student_id}", status_code=204)
async def remove_member(
    batch_id: UUID,
    student_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    """End a membership. The student keeps their account and their history.

    Marked removed rather than deleted: the student already sat this batch's
    mocks, and the institute's own historical cohort numbers should not change
    retrospectively because someone left in March.
    """
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    membership = (
        await session.execute(
            select(BatchMembership).where(
                BatchMembership.batch_id == batch_id,
                BatchMembership.student_id == student_id,
            )
        )
    ).scalar_one_or_none()
    if membership is not None:
        membership.status = MembershipStatus.removed
        membership.removed_at = datetime.now(timezone.utc)
        await session.commit()


# ---------------------------------------------------------- batch test series
class BlueprintChapterIn(BaseModel):
    chapter_id: UUID
    count: int = Field(ge=1, le=200)


class ScheduleTestIn(BaseModel):
    """A test to run for one batch, from one of three sources.

    * **chapters only** — drawn from the bank by blueprint.
    * **question_ids only** — the institute's own paper, in its own order.
    * **both** — their questions on the topics they care about, plus a draw to
      cover the rest. This is the shape most institutes actually want, and
      refusing it is how a tool loses to a Word document.
    """

    title: str = Field(min_length=3, max_length=200)
    description: str | None = None
    opens_at: datetime
    closes_at: datetime
    duration_minutes: int = Field(ge=5, le=360)
    chapters: list[BlueprintChapterIn] = Field(default_factory=list)
    question_ids: list[UUID] = Field(default_factory=list)
    publish: bool = True

    @model_validator(mode="after")
    def _has_questions(self) -> ScheduleTestIn:
        if not self.chapters and not self.question_ids:
            raise ValueError("Pick chapters to draw from, or your own questions.")
        return self


class BatchTestOut(BaseModel):
    id: UUID
    title: str
    status: str
    state: str
    opens_at: datetime
    closes_at: datetime
    duration_minutes: int
    total_questions: int | None
    sat_count: int


@router.get("/batches/{batch_id}/tests", response_model=list[BatchTestOut])
async def batch_tests(
    batch_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[BatchTestOut]:
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    tests = [
        t
        for t in await ScheduledTestService(session).list_for_admin(teacher.organisation_id)
        if t.batch_id == batch_id
    ]
    counts = dict(
        (
            await session.execute(
                select(MockTestAttempt.scheduled_test_id, func.count(MockTestAttempt.id))
                .where(MockTestAttempt.scheduled_test_id.in_([t.id for t in tests] or [None]))
                .group_by(MockTestAttempt.scheduled_test_id)
            )
        ).all()
    )
    return [
        BatchTestOut(
            id=t.id,
            title=t.title,
            status=t.status.value,
            state=window_for(t).state,
            opens_at=window_for(t).opens_at,
            closes_at=window_for(t).closes_at,
            duration_minutes=t.duration_minutes,
            total_questions=(t.blueprint or {}).get("total_questions"),
            sat_count=int(counts.get(t.id, 0)),
        )
        for t in tests
    ]


@router.post("/batches/{batch_id}/tests", response_model=BatchTestOut, status_code=201)
async def schedule_batch_test(
    batch_id: UUID,
    body: ScheduleTestIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> BatchTestOut:
    """Schedule a CBT mock for one batch.

    The paper is drawn and frozen at publish time, so every student in the batch
    sits the identical questions — which is the only thing that makes comparing
    their scores meaningful, and the whole reason an institute runs a mock on a
    fixed day rather than telling students to practise.
    """
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    service = ScheduledTestService(session)
    test = await service.create(
        title=body.title,
        description=body.description,
        opens_at=body.opens_at,
        closes_at=body.closes_at,
        duration_minutes=body.duration_minutes,
        blueprint={
            "chapters": [
                {"chapter_id": str(c.chapter_id), "count": c.count} for c in body.chapters
            ],
            "question_ids": [str(q) for q in body.question_ids],
            "total_questions": sum(c.count for c in body.chapters) + len(body.question_ids),
            "marks_correct": 4,
            "marks_incorrect": -1,
        },
        created_by_id=teacher.user_id,
        organisation_id=teacher.organisation_id,
        batch_id=batch_id,
    )
    if body.publish:
        test = await service.publish(test.id)
    await session.commit()
    return BatchTestOut(
        id=test.id,
        title=test.title,
        status=test.status.value,
        state=window_for(test).state,
        opens_at=window_for(test).opens_at,
        closes_at=window_for(test).closes_at,
        duration_minutes=test.duration_minutes,
        total_questions=(test.blueprint or {}).get("total_questions"),
        sat_count=0,
    )


# --------------------------------------------------------- batch analytics
class BatchOverviewOut(BaseModel):
    students: int
    tests_run: int
    sittings: int
    average_score: float | None
    average_accuracy: float | None
    completion_rate: float | None


class BatchAnalyticsOut(BaseModel):
    overview: BatchOverviewOut
    weak_chapters: list[dict]
    needs_attention: list[dict]
    leaderboard: list[dict]
    test_history: list[dict]
    mastery_spread: dict
    # Withheld deliberately when the cohort is too small for a rank to mean
    # anything; the UI says so rather than showing a table of four.
    leaderboard_withheld: bool


@router.get("/batches/{batch_id}/analytics", response_model=BatchAnalyticsOut)
async def batch_analytics(
    batch_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> BatchAnalyticsOut:
    """The screen a teacher opens the morning after a mock.

    Everything here is derived from work done in *this institute's* scheduled
    tests. A student's private practice stays private, which is both the
    promise made at signup and the only fair basis for comparing students.
    """
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    analytics = BatchAnalytics(session)

    overview = await analytics.overview(batch_id)
    leaderboard = await analytics.leaderboard(batch_id)
    return BatchAnalyticsOut(
        overview=BatchOverviewOut(**vars(overview)),
        weak_chapters=await analytics.weak_chapters(batch_id),
        needs_attention=await analytics.needs_attention(batch_id),
        leaderboard=leaderboard,
        test_history=await analytics.test_history(batch_id),
        mastery_spread=await analytics.mastery_spread(batch_id),
        leaderboard_withheld=(
            not leaderboard and overview.students < MIN_STUDENTS_FOR_BATCH_STAT
        ),
    )


class StudentReportOut(BaseModel):
    student_id: UUID
    full_name: str
    email: str
    roll_number: str | None
    attempts: int
    accuracy: float | None
    tests_taken: int
    average_score: float | None
    guess_audit: dict
    weak_chapters: list[dict]
    readiness_band: dict | None


@router.get("/batches/{batch_id}/students/{student_id}", response_model=StudentReportOut)
async def student_report(
    batch_id: UUID,
    student_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> StudentReportOut:
    """One student's report — the thing a teacher hands to a parent.

    Reachable only for a student in one of the caller's own batches; the check
    is the same `assert_student_visible` the rest of the console uses, so there
    is no second, weaker path to a student's data.
    """
    await assert_batch_in_org(session, batch_id, teacher.organisation_id)
    student = await assert_student_visible(session, student_id, teacher.organisation_id)

    membership = (
        await session.execute(
            select(BatchMembership).where(
                BatchMembership.batch_id == batch_id,
                BatchMembership.student_id == student_id,
            )
        )
    ).scalar_one_or_none()
    user_email = await session.scalar(
        select(AppUser.email).where(AppUser.id == student.user_id)
    )

    totals = (
        await session.execute(
            select(
                func.count(Attempt.id),
                func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
            ).where(Attempt.student_id == student_id)
        )
    ).one()
    attempts, correct = int(totals[0] or 0), int(totals[1] or 0)

    tests = (
        await session.execute(
            select(func.count(MockTestAttempt.id), func.avg(MockTestAttempt.score))
            .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
            .where(
                ScheduledTest.batch_id == batch_id,
                MockTestAttempt.student_id == student_id,
                MockTestAttempt.status.in_(SAT_STATUSES),
            )
        )
    ).one()

    band = await readiness_band(session, student_id)
    return StudentReportOut(
        student_id=student_id,
        full_name=student.full_name,
        email=user_email or "",
        roll_number=membership.roll_number if membership else None,
        attempts=attempts,
        accuracy=round(correct / attempts, 3) if attempts else None,
        tests_taken=int(tests[0] or 0),
        average_score=round(float(tests[1]), 1) if tests[1] is not None else None,
        guess_audit=await guess_audit(session, student_id),
        weak_chapters=(await chapter_risk(session, student_id))[:6],
        readiness_band=vars(band) | {"width": band.width} if band else None,
    )


# ------------------------------------------------------------ people (owner)
class TeacherOut(BaseModel):
    id: UUID
    full_name: str
    email: str
    is_owner: bool
    is_faculty: bool
    is_me: bool


class InviteTeacherIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=255)
    is_faculty: bool = True
    is_owner: bool = False


class InvitedTeacherOut(TeacherOut):
    # Shown once, never recoverable — same contract as the student roster.
    password: str | None


class TeacherPatch(BaseModel):
    is_faculty: bool | None = None
    is_owner: bool | None = None


def _require_owner(teacher: TeacherProfile) -> TeacherProfile:
    if not teacher.is_owner:
        raise DomainRuleError(
            "Only an institute owner can manage people.", code="not_owner"
        )
    return teacher


@router.get("/teachers", response_model=list[TeacherOut])
async def list_teachers(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[TeacherOut]:
    rows = (
        await session.execute(
            select(TeacherProfile, AppUser)
            .join(AppUser, AppUser.id == TeacherProfile.user_id)
            .where(TeacherProfile.organisation_id == teacher.organisation_id)
            .order_by(TeacherProfile.created_at)
        )
    ).all()
    return [
        TeacherOut(
            id=t.id,
            full_name=t.full_name,
            email=u.email,
            is_owner=t.is_owner,
            is_faculty=t.is_faculty,
            is_me=t.id == teacher.id,
        )
        for t, u in rows
    ]


@router.post("/teachers", response_model=InvitedTeacherOut, status_code=201)
async def invite_teacher(
    body: InviteTeacherIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> InvitedTeacherOut:
    """Add a colleague. Owner only.

    A generated password shown once, exactly like the student roster — an
    institute onboarding its staff is the same problem as onboarding its
    students, and a second mechanism would be a second thing to get wrong.

    An email already in use as a *student* is refused rather than converted: a
    teacher account that carries a learning history would pollute its own
    batch analytics.
    """
    _require_owner(teacher)
    email = body.email.strip().lower()

    existing = (
        await session.execute(select(AppUser).where(AppUser.email == email))
    ).scalar_one_or_none()
    if existing is not None:
        if existing.role != UserRole.teacher:
            raise DomainRuleError(
                "That email is already used by a student or parent account.",
                code="email_in_use",
            )
        already = (
            await session.execute(
                select(TeacherProfile).where(TeacherProfile.user_id == existing.id)
            )
        ).scalar_one_or_none()
        if already is not None:
            if already.organisation_id != teacher.organisation_id:
                # Not "they are at a rival institute" — that would leak.
                raise DomainRuleError(
                    "That email cannot be added.", code="email_in_use"
                )
            raise DomainRuleError(
                "They are already on your team.", code="already_a_teacher"
            )

    password: str | None = None
    user = existing
    if user is None:
        password = generate_password()
        user = AppUser(
            email=email,
            password_hash=hash_password(password),
            role=UserRole.teacher,
            status=AccountStatus.active,
        )
        session.add(user)
        await session.flush()

    profile = TeacherProfile(
        user_id=user.id,
        organisation_id=teacher.organisation_id,
        full_name=body.full_name,
        is_owner=body.is_owner,
        is_faculty=body.is_faculty,
    )
    session.add(profile)
    await session.commit()
    return InvitedTeacherOut(
        id=profile.id,
        full_name=profile.full_name,
        email=email,
        is_owner=profile.is_owner,
        is_faculty=profile.is_faculty,
        is_me=False,
        password=password,
    )


@router.patch("/teachers/{teacher_id}", response_model=TeacherOut)
async def update_teacher(
    teacher_id: UUID,
    body: TeacherPatch,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> TeacherOut:
    _require_owner(teacher)
    target = await session.get(TeacherProfile, teacher_id)
    if target is None or target.organisation_id != teacher.organisation_id:
        raise NotFoundError("Teacher not found", code="teacher_not_found")

    if body.is_owner is not None:
        target.is_owner = body.is_owner
    if body.is_faculty is not None:
        target.is_faculty = body.is_faculty

    # An institute with no owner is an institute nobody can administer, and
    # recovering from it needs a database console. Refuse the last demotion.
    await session.flush()
    owners = await session.scalar(
        select(func.count(TeacherProfile.id)).where(
            TeacherProfile.organisation_id == teacher.organisation_id,
            TeacherProfile.is_owner.is_(True),
        )
    )
    if not owners:
        await session.rollback()
        raise DomainRuleError(
            "An institute needs at least one owner.", code="last_owner"
        )

    await session.commit()
    user_email = await session.scalar(select(AppUser.email).where(AppUser.id == target.user_id))
    return TeacherOut(
        id=target.id,
        full_name=target.full_name,
        email=user_email or "",
        is_owner=target.is_owner,
        is_faculty=target.is_faculty,
        is_me=target.id == teacher.id,
    )


@router.delete("/teachers/{teacher_id}", status_code=204)
async def remove_teacher(
    teacher_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Revoke a colleague's access. Owner only, and never your own."""
    _require_owner(teacher)
    if teacher_id == teacher.id:
        raise DomainRuleError(
            "You cannot remove your own access.", code="cannot_remove_self"
        )
    target = await session.get(TeacherProfile, teacher_id)
    if target is None or target.organisation_id != teacher.organisation_id:
        raise NotFoundError("Teacher not found", code="teacher_not_found")
    await session.delete(target)
    await session.commit()


class DrawableChapterOut(BaseModel):
    id: UUID
    title: str
    branch: str
    ncert_class: str
    chapter_number: int | None
    unit_title: str | None
    available: int


@router.get("/chapters", response_model=list[DrawableChapterOut])
async def drawable_chapters(
    _: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[DrawableChapterOut]:
    """What a teacher can draw a paper from, and how deep each chapter is.

    Shown while the blueprint is being written rather than as an error after
    it, so nobody discovers at publish time that they asked for 40 questions
    from a chapter holding 31. The same data the platform admin sees — the
    question bank is shared content, not tenant data.
    """
    counts = await available_by_chapter(session)
    rows = (
        await session.execute(
            select(Chapter, Subject)
            .join(Subject, Subject.id == Chapter.subject_id)
            .where(Chapter.deleted_at.is_(None))
            .order_by(
                Subject.name, Chapter.ncert_class, Chapter.unit_number, Chapter.chapter_number
            )
        )
    ).all()
    return [
        DrawableChapterOut(
            id=chapter.id,
            title=chapter.title,
            branch=subject.branch.value,
            ncert_class=chapter.ncert_class.value,
            chapter_number=chapter.chapter_number,
            unit_title=chapter.unit_title,
            available=int(counts.get(chapter.id, 0)),
        )
        for chapter, subject in rows
    ]
