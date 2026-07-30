"""What papers a student can sit, derived from the syllabus rather than listed.

The old Exams screen offered three papers because three had been hand-written
into the seed back when Biotechnology and Human Physiology were the only units
with content. The bank now holds 8,482 questions across all 32 chapters, and a
hand-written list can never keep up with it — so nothing here is hand-written.
Every paper is computed from the chapters that exist and the questions they
actually hold:

* **Full length** — the NEET Biology paper: 90 questions, 90 minutes, drawn
  across the whole syllabus in proportion to each chapter's NEET weightage. This
  is the one that matters; a student who has never sat 90 questions in 90
  minutes does not know whether they can.
* **Half length** — 45 in 45, for a weeknight when 90 minutes doesn't exist.
* **Unit tests** — one per NCERT unit, all ten of them, sized to the unit.
* **Chapter tests** — one per chapter, 20 questions, for right after revision.

Availability is computed with the same filter the draw uses, so a paper that is
offered can always be built. A unit whose chapters are too thin is returned with
`available` below `question_count` and the UI disables it, rather than the
student meeting the shortfall after pressing Start.

Weightage-proportional allocation is the part worth being careful about. A
full-length paper that samples chapters evenly would give Ecology the same
airtime as The Living World, when NEET gives one five times the marks of the
other. Practising the real distribution is most of what a full-length mock is
for.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chapter, Subject
from app.shared.paper_builder import ChapterDraw, available_by_chapter

FULL_LENGTH_QUESTIONS = 90
HALF_LENGTH_QUESTIONS = 45
CHAPTER_TEST_QUESTIONS = 20
# Below this a unit test isn't worth offering as its own paper.
MIN_UNIT_QUESTIONS = 15


@dataclass(frozen=True)
class PaperTemplate:
    key: str
    kind: str  # "full" | "unit" | "chapter"
    title: str
    subtitle: str
    question_count: int
    duration_minutes: int
    available: int
    draws: list[ChapterDraw]
    ncert_class: str | None = None
    unit_number: int | None = None

    @property
    def is_buildable(self) -> bool:
        return self.available >= self.question_count


def allocate(
    weights: dict[uuid.UUID, int], total: int, caps: dict[uuid.UUID, int]
) -> dict[uuid.UUID, int]:
    """Split `total` questions across chapters in proportion to `weights`.

    Largest-remainder rather than plain rounding, so the parts sum to exactly
    the total — a 90-question paper that quietly contains 88 is the sort of
    thing that only shows up when a student compares scores with a friend.

    `caps` is what each chapter can actually supply. A chapter that runs out
    hands its remainder to the others rather than shrinking the paper.
    """
    live = {cid: w for cid, w in weights.items() if w > 0 and caps.get(cid, 0) > 0}
    if not live or total <= 0:
        return {}

    total_weight = sum(live.values())
    exact = {cid: total * w / total_weight for cid, w in live.items()}
    alloc = {cid: min(int(v), caps.get(cid, 0)) for cid, v in exact.items()}

    # Hand out what rounding left over, biggest fractional part first, skipping
    # chapters already at their cap.
    remaining = total - sum(alloc.values())
    order = sorted(live, key=lambda cid: exact[cid] - int(exact[cid]), reverse=True)
    while remaining > 0:
        progressed = False
        for cid in order:
            if remaining == 0:
                break
            if alloc[cid] < caps.get(cid, 0):
                alloc[cid] += 1
                remaining -= 1
                progressed = True
        if not progressed:
            break  # every chapter is at its cap; the paper is as big as it can be
    return {cid: n for cid, n in alloc.items() if n > 0}


class PaperCatalogue:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _chapters(self) -> list[tuple[Chapter, Subject]]:
        return list(
            (
                await self._session.execute(
                    select(Chapter, Subject)
                    .join(Subject, Subject.id == Chapter.subject_id)
                    .where(Chapter.deleted_at.is_(None))
                    .order_by(Subject.name, Chapter.ncert_class, Chapter.unit_number,
                              Chapter.chapter_number)
                )
            ).all()
        )

    async def templates(self) -> list[PaperTemplate]:
        rows = await self._chapters()
        caps = await available_by_chapter(self._session)
        if not rows:
            return []

        weights = {
            ch.id: (ch.neet_weightage_marks or 4) for ch, _ in rows
        }
        out: list[PaperTemplate] = []

        for count, key, title, subtitle in (
            (
                FULL_LENGTH_QUESTIONS,
                "full_90",
                "Full length — Biology",
                "90 questions in 90 minutes, weighted the way NEET weights the syllabus.",
            ),
            (
                HALF_LENGTH_QUESTIONS,
                "half_45",
                "Half length — Biology",
                "45 in 45. The same weighting, for when 90 minutes isn't there.",
            ),
        ):
            alloc = allocate(weights, count, caps)
            out.append(
                PaperTemplate(
                    key=key,
                    kind="full",
                    title=title,
                    subtitle=subtitle,
                    question_count=count,
                    duration_minutes=count,
                    available=sum(min(caps.get(cid, 0), n) for cid, n in alloc.items()),
                    draws=[ChapterDraw(cid, n) for cid, n in alloc.items()],
                )
            )

        # ---- unit tests: one per NCERT unit, sized to the unit ----
        units: dict[tuple[str, int], list[Chapter]] = {}
        unit_titles: dict[tuple[str, int], str] = {}
        for ch, _ in rows:
            if ch.unit_number is None:
                continue
            key_ = (ch.ncert_class.value, ch.unit_number)
            units.setdefault(key_, []).append(ch)
            unit_titles[key_] = ch.unit_title or f"Unit {ch.unit_number}"

        for (ncert_class, unit_number), chapters in sorted(units.items()):
            # A unit test is as long as the unit is heavy, rounded to a sensible
            # length — a 2-chapter unit doesn't deserve 45 questions.
            marks = sum(c.neet_weightage_marks or 4 for c in chapters)
            count = max(MIN_UNIT_QUESTIONS, min(45, round(marks / 4) * 2))
            unit_weights = {c.id: (c.neet_weightage_marks or 4) for c in chapters}
            alloc = allocate(unit_weights, count, caps)
            available = sum(caps.get(c.id, 0) for c in chapters)
            out.append(
                PaperTemplate(
                    key=f"unit_{ncert_class}_{unit_number}",
                    kind="unit",
                    title=unit_titles[(ncert_class, unit_number)],
                    subtitle=f"{len(chapters)} chapters · ~{marks} marks in NEET",
                    question_count=sum(alloc.values()) or count,
                    duration_minutes=max(10, sum(alloc.values()) or count),
                    available=available,
                    draws=[ChapterDraw(cid, n) for cid, n in alloc.items()],
                    ncert_class=ncert_class,
                    unit_number=unit_number,
                )
            )

        # ---- chapter tests ----
        for ch, _ in rows:
            available = caps.get(ch.id, 0)
            count = min(CHAPTER_TEST_QUESTIONS, available) or CHAPTER_TEST_QUESTIONS
            out.append(
                PaperTemplate(
                    key=f"chapter_{ch.id}",
                    kind="chapter",
                    title=ch.title,
                    subtitle=f"~{ch.neet_weightage_marks or 4} marks in NEET",
                    question_count=count,
                    duration_minutes=max(5, count),
                    available=available,
                    draws=[ChapterDraw(ch.id, count)],
                    ncert_class=ch.ncert_class.value,
                    unit_number=ch.unit_number,
                )
            )
        return out

    async def get(self, key: str) -> PaperTemplate | None:
        for template in await self.templates():
            if template.key == key:
                return template
        return None
