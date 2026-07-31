"""Reader (Books) HTTP routes: library, full-text content, annotations,
reading progress and in-book search. "Ask" and "Practice this topic" reuse the
existing tutor and practice endpoints, so this module stays self-contained.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.biology_catalogue import ALL_CHAPTERS
from app.db.models import (
    Annotation,
    Chapter,
    ReadingBlock,
    ReadingProgress,
    Subject,
)
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.revision_cards import card_for_annotation

router = APIRouter(prefix="/books", tags=["reader"])

# Chapter slug -> served NCERT PDF (frontend/public/book-pdfs). The reader shows
# the real page; the extracted blocks stay behind the scenes, driving in-book
# search, the page→concept mapping and the tutor's grounding.
#
# Derived from the catalogue rather than hand-listed, so adding a chapter is a
# catalogue entry plus dropping its PDF in the folder.
PDF_BY_SLUG = {c.slug: f"/book-pdfs/{c.file_key}.pdf" for c in ALL_CHAPTERS}


# ------------------------------------------------------------------ schemas
class ChapterCard(BaseModel):
    id: UUID
    title: str
    ncert_class: str
    chapter_number: int | None
    has_content: bool
    progress_percent: float


class BookOut(BaseModel):
    subject: str
    branch: str
    title: str
    chapters: list[ChapterCard]


class BlockOut(BaseModel):
    id: UUID
    order_index: int
    type: str
    level: int | None
    text: str
    page: int | None
    section_ref: str | None
    concept_id: UUID | None


class ContentOut(BaseModel):
    chapter: dict
    blocks: list[BlockOut]
    progress: dict | None


class AnnotationIn(BaseModel):
    kind: str = Field(pattern="^(highlight|note|bookmark)$")
    color: str | None = None
    start_block_id: UUID | None = None
    start_offset: int | None = None
    end_block_id: UUID | None = None
    end_offset: int | None = None
    quote: str | None = None
    note_text: str | None = None


class AnnotationPatch(BaseModel):
    color: str | None = None
    note_text: str | None = None


class AnnotationOut(BaseModel):
    id: UUID
    kind: str
    color: str | None
    start_block_id: UUID | None
    start_offset: int | None
    end_block_id: UUID | None
    end_offset: int | None
    quote: str | None
    note_text: str | None
    created_at: datetime


class ProgressIn(BaseModel):
    block_index: int = Field(ge=0)
    percent: float = Field(ge=0, le=100)


def _annotation_out(a: Annotation) -> AnnotationOut:
    return AnnotationOut(
        id=a.id, kind=a.kind, color=a.color,
        start_block_id=a.start_block_id, start_offset=a.start_offset,
        end_block_id=a.end_block_id, end_offset=a.end_offset,
        quote=a.quote, note_text=a.note_text, created_at=a.created_at,
    )


# ------------------------------------------------------------------- library
@router.get("", response_model=list[BookOut])
async def list_books(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[BookOut]:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    subjects = (
        await session.execute(select(Subject).order_by(Subject.display_order))
    ).scalars().all()
    # chapters that actually have reading content
    with_content = set(
        (await session.execute(select(ReadingBlock.chapter_id).distinct())).scalars().all()
    )
    progress_rows = dict(
        (cid, pct)
        for cid, pct in (
            await session.execute(
                select(ReadingProgress.chapter_id, ReadingProgress.percent).where(
                    ReadingProgress.student_id == student_id
                )
            )
        ).all()
    )
    out: list[BookOut] = []
    for s in subjects:
        chapters = (
            await session.execute(
                select(Chapter)
                .where(Chapter.subject_id == s.id, Chapter.deleted_at.is_(None))
                .order_by(Chapter.display_order)
            )
        ).scalars().all()
        cards = [
            ChapterCard(
                id=ch.id, title=ch.title, ncert_class=ch.ncert_class.value,
                chapter_number=ch.chapter_number,
                has_content=ch.id in with_content,
                progress_percent=float(progress_rows.get(ch.id, 0) or 0),
            )
            for ch in chapters
        ]
        # only surface books that have at least one readable chapter
        if any(c.has_content for c in cards):
            out.append(
                BookOut(
                    subject=s.name.value, branch=s.branch.value,
                    title=f"{s.name.value.title()}"
                    + (f" · {s.branch.value}" if s.branch.value != "not_applicable" else ""),
                    chapters=[c for c in cards if c.has_content],
                )
            )
    return out


# ------------------------------------------------------------------- content
@router.get("/chapters/{chapter_id}/content", response_model=ContentOut)
async def chapter_content(
    chapter_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ContentOut:
    assert principal.student_profile is not None
    chapter = await session.get(Chapter, chapter_id)
    if chapter is None:
        raise NotFoundError("Chapter not found", code="chapter_not_found")
    blocks = (
        await session.execute(
            select(ReadingBlock)
            .where(ReadingBlock.chapter_id == chapter_id)
            .order_by(ReadingBlock.order_index)
        )
    ).scalars().all()
    prog = (
        await session.execute(
            select(ReadingProgress).where(
                ReadingProgress.student_id == principal.student_profile.id,
                ReadingProgress.chapter_id == chapter_id,
            )
        )
    ).scalar_one_or_none()
    return ContentOut(
        chapter={
            "id": str(chapter.id), "title": chapter.title,
            "ncert_class": chapter.ncert_class.value, "chapter_number": chapter.chapter_number,
            "pdf_url": PDF_BY_SLUG.get(chapter.slug),
        },
        blocks=[
            BlockOut(
                id=b.id, order_index=b.order_index, type=b.block_type, level=b.level,
                text=b.text, page=b.page, section_ref=b.section_ref, concept_id=b.concept_id,
            )
            for b in blocks
        ],
        progress=(
            {"block_index": prog.block_index, "percent": float(prog.percent)} if prog else None
        ),
    )


@router.get("/chapters/{chapter_id}/search")
async def search_in_book(
    chapter_id: UUID,
    q: str,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    if len(q.strip()) < 3:
        return []
    rows = (
        await session.execute(
            select(
                ReadingBlock.id, ReadingBlock.order_index,
                ReadingBlock.text, ReadingBlock.section_ref,
            )
            .where(
                ReadingBlock.chapter_id == chapter_id,
                func.lower(ReadingBlock.text).like(f"%{q.strip().lower()}%"),
            )
            .order_by(ReadingBlock.order_index)
            .limit(30)
        )
    ).all()
    return [
        {"block_id": str(bid), "order_index": oi, "section_ref": sec,
         "snippet": _snippet(text, q)}
        for bid, oi, text, sec in rows
    ]


def _snippet(text: str, q: str, span: int = 60) -> str:
    i = text.lower().find(q.strip().lower())
    if i < 0:
        return text[:120]
    start = max(0, i - span)
    end = min(len(text), i + len(q) + span)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


# --------------------------------------------------------------- annotations
@router.get("/annotations/summary")
async def annotation_summary(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """How many highlights the student has made, per chapter.

    Exists so the Material shelf can show a student's own notes beside their
    institute's, under the same chapter heading. The alternative — fetching
    annotations chapter by chapter — is 32 requests to render one screen, and
    would be 100 once Physics and Chemistry land.
    """
    assert principal.student_profile is not None
    rows = (
        await session.execute(
            select(Annotation.chapter_id, func.count())
            .where(Annotation.student_id == principal.student_profile.id)
            .group_by(Annotation.chapter_id)
        )
    ).all()
    return {str(chapter_id): count for chapter_id, count in rows}


@router.get("/chapters/{chapter_id}/annotations", response_model=list[AnnotationOut])
async def list_annotations(
    chapter_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[AnnotationOut]:
    assert principal.student_profile is not None
    rows = (
        await session.execute(
            select(Annotation)
            .where(
                Annotation.student_id == principal.student_profile.id,
                Annotation.chapter_id == chapter_id,
            )
            .order_by(Annotation.created_at)
        )
    ).scalars().all()
    return [_annotation_out(a) for a in rows]


@router.post("/chapters/{chapter_id}/annotations", response_model=AnnotationOut, status_code=201)
async def create_annotation(
    chapter_id: UUID,
    body: AnnotationIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AnnotationOut:
    assert principal.student_profile is not None
    if await session.get(Chapter, chapter_id) is None:
        raise NotFoundError("Chapter not found", code="chapter_not_found")
    a = Annotation(
        student_id=principal.student_profile.id, chapter_id=chapter_id,
        kind=body.kind, color=body.color,
        start_block_id=body.start_block_id, start_offset=body.start_offset,
        end_block_id=body.end_block_id, end_offset=body.end_offset,
        quote=body.quote, note_text=body.note_text,
    )
    session.add(a)
    await session.flush()
    # Highlighting a line is the student saying "this matters" — the strongest
    # relevance signal in the app. Turn it into a spaced-recall card straight
    # away rather than leaving it as a coloured mark that does nothing.
    await card_for_annotation(session, a)
    return _annotation_out(a)


@router.patch("/annotations/{annotation_id}", response_model=AnnotationOut)
async def update_annotation(
    annotation_id: UUID,
    body: AnnotationPatch,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> AnnotationOut:
    assert principal.student_profile is not None
    a = await _owned_annotation(annotation_id, principal, session)
    if body.color is not None:
        a.color = body.color
    if body.note_text is not None:
        a.note_text = body.note_text
    await session.flush()
    return _annotation_out(a)


@router.delete("/annotations/{annotation_id}", status_code=204)
async def remove_annotation(
    annotation_id: UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> None:
    assert principal.student_profile is not None
    await _owned_annotation(annotation_id, principal, session)
    await session.execute(delete(Annotation).where(Annotation.id == annotation_id))
    await session.flush()


# ---------------------------------------------------------------- progress
@router.put("/chapters/{chapter_id}/progress", status_code=204)
async def save_progress(
    chapter_id: UUID,
    body: ProgressIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> None:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    prog = (
        await session.execute(
            select(ReadingProgress).where(
                ReadingProgress.student_id == student_id,
                ReadingProgress.chapter_id == chapter_id,
            )
        )
    ).scalar_one_or_none()
    if prog is None:
        prog = ReadingProgress(student_id=student_id, chapter_id=chapter_id)
        session.add(prog)
    prog.block_index = body.block_index
    prog.percent = body.percent
    await session.flush()


# -------------------------------------------------------------------- utils
async def _owned_annotation(
    annotation_id: UUID, principal: CurrentUser, session: AsyncSession
) -> Annotation:
    assert principal.student_profile is not None
    a = await session.get(Annotation, annotation_id)
    if a is None or a.student_id != principal.student_profile.id:
        raise NotFoundError("Annotation not found", code="annotation_not_found")
    return a
