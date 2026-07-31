"""Institute content — upload, share, download, export.

  Teacher side
    GET    /institute/content              the library, any status
    POST   /institute/content              upload a file or add a link
    PATCH  /institute/content/{id}         retitle, retag, publish or unpublish
    DELETE /institute/content/{id}         remove it
    GET    /institute/content/export       a manifest of everything they own

  Student side
    GET    /content/shared                 what my institutes have shared with me
    GET    /content/shared/{id}/download   stream one file

**The download route is the sharp edge of this whole feature.** A study library
is exactly the thing a rival institute would pay to see, and a URL that works
without an authorisation check is how that happens. So the file is never served
from disk directly — there is no static mount — and the route re-derives the
caller's access from the database on every request rather than trusting an id
that looked plausible.

Files are posted as base64 in a JSON body rather than multipart, for the same
reason the roster import is: FastAPI raises at *import time* when a route
declares `UploadFile` without `python-multipart`, so one optional feature can
take the whole API down. Base64 costs 33% on the wire and buys a server that
always boots.
"""

from __future__ import annotations

import base64
import binascii
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Batch,
    BatchMembership,
    Chapter,
    ContentKind,
    InstituteContent,
    MembershipStatus,
    Organisation,
    TeacherProfile,
)
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.storage import (
    MAX_FILE_BYTES,
    check_extension,
    get_storage,
    sanitise_filename,
)
from app.shared.tenancy import assert_batch_in_org, get_current_teacher

router = APIRouter(tags=["institute-content"])

# Base64 inflates by ~4/3; reject before decoding rather than after.
MAX_ENCODED_CHARS = int(MAX_FILE_BYTES * 4 / 3) + 1024


# ------------------------------------------------------------------ schemas
class ContentIn(BaseModel):
    kind: ContentKind
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    batch_id: UUID | None = None
    subject_id: UUID | None = None
    chapter_id: UUID | None = None
    topic: str | None = Field(default=None, max_length=160)
    due_on: date | None = None
    is_published: bool = True

    # Exactly one of these.
    file_base64: str | None = None
    filename: str | None = Field(default=None, max_length=200)
    content_type: str | None = Field(default=None, max_length=120)
    external_url: str | None = Field(default=None, max_length=2000)

    @field_validator("external_url")
    @classmethod
    def _http_only(cls, v: str | None) -> str | None:
        """Only http(s). A `javascript:` or `file:` URL rendered as a link in a
        student's browser is a stored XSS, and the field is free text typed by
        someone who is not thinking about that."""
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if not v.lower().startswith(("http://", "https://")):
            raise ValueError("Links must start with http:// or https://")
        return v


class ContentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    topic: str | None = Field(default=None, max_length=160)
    chapter_id: UUID | None = None
    batch_id: UUID | None = None
    due_on: date | None = None
    is_published: bool | None = None


class ContentOut(BaseModel):
    id: UUID
    kind: str
    title: str
    description: str | None
    batch_id: UUID | None
    batch_name: str | None
    chapter_id: UUID | None
    chapter_title: str | None
    topic: str | None
    due_on: date | None
    is_file: bool
    original_filename: str | None
    size_bytes: int | None
    external_url: str | None
    is_published: bool
    download_count: int
    created_at: datetime


def _out(row: InstituteContent, batch_name: str | None, chapter_title: str | None) -> ContentOut:
    return ContentOut(
        id=row.id,
        kind=row.kind.value,
        title=row.title,
        description=row.description,
        batch_id=row.batch_id,
        batch_name=batch_name,
        chapter_id=row.chapter_id,
        chapter_title=chapter_title,
        topic=row.topic,
        due_on=row.due_on,
        is_file=row.storage_key is not None,
        original_filename=row.original_filename,
        size_bytes=row.size_bytes,
        external_url=row.external_url,
        is_published=row.is_published,
        download_count=row.download_count,
        created_at=row.created_at,
    )


