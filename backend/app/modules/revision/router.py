"""Revision routes: what's due, quick recall review, schedule state.

The SM-2 style math lives in shared.learning_model (deterministic core, ADR-7).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import (
    Chapter,
    Concept,
    RecallItem,
    RevisionCard,
    RevisionSchedule,
    Subject,
)
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.learning_model import LearningModelService
from app.shared.revision_cards import (
    answer_matches,
    card_counts,
    deck_summary,
    due_cards,
    schedule_card,
    start_deck,
)

router = APIRouter(prefix="/revision", tags=["revision"])


class RevisionItemOut(BaseModel):
    schedule_id: UUID
    concept_id: UUID
    concept_title: str
    concept_summary: str | None
    chapter_title: str
    subject: str
    mastery_score: float
    retention_score: float
    interval_days: int
    review_count: int
    next_revision_at: date
    overdue_days: int


class ReviewIn(BaseModel):
    quality: int = Field(ge=0, le=5, description="0=blackout .. 5=perfect recall")


class ReviewOut(BaseModel):
    schedule_id: UUID
    next_revision_at: date
    interval_days: int
    ease_factor: float
    retention_score: float
    mastery_score: float


@router.get("/due", response_model=list[RevisionItemOut])
async def due_revisions(
    include_upcoming: bool = False,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[RevisionItemOut]:
    assert principal.student_profile is not None
    stmt = (
        select(RevisionSchedule, Concept, Chapter, Subject)
        .join(Concept, Concept.id == RevisionSchedule.concept_id)
        .join(Chapter, Chapter.id == Concept.chapter_id)
        .join(Subject, Subject.id == Chapter.subject_id)
        .where(RevisionSchedule.student_id == principal.student_profile.id)
        .order_by(RevisionSchedule.next_revision_at)
    )
    if not include_upcoming:
        stmt = stmt.where(RevisionSchedule.next_revision_at <= date.today())
    rows = (await session.execute(stmt)).all()
    today = date.today()
    return [
        RevisionItemOut(
            schedule_id=s.id,
            concept_id=c.id,
            concept_title=c.title,
            concept_summary=c.summary,
            chapter_title=ch.title,
            subject=sub.name.value,
            mastery_score=float(s.mastery_score),
            retention_score=float(s.retention_score),
            interval_days=s.interval_days,
            review_count=s.review_count,
            next_revision_at=s.next_revision_at,
            overdue_days=max(0, (today - s.next_revision_at).days),
        )
        for s, c, ch, sub in rows
    ]


@router.post("/{schedule_id}/review", response_model=ReviewOut)
async def review(
    schedule_id: UUID,
    body: ReviewIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> ReviewOut:
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    schedule = await session.get(RevisionSchedule, schedule_id)
    if schedule is None or schedule.student_id != student_id:
        raise NotFoundError("Revision schedule not found", code="schedule_not_found")
    model = LearningModelService(session)
    updated = await model.review_concept(
        student_id=student_id, concept_id=schedule.concept_id, quality=body.quality
    )
    await model.touch_streak(student_id)
    return ReviewOut(
        schedule_id=updated.id,
        next_revision_at=updated.next_revision_at,
        interval_days=updated.interval_days,
        ease_factor=float(updated.ease_factor),
        retention_score=float(updated.retention_score),
        mastery_score=float(updated.mastery_score),
    )


# ------------------------------------------------------------------- cards
class CardOut(BaseModel):
    id: UUID
    front: str
    note: str | None
    chapter_title: str
    source: str
    review_count: int
    interval_days: int
    next_due_on: date
    overdue_days: int
    # Present only for generated NCERT items. `options` is null when the chapter
    # could not supply three honest distractors, in which case the client shows
    # a self-graded reveal instead of inventing choices.
    answer: str | None = None
    options: list[str] | None = None
    source_sentence: str | None = None


class CardReviewOut(BaseModel):
    id: UUID
    next_due_on: date
    interval_days: int
    review_count: int


@router.get("/cards/due", response_model=list[CardOut])
async def due_revision_cards(
    limit: int = 20,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[CardOut]:
    """Highlighted NCERT lines due for recall.

    NEET Biology is won on line-level detail, and a line the student chose to
    highlight is the best possible candidate for spaced recall — they told us it
    mattered.
    """
    assert principal.student_profile is not None
    cards = await due_cards(session, principal.student_profile.id, limit=limit)
    if not cards:
        return []
    titles = dict(
        (
            await session.execute(
                select(Chapter.id, Chapter.title).where(
                    Chapter.id.in_([c.chapter_id for c in cards])
                )
            )
        ).all()
    )
    item_ids = [c.recall_item_id for c in cards if c.recall_item_id]
    items = (
        {
            i.id: i
            for i in (
                await session.execute(select(RecallItem).where(RecallItem.id.in_(item_ids)))
            )
            .scalars()
            .all()
        }
        if item_ids
        else {}
    )

    today = date.today()
    out: list[CardOut] = []
    for c in cards:
        item = items.get(c.recall_item_id) if c.recall_item_id else None
        out.append(
            CardOut(
                id=c.id,
                front=c.front,
                note=c.note,
                chapter_title=titles.get(c.chapter_id, ""),
                source=c.source,
                review_count=c.review_count,
                interval_days=c.interval_days,
                next_due_on=c.next_due_on,
                overdue_days=max(0, (today - c.next_due_on).days),
                answer=item.answer if item else None,
                options=item.options if item else None,
                source_sentence=item.source_sentence if item else None,
            )
        )
    return out


# ------------------------------------------------------------- recall decks
class DeckOut(BaseModel):
    chapter_id: UUID
    title: str
    cloze: int
    exception: int
    total: int
    in_queue: int


class StartDeckIn(BaseModel):
    kind: str | None = Field(default=None, pattern="^(cloze|exception)$")
    limit: int = Field(default=20, ge=1, le=100)


class GradeAnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=200)


class GradeAnswerOut(BaseModel):
    correct: bool
    answer: str
    source_sentence: str


@router.get("/decks", response_model=list[DeckOut])
async def recall_decks(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> list[DeckOut]:
    """NCERT recall decks, per chapter.

    Every item is a real NCERT sentence with one term hidden — nothing is
    written by a model, so the whole deck is traceable to the textbook.
    """
    assert principal.student_profile is not None
    return [DeckOut(**d) for d in await deck_summary(session, principal.student_profile.id)]


@router.post("/decks/{chapter_id}/start")
async def start_recall_deck(
    chapter_id: UUID,
    body: StartDeckIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Add a chapter's items to the queue. Decks are opt-in: a queue the student
    didn't choose is a queue they abandon."""
    assert principal.student_profile is not None
    if await session.get(Chapter, chapter_id) is None:
        raise NotFoundError("Chapter not found", code="chapter_not_found")
    added = await start_deck(
        session, principal.student_profile.id, chapter_id, kind=body.kind, limit=body.limit
    )
    return {"added": added}


