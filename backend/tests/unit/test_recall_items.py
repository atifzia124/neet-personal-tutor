"""NCERT recall generation — the guards that keep the deck honest.

Every item is a real NCERT sentence with one term hidden. The value of the whole
feature rests on two properties: the blank is a term worth knowing, and the
options are real terms from the same chapter. Both are easy to lose silently, so
they are pinned here.

The first version of this generator produced questions about the words
"organism", "presence" and "secondary", and offered "Calvin cycle" as a
distractor for "Calvin pathway". Those failures are the tests below.
"""

from __future__ import annotations

import sys
from pathlib import Path

# The generator is a pipeline script, not part of `app`, so it needs the backend
# root on the path the same way the pipeline does.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.shared.revision_cards import answer_matches  # noqa: E402
from content_pipeline.build_recall_items import (  # noqa: E402
    EXCEPTION_MARKERS,
    build_items,
    candidate_blanks,
    chapter_spread,
    pick_blank,
    sentences,
)

SPREAD = {
    # generic: appears everywhere in the corpus
    "organism": 20, "presence": 18, "structure": 22, "secondary": 12, "cell": 24,
    # specific: concentrated in one or two chapters
    "thylakoid": 2, "anthoceros": 1, "escherichia": 1, "mesophyll": 3,
    "chlorophyll": 4, "krebs": 2, "photorespiration": 2,
}


# ------------------------------------------------------------------ sentences
def test_the_concept_title_line_is_not_treated_as_prose() -> None:
    passage = "Bryophytes\n\nBryophytes include the various mosses and liverworts."
    assert sentences(passage) == ["Bryophytes include the various mosses and liverworts."]


# --------------------------------------------------------------- blank choice
def test_generic_english_is_never_blanked() -> None:
    """Blanking "organism" or "presence" tests English, not Biology — this is
    the failure that made the first generation of items worthless."""
    s = "The presence of a cell wall in every organism gives it structure."
    blanks = [b for b, _, _ in candidate_blanks(s, SPREAD, set())]
    assert "presence" not in blanks
    assert "organism" not in blanks
    assert "structure" not in blanks


def test_a_chapter_specific_term_is_blanked() -> None:
    s = "The stroma lamellae connect one thylakoid of a granum to another granum."
    picked = pick_blank(s, "Photosynthesis", SPREAD)
    assert picked is not None
    assert picked[0] == "thylakoid"


def test_the_first_word_is_never_blanked() -> None:
    """With nothing before it, a leading blank is unanswerable and reads as a
    broken sentence."""
    s = "Thylakoid membranes contain the photosystems that absorb light energy."
    blanks = candidate_blanks(s, SPREAD, set())
    assert all(idx != 0 for _, _, idx in blanks)


def test_a_quantity_outranks_a_plain_term() -> None:
    s = "The ribosomes of prokaryotes are 70S, unlike those of the eukaryotic mesophyll."
    picked = pick_blank(s, "Prokaryotic Cells", SPREAD)
    assert picked is not None
    assert picked[0] == "70S"
    assert picked[1] == "quantity"


def test_punctuation_does_not_leak_into_the_answer() -> None:
    s = "Do they have similar cells around the vascular bundle thylakoid?"
    picked = pick_blank(s, "Anatomy", SPREAD)
    assert picked is None or not picked[0].endswith(("?", ",", ".", "-"))


def test_a_capitalised_common_word_pair_is_not_a_species_name() -> None:
    """"The scheme" and "Fungi are" matched the first binomial pattern, which
    turned sentence openings into questions."""
    s = "In summary The scheme suggested that the two strands would separate."
    pairs = [b for b, cat, _ in candidate_blanks(s, SPREAD, set()) if cat == "binomial"]
    assert pairs == []


# ------------------------------------------------------------------ exceptions
def test_exception_sentences_are_recognised() -> None:
    assert EXCEPTION_MARKERS.search("Mycoplasma is the only prokaryote without a cell wall.")
    assert EXCEPTION_MARKERS.search("All chordates are bilaterally symmetrical except a few.")
    assert not EXCEPTION_MARKERS.search("The mitochondria produce energy for the cell.")


