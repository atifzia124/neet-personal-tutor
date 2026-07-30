"""Readiness analytics — the confidence quadrant and attempt-strategy maths.

These numbers are shown to a student as advice about what to study and whether
to attempt a question in the real exam, so the arithmetic has to be right and
the thresholds have to hold.
"""

from __future__ import annotations

from app.modules.analytics.readiness import (
    MIN_ATTEMPTS_FOR_QUADRANT,
    Quadrant,
    expected_marks_per_attempt,
    quadrant_insight,
)


def _q(sc: int = 0, sw: int = 0, uc: int = 0, uw: int = 0) -> Quadrant:
    return Quadrant(sure_correct=sc, sure_wrong=sw, unsure_correct=uc, unsure_wrong=uw)


# ------------------------------------------------------------ expected marks
def test_break_even_under_neet_marking_is_twenty_percent() -> None:
    """+4 / -1 means one right in five breaks even. This is the number the whole
    of attempt strategy turns on, so pin it."""
    assert expected_marks_per_attempt(1, 5) == 0.0
    assert expected_marks_per_attempt(1, 4) > 0  # 25% -> worth attempting
    assert expected_marks_per_attempt(1, 10) < 0  # 10% -> worth skipping


def test_expected_marks_handles_no_data() -> None:
    assert expected_marks_per_attempt(0, 0) is None


def test_expected_marks_respects_a_different_marking_scheme() -> None:
    # No negative marking: attempting is always non-negative.
    assert expected_marks_per_attempt(1, 10, marks_correct=4, marks_incorrect=0) == 0.4


# ------------------------------------------------------------------ quadrant
def test_no_insight_until_there_is_enough_data() -> None:
    """Telling a student they hold dangerous misconceptions off four data points
    is worse than telling them nothing."""
    assert quadrant_insight(_q(sc=1, sw=2, uc=1, uw=1)) is None


def test_confident_errors_are_flagged_first_and_hardest() -> None:
    insight = quadrant_insight(_q(sc=10, sw=6, uc=4, uw=4))
    assert insight is not None
    assert insight["code"] == "dangerous_misconceptions"
    assert insight["severity"] == "high"
    assert "6 answers" in insight["title"]


def test_a_few_confident_errors_do_not_trip_the_alarm() -> None:
    """One slip in twenty is not a misconception problem; the threshold exists
    so the warning keeps meaning something."""
    insight = quadrant_insight(_q(sc=19, sw=1, uc=5, uw=5))
    assert insight is None or insight["code"] != "dangerous_misconceptions"


def test_lucky_correct_answers_are_called_fragile_not_mastered() -> None:
    insight = quadrant_insight(_q(sc=8, sw=1, uc=10, uw=6))
    assert insight is not None
    assert insight["code"] == "fragile_knowledge"


def test_a_well_calibrated_student_is_told_so() -> None:
    """The report has to be able to say something good, or students stop
    reading it — and calibration is genuinely useful on exam day."""
    insight = quadrant_insight(_q(sc=30, sw=1, uc=2, uw=2))
    assert insight is not None
    assert insight["code"] == "calibrated"
    assert insight["severity"] == "good"


def test_quadrant_total_counts_every_bucket() -> None:
    assert _q(sc=1, sw=2, uc=3, uw=4).total == 10
    assert _q(sc=1, sw=2, uc=3, uw=4).total >= MIN_ATTEMPTS_FOR_QUADRANT
