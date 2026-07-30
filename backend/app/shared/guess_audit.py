"""What guessing actually cost, in marks and in minutes.

Lives in `shared` rather than in either module because two of them need it and
modules never import each other: **analytics** shows the lifetime figure on
Progress, **assessment** shows the per-paper figure on a CBT report. The maths
is identical, so it belongs in one place.

The evaluator already flags an attempt as a likely guess — answered far faster
than the question warrants, or self-reported as unsure. Nothing has ever
surfaced the bill. Two numbers make it concrete:

* **Marks.** Under +4/-1 a guess pays only above 20% accuracy. Below it,
  skipping literally scores better, and most students guess well below.
* **Minutes.** Even a break-even guess costs time that could have gone to a
  question the student could actually do. That is usually the larger loss, and
  it is completely invisible in a score.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attempt, Evaluation

# Break-even accuracy under NEET's +4 / -1. Below this, not attempting scores
# better than attempting.
BREAK_EVEN_ACCURACY = 0.20
MARKS_CORRECT = 4
MARKS_INCORRECT = -1

# Below this many guesses the figures are noise and the verdict is withheld.
MIN_GUESSES_FOR_VERDICT = 5


def guess_verdict(total: int, correct: int, marks: int, seconds: int) -> dict | None:
    """One sentence a student can act on, or nothing.

    Deliberately not scolding. Guessing is a rational strategy above the
    break-even; the job here is to show the student where *their* line is, not
    to tell them off for crossing it.
    """
    if total < MIN_GUESSES_FOR_VERDICT:
        return None
    minutes = round(seconds / 60)
    accuracy = round(100 * correct / total)

    if marks < 0:
        return {
            "code": "guessing_costs",
            "severity": "high",
            "title": f"Guessing cost you {abs(marks)} marks",
            "detail": (
                f"You guessed on {total} questions and got {correct} right ({accuracy}%). "
                "Under +4/−1 you need 20% just to break even. Leaving those blank would have "
                f"scored {abs(marks)} marks better"
                + (f", and saved {minutes} minutes." if minutes >= 2 else ".")
            ),
        }
    if minutes >= 8:
        return {
            "code": "guessing_costs_time",
            "severity": "medium",
            "title": f"{minutes} minutes went into guesses",
            "detail": (
                f"Your {total} guesses netted {marks} marks — roughly break-even — but they took "
                f"{minutes} minutes. That time is worth more on questions you can actually do."
            ),
        }
    return {
        "code": "guessing_pays",
        "severity": "good",
        "title": f"Your guessing is net positive (+{marks})",
        "detail": (
            f"{accuracy}% of your guesses land, comfortably above the 20% break-even. When you "
            "can eliminate even one option, attempting is the right call."
        ),
    }


async def guess_audit(
    session: AsyncSession,
    student_id: uuid.UUID,
    *,
    mock_attempt_id: uuid.UUID | None = None,
) -> dict:
    """Lifetime audit, or a single paper's when `mock_attempt_id` is given."""
    stmt = (
        select(
            func.count(Attempt.id),
            func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
            func.coalesce(func.sum(Attempt.time_taken_seconds), 0),
        )
        .select_from(Attempt)
        .join(Evaluation, Evaluation.attempt_id == Attempt.id)
        .where(
            Attempt.student_id == student_id,
            Evaluation.is_likely_guess.is_(True),
            # A skipped question is not a guess — it cost nothing and is not a
            # decision to second-guess.
            Attempt.selected_option_id.is_not(None),
        )
    )
    if mock_attempt_id is not None:
        stmt = stmt.where(Attempt.mock_attempt_id == mock_attempt_id)

    total, correct, seconds = (await session.execute(stmt)).one()
    total, correct, seconds = int(total or 0), int(correct or 0), int(seconds or 0)
    marks = correct * MARKS_CORRECT + (total - correct) * MARKS_INCORRECT

    return {
        "guesses": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else None,
        "marks_from_guessing": marks,
        "minutes_spent": round(seconds / 60, 1),
        "break_even_accuracy": BREAK_EVEN_ACCURACY,
        # Skipping scores zero. If guessing nets less than that, the guesses were
        # worse than leaving the questions blank.
        "better_to_skip": total >= MIN_GUESSES_FOR_VERDICT and marks < 0,
        "verdict": guess_verdict(total, correct, marks, seconds),
    }
