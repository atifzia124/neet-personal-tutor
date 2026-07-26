"""CBT behavioural report — derivation guards.

These are the numbers a student is shown after a bad mock, so they have to be
right. The derivation functions take primitives on purpose, so the maths is
testable without a database or an event stream.
"""

from __future__ import annotations

from app.modules.assessment.cbt_report import (
    QuestionTrace,
    build_findings,
    derive_change_ledger,
    derive_fatigue_blocks,
    derive_pacing,
    derive_palette_discipline,
    derive_section_pacing,
)

CORRECT = "opt-correct"
WRONG_A = "opt-wrong-a"
WRONG_B = "opt-wrong-b"


def _trace(**kwargs) -> QuestionTrace:  # type: ignore[no-untyped-def]
    base = {
        "question_id": kwargs.pop("question_id", "q1"),
        "display_order": kwargs.pop("display_order", 1),
        "section_key": kwargs.pop("section_key", "physics"),
        "visits": kwargs.pop("visits", 1),
        "total_ms": kwargs.pop("total_ms", 60_000),
        "correct_option_id": kwargs.pop("correct_option_id", CORRECT),
    }
    base.update(kwargs)
    return QuestionTrace(**base)


# ------------------------------------------------------- answer-change ledger
def test_change_ledger_classifies_every_transition() -> None:
    traces = [
        # right -> wrong: the expensive one
        _trace(question_id="a", commits=[CORRECT, WRONG_A], final_option_id=WRONG_A),
        # wrong -> right: the revisit that paid off
        _trace(question_id="b", commits=[WRONG_A, CORRECT], final_option_id=CORRECT),
        # wrong -> wrong: churn, no marks moved
        _trace(question_id="c", commits=[WRONG_A, WRONG_B], final_option_id=WRONG_B),
        # never changed
        _trace(question_id="d", commits=[CORRECT], final_option_id=CORRECT),
    ]
    ledger = derive_change_ledger(traces, marks_correct=4, marks_incorrect=-1)

    assert ledger["changes_total"] == 3
    assert ledger["changed_right_to_wrong"] == 1
    assert ledger["changed_wrong_to_right"] == 1
    assert ledger["changed_wrong_to_wrong"] == 1
    # a: +4 -> -1 = -5 | b: -1 -> +4 = +5 | c: -1 -> -1 = 0
    assert ledger["marks_delta_from_changes"] == 0


def test_change_ledger_prices_net_effect_not_intermediate_flapping() -> None:
    """A student who flips A -> B -> A ends where they started; the marks delta
    must reflect the final answer, not the churn along the way."""
    traces = [_trace(commits=[CORRECT, WRONG_A, CORRECT], final_option_id=CORRECT)]
    ledger = derive_change_ledger(traces, marks_correct=4, marks_incorrect=-1)

    assert ledger["changes_total"] == 2
    assert ledger["marks_delta_from_changes"] == 0


def test_clearing_an_answer_counts_as_a_change_costing_the_marks() -> None:
    traces = [_trace(commits=[CORRECT, None], final_option_id=None)]
    ledger = derive_change_ledger(traces, marks_correct=4, marks_incorrect=-1)

    assert ledger["changes_total"] == 1
    assert ledger["marks_delta_from_changes"] == -4  # +4 surrendered to 0


# ------------------------------------------------------------------- pacing
def test_pacing_separates_dead_time_from_productive_time() -> None:
    traces = [
        _trace(question_id="a", total_ms=40_000, final_option_id=CORRECT),
        _trace(question_id="b", total_ms=200_000, final_option_id=None),  # never answered
        _trace(question_id="c", total_ms=0, visits=0),  # never opened
    ]
    pacing = derive_pacing(traces)

    assert pacing["seen_count"] == 2  # the unopened question is not "seen"
    assert pacing["seconds_on_unanswered"] == 200
    assert pacing["avg_seconds_to_abandon"] == 200.0
    assert pacing["slowest_questions"][0]["seconds"] == 200


def test_pacing_is_safe_on_an_untouched_paper() -> None:
    pacing = derive_pacing([_trace(visits=0, total_ms=0)])
    assert pacing["avg_seconds_per_question"] is None
    assert pacing["avg_seconds_to_abandon"] is None


# -------------------------------------------------------- palette discipline
def test_palette_discipline_counts_orphans_and_thrash() -> None:
    traces = [
        _trace(
            question_id="a",
            was_marked=True,
            revisited_after_marking=True,
            final_option_id=CORRECT,
        ),
        _trace(question_id="b", was_marked=True, final_option_id=None),  # marked, never answered
        _trace(question_id="c", visits=4, final_option_id=None),  # thrash
        _trace(question_id="d", visits=4, final_option_id=CORRECT),  # revisited but resolved
    ]
    palette = derive_palette_discipline(traces)

    assert palette["marked_total"] == 2
    assert palette["marked_revisited"] == 1
    assert palette["marked_left_unanswered"] == 1
    assert palette["thrashed_questions"] == 1


