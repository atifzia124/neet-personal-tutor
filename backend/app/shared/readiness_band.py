"""A score band, never a predicted score.

Students and parents ask for one number. Competitors show one. It is the single
most requested feature in this category, and shipping it would be dishonest for
three separate reasons, each sufficient on its own:

1. **NEET 2027 runs ~20 shifts with percentile normalisation.** A raw score is
   normalised against the shift a student happens to sit. Nobody — including
   NTA, before the exam — can map performance to a final score.
2. **The evidence is thin.** A student who has answered 300 questions on a
   practice app has told us something real but noisy. Presenting it to the
   precision of a single mark implies a confidence nothing here supports.
3. **It gets screenshotted.** "Aarambh said 620" survives the caveat by about
   four seconds, and when the real result is 540 the product is the thing that
   lied — not the model that was uncertain.

So this returns a **band with an explicit width**, and the width is the point:
it is wide when we know little and narrows as evidence accumulates. A student
watching the band narrow is watching their own certainty increase, which is a
truer and more motivating signal than a number that jitters by 40 marks a week.

The band is built from what has actually been observed — accuracy per chapter,
weighted by what each chapter is worth in NEET — rather than from a model
fitted to outcomes we do not have. When someone asks how it was calculated, the
answer is arithmetic, not "the model decided".
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attempt, Chapter, Concept, Question

# NEET Biology: 90 questions, 4 marks each.
BIOLOGY_MARKS = 360

# Below this the band is not shown at all. A dozen questions is a mood, not
# evidence, and a 200-mark-wide band is not information either.
MIN_ATTEMPTS_FOR_BAND = 60

# The band never claims to be tighter than this. Even with thousands of
# attempts, shift normalisation and exam-day variance are real and unmodelled;
# a ±10 band would be false precision dressed as rigour.
MIN_HALF_WIDTH_MARKS = 25
MAX_HALF_WIDTH_MARKS = 90


@dataclass(frozen=True)
class ReadinessBand:
    low: int
    high: int
    out_of: int
    attempts: int
    # What would have to happen for the band to narrow — shown to the student,
    # because a band that just sits there is discouraging while a band with a
    # stated route to narrowing is a goal.
    narrows_at: int | None
    basis: str

    @property
    def width(self) -> int:
        return self.high - self.low


def half_width_for(attempts: int) -> int:
    """How uncertain we should admit to being, given this much evidence.

    Shrinks with the square root of the sample — the standard error's shape —
    then clamped. Not a confidence interval and not presented as one: it is an
    honest statement that more evidence means less uncertainty, without
    borrowing statistical authority the underlying data doesn't earn.
    """
    if attempts <= 0:
        return MAX_HALF_WIDTH_MARKS
    scaled = MAX_HALF_WIDTH_MARKS / math.sqrt(max(1.0, attempts / MIN_ATTEMPTS_FOR_BAND))
    return int(max(MIN_HALF_WIDTH_MARKS, min(MAX_HALF_WIDTH_MARKS, round(scaled))))


async def readiness_band(
    session: AsyncSession, student_id: uuid.UUID
) -> ReadinessBand | None:
    """The student's current Biology band, or None when evidence is too thin.

    Returning None rather than a very wide band is deliberate: "not enough
    evidence yet, sit a full-length paper" is a useful instruction, while
    "somewhere between 140 and 320" is noise wearing a number's clothes.
    """
    rows = (
        await session.execute(
            select(
                Chapter.neet_weightage_marks,
                func.count(Attempt.id),
                func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
            )
            .select_from(Attempt)
            .join(Question, Question.id == Attempt.question_id)
            .join(Concept, Concept.id == Question.concept_id)
            .join(Chapter, Chapter.id == Concept.chapter_id)
            .where(Attempt.student_id == student_id, Attempt.is_correct.is_not(None))
            .group_by(Chapter.id, Chapter.neet_weightage_marks)
        )
    ).all()

    total_attempts = sum(int(n or 0) for _, n, _ in rows)
    if total_attempts < MIN_ATTEMPTS_FOR_BAND:
        return None

    # Weighted accuracy: a chapter counts for what NEET pays for it, not for how
    # many questions the student happened to answer in it. Otherwise a student
    # who drilled one easy 4-mark chapter 300 times would look ready.
    earned = 0.0
    available = 0
    unseen_weight = 0
    for weightage, attempts, correct in rows:
        weight = int(weightage or 4)
        attempts = int(attempts or 0)
        if attempts == 0:
            unseen_weight += weight
            continue
        earned += weight * ((correct or 0) / attempts)
        available += weight

    if available == 0:
        return None

    # Chapters never attempted are not evidence of anything, so they are held
    # out of the centre rather than scored as zero — but they *do* widen the
    # band, because an unseen quarter of the syllabus is real uncertainty.
    accuracy = earned / available
    centre = accuracy * BIOLOGY_MARKS

    half = half_width_for(total_attempts)
    coverage = available / (available + unseen_weight) if (available + unseen_weight) else 1.0
    half = int(min(MAX_HALF_WIDTH_MARKS, round(half / max(0.5, coverage))))

    low = max(0, int(round(centre - half)))
    high = min(BIOLOGY_MARKS, int(round(centre + half)))

    # The next milestone at which the band visibly tightens.
    narrows_at: int | None = None
    for milestone in (120, 250, 500, 1000, 2000):
        if total_attempts < milestone and half_width_for(milestone) < half:
            narrows_at = milestone
            break

    return ReadinessBand(
        low=low,
        high=high,
        out_of=BIOLOGY_MARKS,
        attempts=total_attempts,
        narrows_at=narrows_at,
        basis=(
            f"Weighted accuracy across {round(coverage * 100)}% of the Biology "
            f"syllabus, from {total_attempts} answered questions. "
            "A band, not a prediction — NEET 2027 normalises across ~20 shifts, "
            "so no one can convert practice into a final score."
        ),
    )