@router.post("/cards/{card_id}/answer", response_model=GradeAnswerOut)
async def grade_card_answer(
    card_id: UUID,
    body: GradeAnswerIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> GradeAnswerOut:
    """Check a typed or chosen cloze answer without scheduling anything.

    Grading and scheduling are separate calls on purpose: the student sees
    whether they were right, *then* rates how well it came back. Collapsing the
    two would make the SM-2 quality a guess by the server rather than the
    student's own honest judgement, which is what the algorithm needs.
    """
    assert principal.student_profile is not None
    card = await session.get(RevisionCard, card_id)
    if card is None or card.student_id != principal.student_profile.id:
        raise NotFoundError("Card not found", code="revision_card_not_found")
    item = await session.get(RecallItem, card.recall_item_id) if card.recall_item_id else None
    if item is None:
        raise NotFoundError("This card has no gradable answer", code="card_not_gradable")
    return GradeAnswerOut(
        correct=answer_matches(body.answer, item.answer),
        answer=item.answer,
        source_sentence=item.source_sentence,
    )


@router.get("/cards/summary")
async def revision_card_summary(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> dict:
    assert principal.student_profile is not None
    return await card_counts(session, principal.student_profile.id)


@router.post("/cards/{card_id}/review", response_model=CardReviewOut)
async def review_revision_card(
    card_id: UUID,
    body: ReviewIn,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> CardReviewOut:
    """Grade a recall attempt and reschedule.

    A card belongs to a concept, so a review is also evidence about that
    concept — it feeds the same learning model rather than sitting in a silo.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id
    card = await session.get(RevisionCard, card_id)
    if card is None or card.student_id != student_id:
        raise NotFoundError("Card not found", code="revision_card_not_found")

    schedule_card(card, body.quality)
    if card.concept_id is not None:
        await LearningModelService(session).review_concept(
            student_id=student_id, concept_id=card.concept_id, quality=body.quality
        )
    await session.flush()
    return CardReviewOut(
        id=card.id,
        next_due_on=card.next_due_on,
        interval_days=card.interval_days,
        review_count=card.review_count,
    )