# ------------------------------------------------------------------ distractors
def test_distractors_never_share_a_word_with_the_answer() -> None:
    """"Calvin cycle" offered against "Calvin pathway" has no defensible right
    answer. A question a knowledgeable student cannot answer is worse than no
    question."""
    chapters = [
        {
            "slug": "photosynthesis",
            "concepts": [
                {"slug": "c1", "title": "Photosynthesis"},
                {"slug": "c2", "title": "Respiration"},
            ],
        }
    ]
    grounding = {
        "c1": (
            "Photosynthesis\n\n"
            "The stroma lamellae connect one thylakoid of a granum to another granum today. "
            "The plant factors include the size and orientation of leaves and mesophyll cells. "
            "Let us understand the process that separates C3 and C4 plants, photorespiration."
        ),
        "c2": (
            "Respiration\n\n"
            "The acetyl CoA enters a cyclic pathway named after the scientist Krebs who found it. "
            "The chlorophyll molecule absorbs light in the blue and red regions of the spectrum."
        ),
    }
    items = build_items(chapters, grounding, limit=8)
    for item in items:
        if not item["options"]:
            continue
        answer_words = {w.lower() for w in item["answer"].split() if len(w) > 3}
        for option in item["options"]:
            if option == item["answer"]:
                continue
            assert not (answer_words & {w.lower() for w in option.split() if len(w) > 3})


def test_an_item_either_has_four_options_or_none() -> None:
    """Three real distractors or none — padding a short pool with invented terms
    would break the guarantee that the whole deck traces to NCERT."""
    chapters = [{"slug": "ch", "concepts": [{"slug": "c1", "title": "Cell"}]}]
    grounding = {
        "c1": "Cell\n\nThe ribosomes of prokaryotic cells are 70S rather than the larger kind."
    }
    for item in build_items(chapters, grounding, limit=8):
        assert item["options"] is None or len(item["options"]) == 4


def test_the_answer_is_always_among_its_own_options() -> None:
    chapters = [{"slug": "ch", "concepts": [{"slug": "c1", "title": "Photosynthesis"}]}]
    grounding = {
        "c1": (
            "Photosynthesis\n\n"
            "The stroma lamellae connect one thylakoid of a granum to another granum today. "
            "The plant factors include the size and orientation of leaves and mesophyll cells. "
            "Let us understand the process that separates C3 and C4 plants, photorespiration. "
            "The chlorophyll molecule absorbs light in the blue and red regions of the spectrum."
        )
    }
    for item in build_items(chapters, grounding, limit=8):
        if item["options"]:
            assert item["answer"] in item["options"]


def test_the_prompt_actually_contains_a_gap() -> None:
    chapters = [{"slug": "ch", "concepts": [{"slug": "c1", "title": "Photosynthesis"}]}]
    grounding = {
        "c1": "Photosynthesis\n\nThe stroma lamellae connect one thylakoid of a granum to another."
    }
    items = build_items(chapters, grounding, limit=8)
    assert items
    for item in items:
        assert "______" in item["prompt"]
        assert item["answer"] not in item["prompt"]


def test_chapter_spread_counts_chapters_not_occurrences() -> None:
    chapters = [
        {"slug": "a", "concepts": [{"slug": "c1", "title": "A"}]},
        {"slug": "b", "concepts": [{"slug": "c2", "title": "B"}]},
    ]
    grounding = {"c1": "T\n\nthylakoid thylakoid thylakoid", "c2": "T\n\nthylakoid mesophyll"}
    spread = chapter_spread(chapters, grounding)
    assert spread["thylakoid"] == 2  # both chapters, not five mentions
    assert spread["mesophyll"] == 1


# -------------------------------------------------------------- answer check
def test_typed_answers_are_graded_forgivingly_but_not_loosely() -> None:
    """A student who types "chlorophyll a" for "Chlorophyll a" knows the biology;
    marking that wrong teaches them to distrust the tool."""
    assert answer_matches("chlorophyll a", "Chlorophyll a")
    assert answer_matches("  Krebs.  ", "Krebs")
    assert answer_matches("blue-green", "blue green")
    assert not answer_matches("chlorophyll b", "Chlorophyll a")
    assert not answer_matches("", "Krebs")
