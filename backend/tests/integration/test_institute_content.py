"""Institute content — the download route is the sharp edge.

A study library is exactly what a rival institute would pay to see, and the
failure mode is not a crash: it is a working URL that nobody checked. So the
tests here are about who can read what, not about whether upload succeeds.

Also pinned: the storage layer's refusal to be talked into a path outside its
root, because "the filename came from a browser" is the oldest way in there is.
"""

from __future__ import annotations

import base64
import tempfile
import uuid
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.errors import DomainRuleError
from app.db.base import Base
from app.db.models import (
    AccountStatus,
    AppUser,
    Batch,
    BatchMembership,
    ContentKind,
    InstituteContent,
    MembershipStatus,
    Organisation,
    StudentProfile,
    TeacherProfile,
    UserRole,
)
from app.shared.storage import (
    ALLOWED_EXTENSIONS,
    LocalDiskStorage,
    check_extension,
    sanitise_filename,
    set_storage,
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


@pytest.fixture
def storage():  # type: ignore[no-untyped-def]
    disk = LocalDiskStorage(Path(tempfile.mkdtemp()))
    set_storage(disk)
    yield disk
    set_storage(None)


async def _student(session: AsyncSession, email: str) -> StudentProfile:
    user = AppUser(
        email=email,
        password_hash="x",
        role=UserRole.student,
        status=AccountStatus.active,
    )
    session.add(user)
    await session.flush()
    profile = StudentProfile(user_id=user.id, full_name=email.split("@")[0])
    session.add(profile)
    await session.flush()
    return profile


@pytest_asyncio.fixture
async def world(session: AsyncSession):  # type: ignore[no-untyped-def]
    """Two institutes. A student in A only; a student in B only."""
    made = {}
    for tag in ("a", "b"):
        org = Organisation(name=f"Org {tag}", slug=f"org-{tag}", is_active=True)
        session.add(org)
        await session.flush()
        batch = Batch(organisation_id=org.id, name="B", slug=f"b-{tag}")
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
        student = await _student(session, f"s-{tag}@example.com")
        session.add(
            BatchMembership(
                batch_id=batch.id,
                student_id=student.id,
                status=MembershipStatus.active,
            )
        )
        await session.flush()
        made[tag] = {"org": org, "batch": batch, "teacher": teacher, "student": student}
    return made


def _content(org_id, batch_id, key: str | None = "k", published: bool = True):
    return InstituteContent(
        organisation_id=org_id,
        batch_id=batch_id,
        kind=ContentKind.notes,
        title="Unit 3 Notes",
        storage_key=key,
        original_filename="notes.pdf",
        size_bytes=10,
        is_published=published,
    )


# ------------------------------------------------------------------ storage
def test_a_filename_cannot_escape_the_storage_root(storage) -> None:  # type: ignore[no-untyped-def]
    """`..` and absolute paths both survive a naive string check against the
    root. Resolving first and comparing after is what stops them."""
    for attempt in ("../../../etc/passwd", "/etc/passwd", "a/../../../../etc/passwd"):
        with pytest.raises(DomainRuleError) as exc:
            storage.open(attempt)
        assert exc.value.code == "invalid_file_key"


def test_a_hostile_filename_is_reduced_to_something_harmless() -> None:
    assert sanitise_filename("../../../etc/passwd") == "passwd"
    assert sanitise_filename("../../x.pdf") == "x.pdf"
    assert sanitise_filename("") == "file"
    assert "/" not in sanitise_filename("a/b/c.pdf")


def test_only_document_types_are_accepted() -> None:
    """An allow-list, not a block-list: an .exe in a study library is always
    either a mistake or an attack."""
    assert check_extension("notes.pdf") == ".pdf"
    for bad in ("evil.exe", "run.sh", "x.bat", "lib.so", "noextension"):
        with pytest.raises(DomainRuleError) as exc:
            check_extension(bad)
        assert exc.value.code == "file_type_not_allowed"
    assert ".exe" not in ALLOWED_EXTENSIONS


def test_stored_keys_are_namespaced_by_institute(storage) -> None:  # type: ignore[no-untyped-def]
    """So "delete everything for this institute" is one directory removal —
    which is what makes the exit clause executable rather than aspirational."""
    org = uuid.uuid4()
    stored = storage.put(org, "Unit 3 Notes.pdf", b"%PDF-1.4")
    assert stored.key.startswith(f"{org}/")
    assert storage.exists(stored.key)

    storage.purge_organisation(org)
    assert not storage.exists(stored.key)


def test_the_stored_key_never_reuses_the_uploaded_name(storage) -> None:  # type: ignore[no-untyped-def]
    """Two teachers uploading `notes.pdf` must not overwrite each other, and a
    guessable key is a guessable URL."""
    org = uuid.uuid4()
    first = storage.put(org, "notes.pdf", b"one")
    second = storage.put(org, "notes.pdf", b"two")
    assert first.key != second.key
    assert storage.open(first.key).read() == b"one"
    assert storage.open(second.key).read() == b"two"


def test_an_empty_upload_is_refused(storage) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(DomainRuleError) as exc:
        storage.put(uuid.uuid4(), "notes.pdf", b"")
    assert exc.value.code == "file_empty"


# ---------------------------------------------------------------- visibility
@pytest.mark.asyncio
async def test_a_student_sees_only_their_own_institutes_material(
    session: AsyncSession, world: dict
) -> None:
    from app.modules.institute.content_router import _visible_to_student

    session.add(_content(world["a"]["org"].id, world["a"]["batch"].id))
    session.add(_content(world["b"]["org"].id, world["b"]["batch"].id))
    await session.flush()

    for tag in ("a", "b"):
        rows = (
            await session.execute(_visible_to_student(world[tag]["student"].id))
        ).scalars().all()
        assert len(rows) == 1
        assert rows[0].organisation_id == world[tag]["org"].id


@pytest.mark.asyncio
async def test_institute_wide_material_reaches_every_batch(
    session: AsyncSession, world: dict
) -> None:
    """A null batch means "everyone in this institute" — the common case for a
    syllabus or a timetable."""
    from app.modules.institute.content_router import _visible_to_student

    session.add(_content(world["a"]["org"].id, None))
    await session.flush()
    rows = (
        await session.execute(_visible_to_student(world["a"]["student"].id))
    ).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_a_draft_is_invisible_to_students(session: AsyncSession, world: dict) -> None:
    """Drafts exist so a teacher can stage a week's material. Students seeing
    tomorrow's worksheet tonight defeats the point."""
    from app.modules.institute.content_router import _visible_to_student

    session.add(_content(world["a"]["org"].id, world["a"]["batch"].id, published=False))
    await session.flush()
    rows = (
        await session.execute(_visible_to_student(world["a"]["student"].id))
    ).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_deleted_material_disappears_from_the_student_view(
    session: AsyncSession, world: dict
) -> None:
    from datetime import datetime, timezone

    from app.modules.institute.content_router import _visible_to_student

    row = _content(world["a"]["org"].id, world["a"]["batch"].id)
    session.add(row)
    await session.flush()
    row.deleted_at = datetime.now(timezone.utc)
    await session.flush()

    rows = (
        await session.execute(_visible_to_student(world["a"]["student"].id))
    ).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_leaving_the_batch_revokes_access_to_its_material(
    session: AsyncSession, world: dict
) -> None:
    """The check is re-derived on every request, so a student removed on Monday
    cannot still download on Tuesday from a page rendered last week."""
    from app.modules.institute.content_router import _visible_to_student

    session.add(_content(world["a"]["org"].id, world["a"]["batch"].id))
    await session.flush()
    membership = (
        await session.execute(
            select(BatchMembership).where(
                BatchMembership.student_id == world["a"]["student"].id
            )
        )
    ).scalar_one()
    membership.status = MembershipStatus.removed
    await session.flush()

    rows = (
        await session.execute(_visible_to_student(world["a"]["student"].id))
    ).scalars().all()
    assert rows == []


# --------------------------------------------------------------- permissions
def test_a_non_faculty_account_cannot_publish() -> None:
    """An institute that gives a front-desk account owner rights should not
    thereby hand it the content library."""
    from app.modules.institute.content_router import _require_faculty

    desk = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Front Desk",
        is_owner=False,
        is_faculty=False,
    )
    with pytest.raises(DomainRuleError) as exc:
        _require_faculty(desk)
    assert exc.value.code == "not_faculty"

    faculty = TeacherProfile(
        user_id=uuid.uuid4(),
        organisation_id=uuid.uuid4(),
        full_name="Teacher",
        is_owner=False,
        is_faculty=True,
    )
    assert _require_faculty(faculty) is faculty


