"""Readiness analytics: the confidence quadrant and marks at risk.

Two derivations that answer the questions a serious aspirant actually asks, and
that an accuracy percentage cannot:

**"What do I believe that is wrong?"** — the confidence quadrant. Splitting
every attempt by whether the student was *sure* before the answer was revealed
turns one number into four, and the four need different remedies:

    sure   + correct  -> mastered; stop practising, just revise
    sure   + wrong    -> DANGEROUS: a false belief held confidently
    unsure + correct  -> fragile; right for now, not solid
    unsure + wrong    -> a plain gap; needs teaching, not more questions

A student with 30 sure-and-wrong items is in far more trouble than one with 60
unsure-and-wrong, and today both look identical in "62% accuracy". Nothing else
in the product surfaces this, and the field has been collected all along.

**"Where do I spend my next hour?"** — marks at risk. Mastery percentages are
the wrong ranking because chapters are not worth the same: 60% in a 4-mark
chapter matters less than 85% in a 20-mark one. Marks at risk is
`weightage x (1 - mastery)` — the marks the student would lose if the exam were
tomorrow — and sorting by it answers "what next" directly.

Both are deterministic and LLM-free, per the roadmap guardrail that prediction
and scheduling stay explainable.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attempt,
    Chapter,
    Concept,
    Question,
)
from app.shared.guess_audit import guess_audit
from app.shared.marks_at_risk import chapter_risk

# `self_confidence` is a 1-5 scale on `Attempt`. The practice UI commits either
# "I'm sure" (5) or "Not sure" (2); anything at or below this threshold counts as
# not-confident, which also matches how the evaluator reads low confidence.
SURE_THRESHOLD = 3

# Below this many confidence-tagged attempts the quadrant is noise, and telling a
# student they hold "two dangerous misconceptions" off four data points is worse
# than telling them nothing.
MIN_ATTEMPTS_FOR_QUADRANT = 10


@dataclass(frozen=True, slots=True)
class Quadrant:
    sure_correct: int
    sure_wrong: int
    unsure_correct: int
    unsure_wrong: int

    @property
    def total(self) -> int:
        return self.sure_correct + self.sure_wrong + self.unsure_correct + self.unsure_wrong


def quadrant_insight(q: Quadrant) -> dict | None:
    """The one sentence worth putting on screen, or None if there isn't one.

    Ordered by how much the student stands to gain from acting on it, not by
    which number is largest.
    """
    if q.total < MIN_ATTEMPTS_FOR_QUADRANT:
        return None

    sure_total = q.sure_correct + q.sure_wrong
    unsure_total = q.unsure_correct + q.unsure_wrong

    # A confident wrong answer is the most expensive kind: the student will not
    # revise it, because they don't know it's wrong.
    if sure_total >= 5 and q.sure_wrong / sure_total >= 0.20:
        pct = round(100 * q.sure_wrong / sure_total)
        return {
            "code": "dangerous_misconceptions",
            "severity": "high",
            "title": f"{q.sure_wrong} answers you were sure about were wrong",
            "detail": (
                f"That's {pct}% of the questions you felt confident on. These are the most "
                "expensive mistakes you can make, because you won't revise something you "
                "believe you already know. Start here, not with the topics that feel hard."
            ),
        }

    # Right answers that were guesses look like mastery in an accuracy figure.
    if unsure_total >= 5 and q.unsure_correct / max(1, q.total) >= 0.25:
        return {
            "code": "fragile_knowledge",
            "severity": "medium",
            "title": f"{q.unsure_correct} correct answers you weren't sure about",
            "detail": (
                "Right, but not solid — this is the part of your score that collapses under "
                "exam pressure. Treat these as unlearned and give them another pass."
            ),
        }

    if sure_total and q.sure_correct / sure_total >= 0.95 and sure_total >= 20:
        accuracy = round(100 * q.sure_correct / sure_total)
        return {
            "code": "calibrated",
            "severity": "good",
            "title": "Your confidence is well calibrated",
            "detail": (
                f"When you say you're sure, you're right {accuracy}% of the time. That's worth "
                "knowing on exam day: trust it, and skip what you genuinely can't place."
            ),
        }
    return None


def expected_marks_per_attempt(correct: int, total: int, *, marks_correct: int = 4,
                               marks_incorrect: int = -1) -> float | None:
    """Expected marks from attempting a question at this accuracy.

    The whole of NEET attempt strategy is this one number. Break-even under
    +4/-1 is 20% accuracy — but the figure that matters to a student is their
    own, split by how confident they felt.
    """
    if not total:
        return None
    p = correct / total
    return round(p * marks_correct + (1 - p) * marks_incorrect, 2)


class ReadinessService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------ confidence quadrant
    async def quadrant(self, student_id: uuid.UUID) -> dict:
        rows = (
            await self._session.execute(
                select(
                    Attempt.self_confidence >= SURE_THRESHOLD,
                    Attempt.is_correct,
                    func.count(Attempt.id),
                )
                .where(
                    Attempt.student_id == student_id,
                    Attempt.self_confidence.is_not(None),
                )
                .group_by(Attempt.self_confidence >= SURE_THRESHOLD, Attempt.is_correct)
            )
        ).all()

        buckets = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
        for sure, correct, n in rows:
            buckets[(bool(sure), bool(correct))] = int(n)

        q = Quadrant(
            sure_correct=buckets[(True, True)],
            sure_wrong=buckets[(True, False)],
            unsure_correct=buckets[(False, True)],
            unsure_wrong=buckets[(False, False)],
        )
        sure_total = q.sure_correct + q.sure_wrong
        unsure_total = q.unsure_correct + q.unsure_wrong

        return {
            "sure_correct": q.sure_correct,
            "sure_wrong": q.sure_wrong,
            "unsure_correct": q.unsure_correct,
            "unsure_wrong": q.unsure_wrong,
            "tagged_attempts": q.total,
            "min_attempts": MIN_ATTEMPTS_FOR_QUADRANT,
            # Accuracy *conditional on confidence* — the input to attempt strategy.
            "sure_accuracy": round(q.sure_correct / sure_total, 4) if sure_total else None,
            "unsure_accuracy": (
                round(q.unsure_correct / unsure_total, 4) if unsure_total else None
            ),
            "expected_marks_when_sure": expected_marks_per_attempt(q.sure_correct, sure_total),
            "expected_marks_when_unsure": expected_marks_per_attempt(
                q.unsure_correct, unsure_total
            ),
            "insight": quadrant_insight(q),
        }

    # ---------------------------------------------------------- marks at risk
    async def marks_at_risk(self, student_id: uuid.UUID, limit: int = 12) -> dict:
        """Per chapter: the marks this student would lose if the exam were today.

        The ranking itself lives in `app.shared.marks_at_risk` because the exam
        builder uses it too — a "targeted at your weak areas" paper must pick
        the same chapters this dashboard calls weak.
        """
        chapters = await chapter_risk(self._session, student_id)
        total_weight = sum(c["weightage_marks"] for c in chapters)
        total_risk = sum(c["marks_at_risk"] for c in chapters)
        return {
            "total_marks_at_risk": round(total_risk, 1),
            "total_weightage": total_weight,
            "secured_marks": round(total_weight - total_risk, 1),
            "chapters": chapters[:limit],
        }

    # ------------------------------------------------------------ combined
    async def readiness(self, student_id: uuid.UUID) -> dict:
        return {
            "quadrant": await self.quadrant(student_id),
            "marks_at_risk": await self.marks_at_risk(student_id),
            "guess_audit": await guess_audit(self._session, student_id),
        }


async def sure_but_wrong_concepts(
    session: AsyncSession, student_id: uuid.UUID, limit: int = 6
) -> list[dict]:
    """Concepts where the student was confident and wrong, most frequent first.

    This is the actual worklist behind the "dangerous misconceptions" headline —
    a number without a list of what to fix is just anxiety.
    """
    rows = (
        await session.execute(
            select(Concept.id, Concept.title, Chapter.title, func.count(Attempt.id))
            .select_from(Attempt)
            .join(Question, Question.id == Attempt.question_id)
            .join(Concept, Concept.id == Question.concept_id)
            .join(Chapter, Chapter.id == Concept.chapter_id)
            .where(
                Attempt.student_id == student_id,
                Attempt.is_correct.is_(False),
                Attempt.self_confidence >= SURE_THRESHOLD,
            )
            .group_by(Concept.id, Concept.title, Chapter.title)
            .order_by(func.count(Attempt.id).desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "concept_id": str(cid),
            "concept": concept_title,
            "chapter": chapter_title,
            "confident_errors": int(n),
        }
        for cid, concept_title, chapter_title, n in rows
    ]
