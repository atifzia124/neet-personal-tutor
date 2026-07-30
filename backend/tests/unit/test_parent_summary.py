"""The weekly note a parent reads.

Templated from observed facts rather than generated, because a fluent paragraph
about someone's child is exactly where invention does damage — and there is
nothing here a template cannot say.

What the tests pin is tone and ordering as much as content. A parent reading
this on a phone will act on the first sentence, so the first sentence has to be
the one they can do something about tonight.
"""

from __future__ import annotations

from app.modules.parent.insights import compose_summary

BUSY = {"questions": 180, "correct": 130, "accuracy": 0.72, "active_days": 6, "study_minutes": 210}
QUIET = {"questions": 20, "correct": 12, "accuracy": 0.60, "active_days": 2, "study_minutes": 25}
NOTHING = {"questions": 0, "correct": 0, "accuracy": None, "active_days": 0, "study_minutes": 0}
BAND = {"low": 250, "high": 310, "out_of": 360}


def test_a_missed_test_is_the_first_thing_said() -> None:
    """It is the only item on the page a conversation at home can fix tonight.
    An accuracy trend is not."""
    lines = compose_summary(
        "Priya",
        BUSY,
        BUSY,
        "steady",
        [{"title": "Sunday Mock 3"}],
        BAND,
    )
    assert "missed" in lines[0]
    assert "Sunday Mock 3" in lines[0]


def test_a_week_with_no_practice_says_so_plainly_and_stops() -> None:
    """No filler statistics about zero, and no lecture. One sentence."""
    lines = compose_summary("Priya", NOTHING, BUSY, None, [], BAND)
    assert len(lines) == 1
    assert "did not practise" in lines[0]


def test_the_band_is_described_as_a_range_not_a_prediction() -> None:
    """The wording is load-bearing: this is the number a parent repeats to their
    child, and NEET 2027 normalises across ~20 shifts."""
    lines = compose_summary("Priya", BUSY, BUSY, "steady", [], BAND)
    text = " ".join(lines)
    assert "250" in text and "310" in text
    assert "range, not a prediction" in text
    assert "shifts" in text


def test_no_band_asks_for_a_full_length_paper_rather_than_guessing() -> None:
    lines = compose_summary("Priya", QUIET, QUIET, None, [], None)
    text = " ".join(lines)
    assert "Not enough practice" in text
    assert "full-length" in text


def test_a_quiet_week_is_named_without_scolding() -> None:
    lines = compose_summary("Priya", QUIET, BUSY, None, [], BAND)
    text = " ".join(lines)
    assert "Fewer days" in text
    assert "Consistency matters" in text
    # Tone check: no blame words aimed at the child.
    for word in ("lazy", "failed", "poor", "bad", "must", "should be ashamed"):
        assert word not in text.lower()


def test_a_dip_is_framed_as_one_week_not_a_verdict() -> None:
    """A parent who reads "declining" acts on a single week of noise."""
    lines = compose_summary("Priya", QUIET, BUSY, "slipping", [], BAND)
    text = " ".join(lines)
    assert "down on last week" in text
    assert "One week is not a pattern" in text


def test_improvement_is_stated_without_inflation() -> None:
    lines = compose_summary("Priya", BUSY, QUIET, "improving", [], BAND)
    assert any("up on last week" in line for line in lines)


def test_the_note_uses_the_childs_first_name() -> None:
    lines = compose_summary("Priya", BUSY, BUSY, "steady", [], BAND)
    assert lines[0].startswith("Priya")
