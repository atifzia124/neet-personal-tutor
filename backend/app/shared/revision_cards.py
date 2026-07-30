"""Spaced recall over highlighted NCERT lines.

Shared because two modules need it and modules never import each other: the
**reader** creates a card whenever a line is highlighted, and **revision** serves
and grades the queue.

The scheduling is the same SM-2 the concept schedule uses, kept in one function
here so the two cannot drift apart. Reviewing a card also nudges the underlying
concept's retention — a card is evidence about a concept, not a thing floating
on its own.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Annotation, Chapter, ReadingBlock, RecallItem, RevisionCard

# A highlighted fragment shorter than this is usually a stray double-click, not
# a line worth resurfacing in three weeks.
MIN_CARD_CHARS = 12
# Cards are shown verbatim; a whole paragraph is not a recall prompt.
MAX_CARD_CHARS = 600


def _now() -> datetime:
    return datetime.now(timezone.utc)


def schedule_card(card: RevisionCard, quality: int) -> RevisionCard:
    """SM-2 update. `quality`: 0 (forgotten) .. 5 (instant recall).

    Mirrors `LearningModelService.review_concept` deliberately, so a card and a
    concept age at the same rate and "due" means the same thing on both queues.
    """
    quality = min(5, max(0, quality))

    ease = float(card.ease_factor)
    ease = max(1.3, ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    card.ease_factor = round(ease, 3)

    if quality >= 3:
        if card.review_count == 0:
            interval = 1
        elif card.review_count == 1:
            interval = 6
        else:
            interval = max(1, round(card.interval_days * ease))
    else:
        interval = 1  # forgotten -> back tomorrow
        card.lapses += 1

    card.interval_days = interval
    card.review_count += 1
    card.last_reviewed_at = _now()
    card.next_due_on = date.today() + timedelta(days=interval)
    return card


def _clean(text: str) -> str:
    return " ".join(text.split()).strip()


async def card_for_annotation(
    session: AsyncSession, annotation: Annotation
) -> RevisionCard | None:
    """Create the card behind a highlight, or return the existing one.

    Only highlights and notes become cards. A bookmark means "come back here",
    not "remember this line", and turning it into a recall prompt would put
    noise in a queue whose whole value is that everything in it earned its place.
    """
    if annotation.kind not in ("highlight", "note"):
        return None

    front = _clean(annotation.quote or "")
    if len(front) < MIN_CARD_CHARS:
        return None
    front = front[:MAX_CARD_CHARS]

    existing = (
        await session.execute(
            select(RevisionCard).where(RevisionCard.annotation_id == annotation.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    # Inherit the concept from the block the highlight started in, so reviewing
    # the card can feed the concept model.
    concept_id: uuid.UUID | None = None
    if annotation.start_block_id is not None:
        block = await session.get(ReadingBlock, annotation.start_block_id)
        concept_id = block.concept_id if block else None

    card = RevisionCard(
        student_id=annotation.student_id,
        annotation_id=annotation.id,
        chapter_id=annotation.chapter_id,
        concept_id=concept_id,
        source=annotation.kind,
        front=front,
        note=annotation.note_text,
        # Due immediately: the first recall attempt should happen while the
        # reading is still fresh, which is when it does the most good.
        next_due_on=date.today(),
    )
    session.add(card)
    await session.flush()
    return card


async def due_cards(
    session: AsyncSession, student_id: uuid.UUID, *, limit: int = 20
) -> list[RevisionCard]:
    """Cards due today or overdue, oldest due first."""
    return list(
        (
            await session.execute(
                select(RevisionCard)
                .where(
                    RevisionCard.student_id == student_id,
                    RevisionCard.next_due_on <= date.today(),
                )
                .order_by(RevisionCard.next_due_on, RevisionCard.created_at)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )


async def card_counts(session: AsyncSession, student_id: uuid.UUID) -> dict:
    total, due = (
        await session.execute(
            select(
                func.count(RevisionCard.id),
                func.count(RevisionCard.id).filter(RevisionCard.next_due_on <= date.today()),
            ).where(RevisionCard.student_id == student_id)
        )
    ).one()
    return {"total": int(total or 0), "due": int(due or 0)}


# --------------------------------------------------------------- recall decks
async def deck_summary(session: AsyncSession, student_id: uuid.UUID) -> list[dict]:
    """Per chapter: how many generated items exist, and how many are already in
    this student's queue. Nothing is added automatically — a deck the student
    didn't choose is a queue they will abandon."""
    rows = (
        await session.execute(
            select(
                Chapter.id,
                Chapter.title,
                RecallItem.kind,
                func.count(RecallItem.id),
            )
            .select_from(RecallItem)
            .join(Chapter, Chapter.id == RecallItem.chapter_id)
            .group_by(Chapter.id, Chapter.title, RecallItem.kind)
            .order_by(Chapter.display_order)
        )
    ).all()
    started = dict(
        (
            await session.execute(
                select(RevisionCard.chapter_id, func.count(RevisionCard.id))
                .where(
                    RevisionCard.student_id == student_id,
                    RevisionCard.recall_item_id.is_not(None),
                )
                .group_by(RevisionCard.chapter_id)
            )
        ).all()
    )

    decks: dict[uuid.UUID, dict] = {}
    for chapter_id, title, kind, n in rows:
        deck = decks.setdefault(
            chapter_id,
            {
                "chapter_id": str(chapter_id),
                "title": title,
                "cloze": 0,
                "exception": 0,
                "total": 0,
                "in_queue": int(started.get(chapter_id, 0)),
            },
        )
        deck[kind] = int(n)
        deck["total"] += int(n)
    return list(decks.values())


async def start_deck(
    session: AsyncSession,
    student_id: uuid.UUID,
    chapter_id: uuid.UUID,
    *,
    kind: str | None = None,
    limit: int = 20,
) -> int:
    """Add up to `limit` of a chapter's items to the queue. Returns how many.

    Items already carded are skipped, so pressing the button again pulls in the
    *next* batch rather than duplicating the current one — which is why the UI
    reads "Add more" once a deck is started. The unique constraint on
    (student, item) is the backstop if two requests race.

    Decks are opt-in and batched deliberately: dropping 69 items into a queue
    because a student tapped a chapter is how review queues become abandoned.
    """
    already = set(
        (
            await session.execute(
                select(RevisionCard.recall_item_id).where(
                    RevisionCard.student_id == student_id,
                    RevisionCard.recall_item_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    stmt = select(RecallItem).where(RecallItem.chapter_id == chapter_id)
    if kind:
        stmt = stmt.where(RecallItem.kind == kind)
    items = (await session.execute(stmt.order_by(RecallItem.created_at))).scalars().all()

    added = 0
    for item in items:
        if added >= limit:
            break
        if item.id in already:
            continue
        session.add(
            RevisionCard(
                student_id=student_id,
                recall_item_id=item.id,
                chapter_id=item.chapter_id,
                concept_id=item.concept_id,
                source=item.kind,
                front=item.prompt,
                next_due_on=date.today(),
            )
        )
        added += 1
    await session.flush()
    return added


def answer_matches(given: str, answer: str) -> bool:
    """Forgiving comparison for a typed cloze answer.

    A student who writes "chlorophyll a" for "Chlorophyll a" knows the biology,
    and marking that wrong teaches them to distrust the tool. Case, surrounding
    punctuation and internal whitespace are all ignored; the letters are not.
    """
    def norm(s: str) -> str:
        return " ".join(s.lower().replace("-", " ").split()).strip(".,;:()[]'\"")

    return bool(given) and norm(given) == norm(answer)
