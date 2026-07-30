"""Enrichment validation — the boundary that keeps an LLM out of the answer key.

Enrichment adds one thing: why each *wrong* option is wrong. It must never be
able to change a stem, an option, or which option is correct. With 5,903
questions, a single silently flipped answer key would never be noticed by a
human and would be taught to students as fact, so the validator is tested
against the ways a model actually misbehaves — not just the happy path.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest  # noqa: E402

from app.db.biology_questions_seed_data import _apply_enrichment, _question_id  # noqa: E402
from content_pipeline.enrich_biology_questions import (  # noqa: E402
    EnrichmentRejectedError,
    build_user_prompt,
    needs_enrichment,
    question_id,
    validate_enrichment,
)

# B is the correct answer throughout.
QUESTION = {
    "stem": "Which of the following is a prokaryote?",
    "options": [
        ["Yeast", False, None, None],
        ["Mycoplasma", True, None, None],
        ["Amoeba", False, None, None],
        ["Paramecium", False, None, None],
    ],
}


def _reply(**letters) -> dict:
    return {"wrong_options": {k: v for k, v in letters.items()}}


def _rationale(text: str = "This organism is a eukaryote with a true nucleus.") -> dict:
    return {"rationale": text, "misconception": "eukaryote called prokaryote"}


# ------------------------------------------------------------------ happy path
def test_valid_reply_returns_only_the_wrong_options() -> None:
    cleaned = validate_enrichment(
        QUESTION, _reply(A=_rationale(), C=_rationale(), D=_rationale())
    )
    assert set(cleaned) == {"A", "C", "D"}
    assert all(c["rationale"] for c in cleaned.values())


def test_lowercase_and_padded_letters_are_accepted() -> None:
    """Models are inconsistent about casing; that is not a reason to lose the
    whole question."""
    cleaned = validate_enrichment(QUESTION, _reply(**{" a ": _rationale()}))
    assert set(cleaned) == {"A"}


# -------------------------------------------------- the answer key is sacred
def test_a_rationale_against_the_correct_option_is_discarded() -> None:
    """If the model decides B is wrong, we drop that claim rather than attach a
    "why this is wrong" to the right answer — where the UI would show it to a
    student who answered correctly."""
    cleaned = validate_enrichment(QUESTION, _reply(A=_rationale(), B=_rationale()))
    assert "B" not in cleaned
    assert set(cleaned) == {"A"}


def test_an_option_we_never_sent_is_discarded() -> None:
    cleaned = validate_enrichment(QUESTION, _reply(A=_rationale(), E=_rationale()))
    assert set(cleaned) == {"A"}


def test_the_validator_cannot_return_anything_but_rationales() -> None:
    """A reply carrying a "corrected" stem or answer must not smuggle it
    through — only the two text fields are ever read."""
    reply = {
        "stem": "TOTALLY DIFFERENT QUESTION",
        "correct_answer": "D",
        "options": ["x", "y", "z", "w"],
        "wrong_options": {"A": _rationale()},
    }
    cleaned = validate_enrichment(QUESTION, reply)
    assert cleaned == {
        "A": {
            "rationale": "This organism is a eukaryote with a true nucleus.",
            "misconception": "eukaryote called prokaryote",
        }
    }


# ------------------------------------------------------------------ rejections
def test_an_empty_or_malformed_reply_is_rejected() -> None:
    for bad in ({}, {"wrong_options": {}}, {"wrong_options": []}, "not a dict", None):
        with pytest.raises(EnrichmentRejectedError):
            validate_enrichment(QUESTION, bad)  # type: ignore[arg-type]


def test_filler_rationales_are_dropped() -> None:
    """"Wrong." teaches nothing and would occupy the space a real explanation
    should have."""
    with pytest.raises(EnrichmentRejectedError):
        validate_enrichment(QUESTION, _reply(A={"rationale": "Wrong.", "misconception": ""}))


def test_an_overlong_rationale_is_dropped() -> None:
    with pytest.raises(EnrichmentRejectedError):
        validate_enrichment(QUESTION, _reply(A={"rationale": "x" * 5000}))


def test_a_missing_misconception_is_allowed() -> None:
    """Not every wrong answer reflects a named misconception; forcing one would
    invite the model to invent."""
    cleaned = validate_enrichment(QUESTION, _reply(A={"rationale": "A" * 40}))
    assert cleaned["A"]["misconception"] == ""


# --------------------------------------------------------------------- prompt
def test_the_prompt_states_the_correct_answer_and_names_the_wrong_ones() -> None:
    prompt = build_user_prompt(QUESTION)
    assert "Correct answer: B" in prompt
    assert "A, C, D" in prompt


# ------------------------------------------------------------------ bookkeeping
def test_ids_are_stable_across_whitespace_and_case() -> None:
    """Re-importing the banks reflows and re-caps them; enrichment already paid
    for must survive that."""
    a = question_id("cell", "Which of the following is a PROKARYOTE?")
    b = question_id("cell", "  which of the   following is a prokaryote?  ")
    assert a == b


def test_the_seed_and_the_enricher_agree_on_ids() -> None:
    """Two copies of the same hash in different files is exactly the kind of
    thing that silently drifts."""
    assert question_id("cell", "Some stem") == _question_id("cell", "Some stem")


def test_a_question_with_rationales_already_is_not_reprocessed() -> None:
    enriched = {
        "options": [
            ["Yeast", False, "already explained", None],
            ["Mycoplasma", True, None, None],
            ["Amoeba", False, "already explained", None],
            ["Paramecium", False, "already explained", None],
        ]
    }
    assert not needs_enrichment(enriched)
    assert needs_enrichment(QUESTION)


# --------------------------------------------------------------- merge is additive
def test_merging_never_changes_text_or_the_answer_key(monkeypatch) -> None:
    import app.db.biology_questions_seed_data as seed_data

    qid = _question_id("cell", QUESTION["stem"])
    monkeypatch.setattr(
        seed_data,
        "_ENRICHED",
        {qid: {"A": {"rationale": "R" * 30, "misconception": "m"}}},
    )
    merged = seed_data._apply_enrichment("cell", QUESTION)

    assert merged["stem"] == QUESTION["stem"]
    assert [o[0] for o in merged["options"]] == [o[0] for o in QUESTION["options"]]
    assert [o[1] for o in merged["options"]] == [o[1] for o in QUESTION["options"]]
    assert merged["options"][0][2] == "R" * 30  # only the rationale slot moved


def test_merging_leaves_a_question_alone_when_there_is_no_entry() -> None:
    assert _apply_enrichment("no-such-chapter", QUESTION) == QUESTION
