"""Guess-audit verdicts and revision-card scheduling.

Both are shown to a student as advice — one about whether to attempt a question
in the real exam, the other about when a line comes back — so the arithmetic and
the thresholds both need pinning.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.db.models import RevisionCard
from app.shared.guess_audit import MIN_GUESSES_FOR_VERDICT, guess_verdict
from app.shared.revision_cards import schedule_card


# ------------------------------------------------------------- guess verdict
def test_no_verdict_on_a_handful_of_guesses() -> None:
    """Four guesses is not evidence of a strategy problem."""
    assert guess_verdict(total=4, correct=0, marks=-4, seconds=120) is None


def test_losing_marks_to_guessing_is_flagged_with_the_cost() -> None:
    # 12 guesses, 2 right: 2*4 - 10 = -2
    v = guess_verdict(total=12, correct=2, marks=-2, seconds=540)
    assert v is not None
    assert v["code"] == "guessing_costs"
    assert v["severity"] == "high"
    assert "2 marks" in v["title"]
    assert "9 minutes" in v["detail"]  # the time cost is named too


def test_break_even_guessing_is_judged_on_time_instead() -> None:
    """At break-even the marks say nothing, but the minutes still do."""
    v = guess_verdict(total=10, correct=2, marks=0, seconds=600)
    assert v is not None
    assert v["code"] == "guessing_costs_time"
    assert "10 minutes" in v["title"]


def test_profitable_guessing_is_endorsed_not_scolded() -> None:
    """Guessing above break-even is correct play and should be said so."""
    v = guess_verdict(total=10, correct=6, marks=20, seconds=180)
    assert v is not None
    assert v["code"] == "guessing_pays"
    assert v["severity"] == "good"


def test_threshold_constant_matches_the_verdict_gate() -> None:
    assert guess_verdict(total=MIN_GUESSES_FOR_VERDICT - 1, correct=0, marks=-4, seconds=60) is None
    assert guess_verdict(total=MIN_GUESSES_FOR_VERDICT, correct=0, marks=-5, seconds=60) is not None


# ---------------------------------------------------------- card scheduling
def _card(**kw) -> RevisionCard:
    base = {
        "ease_factor": 2.5,
        "interval_days": 0,
        "review_count": 0,
        "lapses": 0,
        "next_due_on": date.today(),
        "front": "x",
    }
    base.update(kw)
    return RevisionCard(**base)


def test_first_good_recall_returns_tomorrow() -> None:
    c = schedule_card(_card(), quality=4)
    assert c.interval_days == 1
    assert c.next_due_on == date.today() + timedelta(days=1)
    assert c.review_count == 1


def test_second_good_recall_jumps_to_six_days() -> None:
    c = schedule_card(_card(review_count=1, interval_days=1), quality=4)
    assert c.interval_days == 6


def test_intervals_grow_by_ease_after_that() -> None:
    c = schedule_card(_card(review_count=2, interval_days=6, ease_factor=2.5), quality=5)
    assert c.interval_days > 6


def test_forgetting_sends_the_card_back_to_tomorrow_and_counts_a_lapse() -> None:
    """A forgotten line is the whole point of the queue — it must come back
    immediately, and the lapse is worth recording."""
    c = schedule_card(_card(review_count=5, interval_days=30), quality=1)
    assert c.interval_days == 1
    assert c.next_due_on == date.today() + timedelta(days=1)
    assert c.lapses == 1


def test_ease_never_falls_below_the_floor() -> None:
    """Without a floor, a few bad reviews trap a card at a one-day interval
    forever and the queue fills with items the student will never clear."""
    c = _card(ease_factor=1.3)
    for _ in range(5):
        schedule_card(c, quality=0)
    assert float(c.ease_factor) >= 1.3


def test_quality_is_clamped_to_the_sm2_range() -> None:
    c = schedule_card(_card(), quality=99)
    assert c.review_count == 1
    assert c.interval_days == 1