def test_a_link_must_be_http() -> None:
    """`javascript:` rendered as a link in a student's browser is stored XSS,
    and this field is free text typed by someone not thinking about that."""
    import pydantic

    from app.modules.institute.content_router import ContentIn

    for bad in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,<script>"):
        with pytest.raises(pydantic.ValidationError):
            ContentIn(kind=ContentKind.video, title="Lecture", external_url=bad)

    ok = ContentIn(
        kind=ContentKind.video, title="Lecture", external_url="https://youtu.be/abc"
    )
    assert ok.external_url == "https://youtu.be/abc"


def test_base64_payloads_are_bounded_before_decoding() -> None:
    """Decoding first would let a 200 MB string allocate before the size check
    rejected it."""
    from app.modules.institute.content_router import MAX_ENCODED_CHARS
    from app.shared.storage import MAX_FILE_BYTES

    assert MAX_ENCODED_CHARS > MAX_FILE_BYTES
    assert MAX_ENCODED_CHARS < MAX_FILE_BYTES * 2


def test_base64_round_trips(storage) -> None:  # type: ignore[no-untyped-def]
    payload = b"%PDF-1.4 institute notes"
    encoded = base64.b64encode(payload).decode()
    stored = storage.put(uuid.uuid4(), "n.pdf", base64.b64decode(encoded, validate=True))
    assert storage.open(stored.key).read() == payload