async def _labels(session: AsyncSession, rows: list[InstituteContent]) -> tuple[dict, dict]:
    batch_names = dict(
        (
            await session.execute(
                select(Batch.id, Batch.name).where(
                    Batch.id.in_([r.batch_id for r in rows if r.batch_id] or [None])
                )
            )
        ).all()
    )
    chapter_titles = dict(
        (
            await session.execute(
                select(Chapter.id, Chapter.title).where(
                    Chapter.id.in_([r.chapter_id for r in rows if r.chapter_id] or [None])
                )
            )
        ).all()
    )
    return batch_names, chapter_titles


def _require_faculty(teacher: TeacherProfile) -> TeacherProfile:
    """Uploading material is a faculty capability, not an ownership one.

    An owner who does not teach has no business publishing worksheets, and more
    to the point: an institute that gives a front-desk account owner rights
    should not thereby hand it the content library.
    """
    if not (teacher.is_faculty or teacher.is_owner):
        raise DomainRuleError(
            "Your account cannot publish material.", code="not_faculty"
        )
    return teacher


# --------------------------------------------------------------- teacher side
@router.get("/institute/content", response_model=list[ContentOut])
async def list_content(
    batch_id: UUID | None = Query(default=None),
    kind: ContentKind | None = Query(default=None),
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[ContentOut]:
    stmt = select(InstituteContent).where(
        InstituteContent.organisation_id == teacher.organisation_id,
        InstituteContent.deleted_at.is_(None),
    )
    if batch_id is not None:
        await assert_batch_in_org(session, batch_id, teacher.organisation_id)
        stmt = stmt.where(InstituteContent.batch_id == batch_id)
    if kind is not None:
        stmt = stmt.where(InstituteContent.kind == kind)

    rows = list(
        (await session.execute(stmt.order_by(InstituteContent.created_at.desc())))
        .scalars()
        .all()
    )
    batch_names, chapter_titles = await _labels(session, rows)
    return [
        _out(r, batch_names.get(r.batch_id), chapter_titles.get(r.chapter_id)) for r in rows
    ]


@router.post("/institute/content", response_model=ContentOut, status_code=201)
async def create_content(
    body: ContentIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ContentOut:
    _require_faculty(teacher)

    has_file = bool(body.file_base64)
    has_link = bool(body.external_url)
    if has_file == has_link:
        raise DomainRuleError(
            "Send either a file or a link, not both and not neither.",
            code="file_or_link_required",
        )
    if body.kind == ContentKind.video and has_file:
        # Hosting video is a different business — storage, transcoding,
        # bandwidth and DRM expectations. Every institute already has its
        # lectures on YouTube or Drive; a link costs nothing and works today.
        raise DomainRuleError(
            "Videos are shared as links, not uploads. Paste the YouTube, Drive "
            "or Vimeo URL.",
            code="video_must_be_link",
        )

    if body.batch_id is not None:
        await assert_batch_in_org(session, body.batch_id, teacher.organisation_id)

    row = InstituteContent(
        organisation_id=teacher.organisation_id,
        batch_id=body.batch_id,
        kind=body.kind,
        title=body.title,
        description=body.description,
        subject_id=body.subject_id,
        chapter_id=body.chapter_id,
        topic=body.topic,
        due_on=body.due_on,
        is_published=body.is_published,
        uploaded_by_id=teacher.user_id,
        external_url=body.external_url,
    )

    if has_file:
        assert body.file_base64 is not None
        if len(body.file_base64) > MAX_ENCODED_CHARS:
            raise DomainRuleError("That file is too large.", code="file_too_large")
        filename = body.filename or "upload"
        check_extension(filename)
        try:
            data = base64.b64decode(body.file_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise DomainRuleError(
                "That upload could not be read.", code="file_unreadable"
            ) from exc

        stored = get_storage().put(
            teacher.organisation_id, filename, data, body.content_type
        )
        row.storage_key = stored.key
        row.original_filename = stored.filename
        row.size_bytes = stored.size_bytes
        row.content_type = stored.content_type

    session.add(row)
    await session.commit()
    batch_names, chapter_titles = await _labels(session, [row])
    return _out(row, batch_names.get(row.batch_id), chapter_titles.get(row.chapter_id))


@router.patch("/institute/content/{content_id}", response_model=ContentOut)
async def update_content(
    content_id: UUID,
    body: ContentPatch,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ContentOut:
    _require_faculty(teacher)
    row = await _owned(session, content_id, teacher)

    if body.batch_id is not None:
        await assert_batch_in_org(session, body.batch_id, teacher.organisation_id)
    for field in (
        "title",
        "description",
        "topic",
        "chapter_id",
        "batch_id",
        "due_on",
        "is_published",
    ):
        value = getattr(body, field)
        if value is not None:
            setattr(row, field, value)
    await session.commit()
    batch_names, chapter_titles = await _labels(session, [row])
    return _out(row, batch_names.get(row.batch_id), chapter_titles.get(row.chapter_id))


@router.delete("/institute/content/{content_id}", status_code=204)
async def delete_content(
    content_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Soft-delete the row and hard-delete the bytes.

    The row is kept so a student's "I opened this on Tuesday" history does not
    develop holes, but the file itself goes — an institute that removes a
    document expects it gone, not merely hidden.
    """
    _require_faculty(teacher)
    row = await _owned(session, content_id, teacher)
    if row.storage_key:
        get_storage().delete(row.storage_key)
        row.storage_key = None
    row.deleted_at = datetime.now(tz=None).astimezone()
    await session.commit()


@router.get("/institute/content/export")
async def export_content(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """A manifest of everything this institute owns.

    "You can leave with your content" has to be a button, not a support ticket.
    This returns the metadata and per-file download URLs; the files themselves
    stream through the normal authenticated route.
    """
    org = await session.get(Organisation, teacher.organisation_id)
    rows = list(
        (
            await session.execute(
                select(InstituteContent).where(
                    InstituteContent.organisation_id == teacher.organisation_id,
                    InstituteContent.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    return {
        "organisation": org.name if org else None,
        "exported_at": datetime.now(tz=None).astimezone().isoformat(),
        "count": len(rows),
        "items": [
            {
                "id": str(r.id),
                "kind": r.kind.value,
                "title": r.title,
                "description": r.description,
                "topic": r.topic,
                "filename": r.original_filename,
                "size_bytes": r.size_bytes,
                "external_url": r.external_url,
                "download_url": (
                    f"/api/v1/content/shared/{r.id}/download" if r.storage_key else None
                ),
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


async def _owned(
    session: AsyncSession, content_id: UUID, teacher: TeacherProfile
) -> InstituteContent:
    row = await session.get(InstituteContent, content_id)
    if (
        row is None
        or row.deleted_at is not None
        or row.organisation_id != teacher.organisation_id
    ):
        # Not found rather than forbidden: a rival must not be able to confirm
        # that a document exists by probing ids.
        raise NotFoundError("Content not found", code="content_not_found")
    return row


# --------------------------------------------------------------- student side
def _visible_to_student(student_id: UUID):  # type: ignore[no-untyped-def]
    """Published content from institutes this student is actually in.

    Batch-targeted material needs membership in *that* batch; institute-wide
    material needs membership anywhere in the institute. Built as subqueries so
    a caller cannot widen it by forgetting a filter downstream.
    """
    my_batches = (
        select(BatchMembership.batch_id)
        .where(
            BatchMembership.student_id == student_id,
            BatchMembership.status == MembershipStatus.active,
        )
        .scalar_subquery()
    )
    my_orgs = (
        select(Batch.organisation_id)
        .join(BatchMembership, BatchMembership.batch_id == Batch.id)
        .where(
            BatchMembership.student_id == student_id,
            BatchMembership.status == MembershipStatus.active,
            Batch.deleted_at.is_(None),
        )
        .scalar_subquery()
    )
    return select(InstituteContent).where(
        InstituteContent.deleted_at.is_(None),
        InstituteContent.is_published.is_(True),
        or_(
            InstituteContent.batch_id.in_(my_batches),
            InstituteContent.batch_id.is_(None)
            & InstituteContent.organisation_id.in_(my_orgs),
        ),
    )


class SharedContentOut(ContentOut):
    """One item, plus everything the student view needs to file it.

    The syllabus coordinates travel with the row rather than being looked up
    per item on the client. A student in three institutes across three subjects
    is otherwise doing three joins in the browser, and the *shape* of that data
    is exactly what decides whether Physics is a new tab or a rewrite.
    """

    institute_name: str
    subject: str | None
    ncert_class: str | None
    unit_number: int | None
    unit_title: str | None
    chapter_number: int | None
    weightage_marks: int | None


@router.get("/content/shared", response_model=list[SharedContentOut])
async def shared_with_me(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[SharedContentOut]:
    """Everything the student's institutes have shared, newest first.

    Grouped in the UI by institute, because a student in three institutes needs
    to know who gave them what — "Sunrise said to do this worksheet" is the
    actionable form.
    """
    assert principal.student_profile is not None
    rows = list(
        (
            await session.execute(
                _visible_to_student(principal.student_profile.id).order_by(
                    InstituteContent.created_at.desc()
                )
            )
        )
        .scalars()
        .all()
    )
    batch_names, chapter_titles = await _labels(session, rows)
    org_names = dict(
        (
            await session.execute(
                select(Organisation.id, Organisation.name).where(
                    Organisation.id.in_([r.organisation_id for r in rows] or [None])
                )
            )
        ).all()
    )
    # Syllabus coordinates for every chapter referenced, in one query.
    chapters = {
        c.id: c
        for c in (
            await session.execute(
                select(Chapter)
                .options(selectinload(Chapter.subject))
                .where(Chapter.id.in_([r.chapter_id for r in rows if r.chapter_id] or [None]))
            )
        )
        .scalars()
        .all()
    }
    return [
        SharedContentOut(
            **_out(r, batch_names.get(r.batch_id), chapter_titles.get(r.chapter_id)).model_dump(),
            institute_name=org_names.get(r.organisation_id, ""),
            subject=(
                chapters[r.chapter_id].subject.name.value
                if r.chapter_id in chapters
                else None
            ),
            ncert_class=(
                chapters[r.chapter_id].ncert_class.value if r.chapter_id in chapters else None
            ),
            unit_number=chapters[r.chapter_id].unit_number if r.chapter_id in chapters else None,
            unit_title=chapters[r.chapter_id].unit_title if r.chapter_id in chapters else None,
            chapter_number=(
                chapters[r.chapter_id].chapter_number if r.chapter_id in chapters else None
            ),
            weightage_marks=(
                chapters[r.chapter_id].neet_weightage_marks if r.chapter_id in chapters else None
            ),
        )
        for r in rows
    ]


@router.get("/content/shared/{content_id}/download")
async def download_shared(
    content_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """Stream one file, after re-deriving that this student may have it.

    The access check is a fresh query against membership, not a trusted id:
    a content id is guessable-ish and a student may have left the batch since
    the list was rendered. There is no static file mount anywhere in the app —
    this route is the only way bytes leave storage.
    """
    assert principal.student_profile is not None
    row = (
        await session.execute(
            _visible_to_student(principal.student_profile.id).where(
                InstituteContent.id == content_id
            )
        )
    ).scalar_one_or_none()
    if row is None or not row.storage_key:
        raise NotFoundError("Content not found", code="content_not_found")

    stream = get_storage().open(row.storage_key)
    row.download_count += 1
    await session.commit()

    filename = sanitise_filename(row.original_filename or "download")
    return StreamingResponse(
        stream,
        media_type=row.content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
