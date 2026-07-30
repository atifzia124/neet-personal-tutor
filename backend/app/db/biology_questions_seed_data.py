"""Attach questions to the auto-derived Biology chapters.

Two sources, kept separate on purpose because they carry different guarantees:

**Imported bank questions** (`biology_questions.json`) — parsed from the NEET
question-bank PDFs with their published answer key and, for most, the official
worked solution. Real exam-style questions, tagged to concepts by deterministic
overlap scoring. Per-distractor rationales are added separately by
`content_pipeline/enrich_biology_questions.py`, which needs an API key; without
that sidecar the questions still work, they just teach less on a wrong answer.

**Authored questions** (`biology_questions_authored.json`) — written directly
from the NCERT chapter text for the three chapters with no bank on disk (The
Living World, Cell: The Unit of Life, Molecular Basis of Inheritance). Fewer,
but each carries a rationale for every distractor, so they are the better
teaching material even though there are fewer of them.

Both merge into the `SYLLABUS` structure `seed.py` already walks, so no schema
or seeding change is needed. Enrichment is layered on top of the imported set
and is strictly additive — see `_apply_enrichment`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

_DIR = Path(__file__).parent

LETTERS = ["A", "B", "C", "D"]


def _load(name: str) -> dict:
    path = _DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# {chapter_slug: {concept_slug: [question, ...]}}
_IMPORTED: dict[str, dict[str, list]] = _load("biology_questions.json")
_AUTHORED: dict[str, dict[str, list]] = _load("biology_questions_authored.json")
# Built by `content_pipeline/build_chapter_questions.py` for the three chapters
# with no bank PDF on disk. NCERT sentences with one examinable term hidden and
# distractors mined from the same chapter — traceable, never invented.
_GENERATED: dict[str, dict[str, list]] = _load("biology_questions_generated.json")
# {question_id: {letter: {rationale, misconception}}} — produced separately by
# `content_pipeline/enrich_biology_questions.py`. Kept as a sidecar so the two
# passes stay independent: re-importing the banks never discards enrichment
# that has been paid for, and re-running enrichment never rewrites a question.
_ENRICHED: dict[str, dict[str, dict]] = _load("biology_questions_enriched.json")


def _question_id(chapter_slug: str, stem: str) -> str:
    """Must match `enrich_biology_questions.question_id` exactly."""
    norm = " ".join(stem.lower().split())
    return hashlib.sha1(f"{chapter_slug}|{norm}".encode()).hexdigest()[:16]


def _apply_enrichment(chapter_slug: str, question: dict) -> dict:
    """Attach rationales to the wrong options, in place of nulls.

    Strictly additive: only the third and fourth slots of an option tuple
    (rationale, misconception) are ever written, and only where they are still
    empty. The stem, the option text and which option is correct come from the
    answer-keyed bank and are never touched by this.
    """
    entry = _ENRICHED.get(_question_id(chapter_slug, question["stem"]))
    if not entry:
        return question

    options = []
    for letter, opt in zip(LETTERS, question["options"], strict=False):
        text, is_correct, rationale, misconception = (list(opt) + [None, None])[:4]
        extra = entry.get(letter)
        if extra and not is_correct:
            rationale = rationale or extra.get("rationale") or None
            misconception = misconception or (extra.get("misconception") or None)
        options.append((text, is_correct, rationale, misconception))
    return {**question, "options": options}


def _merge() -> dict[str, dict[str, list]]:
    merged: dict[str, dict[str, list]] = {}
    for source, enrich in ((_IMPORTED, True), (_AUTHORED, False), (_GENERATED, False)):
        for chapter, by_concept in source.items():
            target = merged.setdefault(chapter, {})
            for concept, questions in by_concept.items():
                target.setdefault(concept, []).extend(
                    # Authored questions already carry hand-written rationales,
                    # and generated ones carry the source sentence as their
                    # explanation, so only the imported bank goes through
                    # enrichment.
                    [_apply_enrichment(chapter, q) for q in questions]
                    if enrich
                    else questions
                )
    return merged


QUESTIONS_BY_CHAPTER: dict[str, dict[str, list]] = _merge()


def attach(chapters: list[dict]) -> tuple[int, int]:
    """Hang questions onto the matching concepts, in place.

    Returns (questions attached, concepts left without any) so the caller — and
    anyone reading the seed output — can see coverage rather than assume it.
    """
    attached = 0
    empty = 0
    for chapter in chapters:
        by_concept = QUESTIONS_BY_CHAPTER.get(chapter["slug"], {})
        for concept in chapter["concepts"]:
            questions = by_concept.get(concept["slug"], [])
            if questions:
                # Options arrive as JSON arrays; seed.py unpacks 4-tuples of
                # (text, is_correct, rationale, misconception).
                concept["questions"] = [
                    {**q, "options": [tuple(o) for o in q["options"]]} for q in questions
                ]
                attached += len(questions)
            else:
                empty += 1
    return attached, empty