# ------------------------------------------------------------------ fatigue
def test_fatigue_blocks_credit_a_question_to_the_block_it_was_decided_in() -> None:
    blocks = derive_fatigue_blocks(
        [
            _trace(question_id="a", final_option_id=CORRECT, decided_at_ms=5 * 60_000),
            _trace(question_id="b", final_option_id=WRONG_A, decided_at_ms=100 * 60_000),
            _trace(question_id="c", final_option_id=WRONG_A, decided_at_ms=175 * 60_000),
        ],
        duration_minutes=180,
    )

    assert len(blocks) == 6  # 180 minutes / 30
    assert blocks[0]["answered"] == 1 and blocks[0]["accuracy_pct"] == 100.0
    assert blocks[-1]["answered"] == 1 and blocks[-1]["accuracy_pct"] == 0.0


def test_fatigue_blocks_clamp_overrun_timestamps() -> None:
    """A client clock that overruns the duration must not create a phantom block."""
    blocks = derive_fatigue_blocks(
        [_trace(final_option_id=CORRECT, decided_at_ms=999 * 60_000)], duration_minutes=180
    )
    assert len(blocks) == 6
    assert blocks[-1]["answered"] == 1


# ------------------------------------------------------------ section pacing
def test_section_pacing_flags_the_section_that_ran_out_of_time() -> None:
    traces = [
        _trace(question_id=f"p{i}", section_key="physics", final_option_id=CORRECT)
        for i in range(5)
    ] + [
        _trace(question_id=f"z{i}", section_key="zoology", final_option_id=None) for i in range(5)
    ]
    sections = derive_section_pacing(traces)
    by_key = {s["section"]: s for s in sections}

    assert by_key["physics"]["answered"] == 5
    assert by_key["zoology"]["answered"] == 0
    assert by_key["zoology"]["accuracy_pct"] is None


# ----------------------------------------------------------------- findings
def _metrics(**overrides) -> dict:  # type: ignore[no-untyped-def]
    base = {
        "changes_total": 0,
        "changed_right_to_wrong": 0,
        "changed_wrong_to_right": 0,
        "marks_delta_from_changes": 0,
        "avg_seconds_to_abandon": 15.0,
        "seconds_on_unanswered": 0,
        "total_seconds": 10_000,
        "fatigue_blocks": [],
        "marked_total": 0,
        "marked_left_unanswered": 0,
        "thrashed_questions": 0,
        "focus_losses": 0,
        "section_pacing": [],
    }
    base.update(overrides)
    return base


def _codes(metrics: dict) -> set[str]:
    return {f["code"] for f in build_findings(metrics)}


def test_costly_second_guessing_is_flagged_high() -> None:
    findings = build_findings(
        _metrics(changes_total=11, changed_right_to_wrong=8, marks_delta_from_changes=-40)
    )
    over = next(f for f in findings if f["code"] == "over_revision")
    assert over["severity"] == "high"
    assert over["drill"] == "commit"
    assert "40" in over["detail"]


def test_profitable_second_guessing_is_named_as_a_strength() -> None:
    """The report must be able to say something good, or students stop reading it."""
    findings = build_findings(
        _metrics(changes_total=6, changed_wrong_to_right=5, marks_delta_from_changes=18)
    )
    good = next(f for f in findings if f["code"] == "productive_revision")
    assert good["severity"] == "good"


def test_slow_abandon_and_dead_time_are_flagged_separately() -> None:
    codes = _codes(
        _metrics(avg_seconds_to_abandon=140.0, seconds_on_unanswered=1800, total_seconds=9000)
    )
    assert "slow_abandon" in codes
    assert "dead_time" in codes


def test_fatigue_decay_needs_a_real_drop_not_noise() -> None:
    noisy = [
        {"accuracy_pct": 70.0, "answered": 10},
        {"accuracy_pct": 64.0, "answered": 10},
    ]
    real = [
        {"accuracy_pct": 78.0, "answered": 10},
        {"accuracy_pct": 41.0, "answered": 10},
    ]
    assert "fatigue_decay" not in _codes(_metrics(fatigue_blocks=noisy))
    assert "fatigue_decay" in _codes(_metrics(fatigue_blocks=real))


def test_starved_section_is_flagged() -> None:
    codes = _codes(
        _metrics(
            section_pacing=[
                {"section": "zoology", "questions": 45, "answered": 12, "correct": 8},
                {"section": "physics", "questions": 45, "answered": 44, "correct": 30},
            ]
        )
    )
    assert "section_starved" in codes


def test_a_clean_run_still_produces_a_finding() -> None:
    """An empty report reads as a broken product; say the clean thing explicitly."""
    findings = build_findings(_metrics())
    assert len(findings) == 1
    assert findings[0]["code"] == "clean_run"
    assert findings[0]["severity"] == "good"
