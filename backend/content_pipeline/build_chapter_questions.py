"""Generate practice MCQs from NCERT chapter text, for chapters with a thin bank.

Three chapters have no question-bank PDF on disk and carry only a handful of
hand-authored questions — including Molecular Basis of Inheritance, which is the
single heaviest chapter in NEET Biology at ~20 marks. A student who picks it
from the Practice screen and gets 14 questions has effectively been told the
chapter isn't covered.

**Nothing here is invented.** Each question is a real NCERT sentence with one
examinable term hidden, and every distractor is a term of the same kind drawn
from the same chapter — so a question about 70S ribosomes offers 80S and 50S
because NCERT itself uses those numbers nearby. The blanking machinery is shared
with `build_recall_items.py` rather than reimplemented, so the two passes cannot
drift into disagreeing about what counts as an examinable term.

Where this differs from the recall deck:

* **Four options or nothing.** A recall item with no honest distractors falls
  back to a self-graded prompt. Practice can't do that — a question in a scored
  session must be answerable — so those candidates are dropped.
* **Spread across concepts.** Questions are taken round-robin so a chapter's
  allocation doesn't land entirely in its first section.
* **Traceable explanation.** The explanation is the source sentence itself.

The output is a separate file from the authored set, so provenance stays visible
in the data rather than only in a commit message.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/build_chapter_questions.py --min-questions 120
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from content_pipeline.build_recall_items import (
    EXCEPTION_MARKERS,
    MAX_WORDS,
    MIN_WORDS,
    SKIP_SENTENCE,
    STRICT_CHAPTER_SPREAD,
    TECHNICAL_SUFFIX,
    blank_sentence,
    chapter_spread,
    pick_blank,
    sentences,
)

BACKEND = Path(__file__).resolve().parents[1]
CHAPTERS_JSON = BACKEND / "app" / "db" / "biology_chapters.json"
BANK_JSON = BACKEND / "app" / "db" / "biology_questions.json"
AUTHORED_JSON = BACKEND / "app" / "db" / "biology_questions_authored.json"
OUT_JSON = BACKEND / "app" / "db" / "biology_questions_generated.json"

# Below this a chapter cannot sustain a practice session, so it gets topped up.
THIN_BANK = 50

STEM_TEMPLATE = "Complete the NCERT statement: {sentence}"
EXCEPTION_STEM = "Which term completes this statement correctly? {sentence}"

# A section number such as "8.5.3.1". The quantity pattern accepts it because it
# starts with digits, but "which section number goes here" is not a biology
# question.
SECTION_NUMBER = re.compile(r"^\d+(?:\.\d+){2,}\.?$")

# Inflected ordinary English. "considerably", "included", "accumulating" are all
# rare enough in the corpus to pass the spread test, but hiding one asks the
# student to guess a verb, not recall biology.
INFLECTED = re.compile(r"\w+(?:ly|ed|ing)$", re.I)

# Ordinary English that happens to end in a biological morpheme. "loose" matches
# the sugar suffix -ose, "increase" and "disease" match the enzyme suffix -ase.
MORPHEME_FALSE_POSITIVES = {
    "loose", "close", "whose", "those", "dose", "nose", "rose", "chose", "goose",
    "purpose", "disease", "increase", "decrease", "release", "please", "base",
    "case", "phase", "cease", "house", "dense", "these", "else", "course",
    "because", "response", "sense", "expense", "immense", "intense",
}


def is_examinable_blank(answer: str, category: str, title_tokens: set[str], spread: dict) -> bool:
    """Is this term worth building a scored question around?

    The recall deck can afford a looser bar: it takes only the 8 best candidates
    per concept, so the weak ones never surface. This pass needs ~120 questions
    from a single chapter and reaches much further down the list, where the
    "rare alphabetic word" rule starts returning "considerably" and "included".

    So a practice blank must be a term with an actual claim to being examinable:
    a quantity, a species name, a proper noun, a word carrying a biological
    morpheme (-ase, -ose, -plast, -phyll), or the term the concept is named
    after.
    """
    if category in ("quantity", "binomial", "name"):
        return True
    low = answer.lower()
    if INFLECTED.match(answer) or low in MORPHEME_FALSE_POSITIVES:
        return False
    if TECHNICAL_SUFFIX.match(answer):
        return True
    # Named after the section it sits in — blanking it makes a definition question.
    return low in title_tokens and spread.get(low, 99) <= STRICT_CHAPTER_SPREAD


def is_clean_sentence(sentence: str) -> bool:
    """Reject text that is an artefact of PDF extraction rather than prose.

    Chapter headings sit on their own layer in the NCERT PDFs and come out
    repeated ("The Endoplasmic Reticulum The Endoplasmic Reticulum ..."). The
    recall deck never met these because it stops at 8 items per concept and the
    body text comes first; this pass goes deep enough to reach them.
    """
    tokens = sentence.split()
    if any(tokens[i : i + 3] == tokens[i + 3 : i + 6] for i in range(len(tokens) - 5)):
        return False
    # A heading fragment repeated a few times with different spacing still shows
    # up as one token dominating the sentence.
    counts: dict[str, int] = defaultdict(int)
    for t in tokens:
        counts[t.lower()] += 1
    return max(counts.values(), default=0) <= 4


def _shape(text: str) -> str:
    """Coarse surface form, so options don't give the answer away by looking
    different from each other."""
    if text[:1].isdigit():
        return "numeric"
    if text[:1].isupper():
        return "capitalised"
    return "lower"


def pick_distractors(answer: str, pool: list[str], want: int = 3) -> list[str]:
    """Three wrong options that don't advertise which one is right.

    Two failures this guards against, both seen in the first run:

    * Taking the alphabetically first three gave "accumulating, accuracy,
      adapter" against "promoter" — every question in the chapter drew nearly
      the same options, and none was plausible.
    * Mixing shapes ("mammal" against "Family, Kingdom, Phylum") lets a student
      pick the odd one out without knowing the biology.

    So candidates are scored on matching the answer's shape and length, and ties
    are broken by a hash of the answer rather than alphabetically — deterministic,
    so a rebuild is identical, but spread across the pool instead of clustered.
    """
    answer_tokens = {w.lower() for w in answer.split() if len(w) > 3}
    shape = _shape(answer)
    salt = int(hashlib.sha1(answer.lower().encode()).hexdigest()[:8], 16)

    scored: list[tuple[float, str]] = []
    for candidate in pool:
        if candidate == answer:
            continue
        # A distractor sharing a word with the answer is usually a synonym;
        # "Calvin cycle" against "Calvin pathway" has no defensible right answer.
        if answer_tokens & {w.lower() for w in candidate.split() if len(w) > 3}:
            continue
        score = 0.0
        if _shape(candidate) == shape:
            score += 10.0
        score -= abs(len(candidate) - len(answer)) * 0.15
        # Deterministic jitter, so different questions in the same chapter get
        # different options from the same pool.
        digest = int(hashlib.sha1(candidate.lower().encode()).hexdigest()[:8], 16)
        score += ((salt ^ digest) % 100) * 0.01
        scored.append((score, candidate))

    scored.sort(key=lambda p: (-p[0], p[1]))
    return [c for _, c in scored[:want]]


def existing_counts() -> dict[str, int]:
    """How many questions each chapter already has, from every source."""
    counts: dict[str, int] = defaultdict(int)
    for path in (BANK_JSON, AUTHORED_JSON):
        if not path.exists():
            continue
        for chapter, by_concept in json.loads(path.read_text(encoding="utf-8")).items():
            counts[chapter] += sum(len(v) for v in by_concept.values())
    return counts


def infer_difficulty(sentence: str, category: str) -> str:
    """Longer sentences and rarer categories are harder to complete.

    Deliberately crude: difficulty here only steers the adaptive picker, and a
    made-up precision would imply a calibration that doesn't exist. Real
    difficulty comes from attempt data once students answer these.
    """
    if category in ("quantity", "binomial"):
        return "hard"
    if len(sentence.split()) > 26:
        return "medium"
    return "easy"


def candidates_for_chapter(
    chapter: dict, grounding: dict[str, str], spread: dict[str, int]
) -> dict[str, list[dict]]:
    """Every usable blank in a chapter, grouped by concept, in document order."""
    by_concept: dict[str, list[dict]] = {}
    for concept in chapter["concepts"]:
        passage = grounding.get(concept["slug"], "")
        if not passage:
            continue
        found: list[dict] = []
        seen: set[str] = set()
        title_tokens = {w.lower().strip(",.") for w in concept["title"].split() if len(w) > 3}
        for sentence in sentences(passage):
            words = sentence.split()
            if not (MIN_WORDS <= len(words) <= MAX_WORDS):
                continue
            if SKIP_SENTENCE.search(sentence) or not is_clean_sentence(sentence):
                continue
            picked = pick_blank(sentence, concept["title"], spread)
            if picked is None:
                continue
            answer, category = picked
            if answer.lower() in seen or SECTION_NUMBER.match(answer):
                continue
            if not is_examinable_blank(answer, category, title_tokens, spread):
                continue
            blanked = blank_sentence(sentence, answer)
            if blanked is None:
                continue
            seen.add(answer.lower())
            found.append(
                {
                    "concept_slug": concept["slug"],
                    "answer": answer,
                    "category": category,
                    "sentence": sentence,
                    "blanked": blanked,
                }
            )
        if found:
            by_concept[concept["slug"]] = found
    return by_concept


def build_for_chapter(
    chapter: dict, grounding: dict[str, str], spread: dict[str, int], want: int
) -> dict[str, list[dict]]:
    """Up to `want` MCQs for one chapter, spread evenly across its concepts."""
    by_concept = candidates_for_chapter(chapter, grounding, spread)
    if not by_concept:
        return {}

    # Distractor pools are per category and per chapter: a plausible wrong answer
    # is one the student has actually met in this chapter.
    pools: dict[str, set[str]] = defaultdict(set)
    for items in by_concept.values():
        for item in items:
            pools[item["category"]].add(item["answer"])

    # Round-robin so the allocation doesn't land entirely in section 1.
    ordered: list[dict] = []
    for i in range(max(len(v) for v in by_concept.values())):
        for items in by_concept.values():
            if i < len(items):
                ordered.append(items[i])

    out: dict[str, list[dict]] = defaultdict(list)
    made = 0
    for item in ordered:
        if made >= want:
            break
        answer = item["answer"]
        distractors = pick_distractors(answer, sorted(pools[item["category"]]))
        if len(distractors) < 3:
            # Practice questions are scored, so unlike a recall card there is no
            # honest self-graded fallback. Drop it.
            continue

        is_exception = bool(EXCEPTION_MARKERS.search(item["sentence"]))
        template = EXCEPTION_STEM if is_exception else STEM_TEMPLATE
        options = sorted([answer, *distractors], key=str.lower)
        out[item["concept_slug"]].append(
            {
                "stem": template.format(sentence=item["blanked"]),
                "options": [[o, o == answer, None, None] for o in options],
                "explanation": f"NCERT: {item['sentence']}",
                "difficulty": infer_difficulty(item["sentence"], item["category"]),
                "source": "ncert_text",
            }
        )
        made += 1
    return dict(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--min-questions",
        type=int,
        default=120,
        help="top thin chapters up to at least this many questions",
    )
    ap.add_argument("--only", default=None, help="restrict to one chapter slug")
    args = ap.parse_args()

    data = json.loads(CHAPTERS_JSON.read_text(encoding="utf-8"))
    chapters, grounding = data["chapters"], data["ncert_text"]
    spread = chapter_spread(chapters, grounding)
    have = existing_counts()

    result: dict[str, dict[str, list[dict]]] = {}
    for chapter in chapters:
        slug = chapter["slug"]
        if args.only and slug != args.only:
            continue
        current = have.get(slug, 0)
        if not args.only and current >= THIN_BANK:
            continue
        want = max(0, args.min_questions - current)
        if want == 0:
            continue
        built = build_for_chapter(chapter, grounding, spread, want)
        made = sum(len(v) for v in built.values())
        if made:
            result[slug] = built
        print(f"  {slug}: had {current}, generated {made}")

    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    total = sum(len(v) for by in result.values() for v in by.values())
    print(f"\n{total} questions across {len(result)} chapters")
    print(f"wrote {OUT_JSON.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
