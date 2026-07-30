"""The readiness band — a refusal to predict, made precise.

Students and parents want one number. This returns a range instead, and the
tests below pin the properties that make that range honest rather than merely
vague:

* it **widens when evidence is thin** and narrows as it accumulates
* it **never claims precision it cannot have**, whatever the sample size
* it **refuses to appear at all** below the point where a range would be noise

The failure this guards against is not a crash. It is a band quietly tightening
to ±10 marks on a large sample and being read as a prediction — at which point
the product has made a promise about an exam that normalises across ~20 shifts.
"""

from __future__ import annotations

from app.shared.readiness_band import (
    MAX_HALF_WIDTH_MARKS,
    MIN_ATTEMPTS_FOR_BAND,
    MIN_HALF_WIDTH_MARKS,
    half_width_for,
)


def test_more_evidence_gives_a_tighter_band() -> None:
    widths = [half_width_for(n) for n in (60, 120, 250, 500, 1000)]
    assert widths == sorted(widths, reverse=True)
    assert widths[0] > widths[-1]


def test_the_band_never_gets_narrower_than_the_floor() -> None:
    """Shift normalisation and exam-day variance are real and unmodelled. A ±5
    band on 50,000 attempts would be false precision wearing a lab coat."""
    for n in (1_000, 10_000, 1_000_000):
        assert half_width_for(n) >= MIN_HALF_WIDTH_MARKS


def test_no_evidence_gives_the_widest_band() -> None:
    assert half_width_for(0) == MAX_HALF_WIDTH_MARKS
    assert half_width_for(1) == MAX_HALF_WIDTH_MARKS


def test_the_band_is_wide_where_it_first_appears() -> None:
    """At the threshold the honest answer is still "we barely know" — the band
    should look uncertain, because it is."""
    assert half_width_for(MIN_ATTEMPTS_FOR_BAND) >= 60


def test_width_is_monotonic_and_never_negative() -> None:
    previous = MAX_HALF_WIDTH_MARKS + 1
    for n in range(0, 3000, 37):
        width = half_width_for(n)
        assert 0 < width <= MAX_HALF_WIDTH_MARKS
        assert width <= previous
        previous = width