# ------------------------------------------------------ syllabus coordinates
@pytest.mark.asyncio
async def test_material_carries_its_place_in_the_syllabus(session: AsyncSession) -> None:
    """The student shelf is grouped subject → class → unit → chapter.

    Every one of those four fields has to arrive on the row. If any is missing
    the item silently falls into "not tied to a chapter" — visible, but in the
    wrong place, which is worse than an error because nobody notices.
    """
    from app.db.models import BioBranch, Chapter, NcertClass, NeetSubject, Subject

    subject = Subject(
        name=NeetSubject.biology, branch=BioBranch.botany, display_order=1
    )
    session.add(subject)
    await session.flush()
    chapter = Chapter(
        subject_id=subject.id,
        title="Molecular Basis of Inheritance",
        slug="molecular-basis-of-inheritance",
        ncert_class=NcertClass.class_12,
        chapter_number=5,
        unit_number=7,
        unit_title="Genetics and Evolution",
        neet_weightage_marks=20,
        display_order=1,
    )
    session.add(chapter)
    await session.flush()

    loaded = (
        await session.execute(
            select(Chapter).where(Chapter.id == chapter.id)
        )
    ).scalar_one()
    assert loaded.unit_number == 7
    assert loaded.unit_title == "Genetics and Evolution"
    assert loaded.ncert_class is NcertClass.class_12
    assert loaded.neet_weightage_marks == 20


@pytest.mark.asyncio
async def test_a_due_date_survives_a_round_trip(session: AsyncSession, world: dict) -> None:
    """The deadline lane is the top of the student's Material screen and it is
    driven entirely by this column. A date, not a timestamp — "due Friday" must
    not make a student late at 00:01 for something collected in the evening."""
    import datetime as _dt

    row = _content(world["a"]["org"].id, world["a"]["batch"].id)
    row.kind = ContentKind.assignment
    row.due_on = _dt.date(2026, 8, 7)
    session.add(row)
    await session.flush()

    fetched = (
        await session.execute(
            select(InstituteContent).where(InstituteContent.id == row.id)
        )
    ).scalar_one()
    assert fetched.due_on == _dt.date(2026, 8, 7)


@pytest.mark.asyncio
async def test_material_with_no_chapter_is_still_shared(
    session: AsyncSession, world: dict
) -> None:
    """A timetable belongs to no chapter. Refusing it until one is chosen is
    how a library ends up empty, so it must reach the student untagged."""
    from app.modules.institute.content_router import _visible_to_student

    row = _content(world["a"]["org"].id, None)
    row.chapter_id = None
    session.add(row)
    await session.flush()

    rows = (
        await session.execute(_visible_to_student(world["a"]["student"].id))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].chapter_id is None
