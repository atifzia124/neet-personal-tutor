"""Generate NCERT recall items — cloze blanks and fact/exception cards.

NEET Biology is drawn near-verbatim from NCERT, and the gap between a 650 and a
690 is mostly line-level detail: a figure in a table, a name, an exception. No
product tests a student *line by line*, because doing it honestly requires the
tagged chapter text — which this codebase now has for all 32 chapters.

**Nothing here is generated content.** An item is an NCERT sentence with one
term hidden. The answer is the hidden term. Even the distractors are mined from
*other* blanks of the same kind elsewhere in the same chapter — so a question
about 70S ribosomes offers 80S, 50S and 30S because NCERT itself uses those
numbers nearby. The whole deck is traceable to source and cannot hallucinate,
which is the one property an LLM question generator can never offer.

Two kinds come out of the same pass:

* **cloze** — a blanked term from an examinable sentence.
* **exception** — the same, but drawn from sentences carrying NEET's favourite
  constructions ("the only", "except", "largest", "first"). These get their own
  deck because they are disproportionately what gets asked.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/build_recall_items.py [--limit-per-concept N]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
CHAPTERS_JSON = BACKEND / "app" / "db" / "biology_chapters.json"
OUT_JSON = BACKEND / "app" / "db" / "biology_recall_items.json"

# A sentence shorter than this carries no context once a word is removed; longer
# than this and the student is reading, not recalling.
MIN_WORDS = 9
MAX_WORDS = 42

# NEET's favourite sentence shapes. A fact carrying one of these is far more
# likely to be asked than an average line of prose.
EXCEPTION_MARKERS = re.compile(
    r"\b(only|except|unique|sole|largest|smallest|longest|shortest|highest|lowest|"
    r"first|last|never|always|all\s+\w+\s+are|none\s+of)\b",
    re.I,
)

# Sentences that are navigation, not biology.
SKIP_SENTENCE = re.compile(
    r"\b(figure|fig\.|table|chapter|section|exercise|discussed (?:above|below)|"
    r"you (?:have|will) (?:studied|learnt|read))\b",
    re.I,
)

# Blank categories, most examinable first. The category also decides which pool
# a distractor may be drawn from — a number is only ever replaced by another
# number, so the options never give the answer away by shape.
QUANTITY = re.compile(
    r"^\d+[\d,.]*\s*(?:S|%|nm|µm|um|mm|cm|m|kg|mg|g|ml|l|°C|bp|kb|Da|kDa)?$"
)
# Genus species. Both halves must be substantial, and the genus must itself be a
# rare word in the corpus — otherwise "The scheme" and "Fungi are" match, which
# is exactly what happened on the first pass.
BINOMIAL = re.compile(r"^[A-Z][a-z]{3,}\s+[a-z]{4,}$")
VERB_ENDING = re.compile(r"\w+(?:ed|ing|ly)$", re.I)
# Domain vocabulary by morphology: enzymes, sugars, conditions, organelles.
TECHNICAL_SUFFIX = re.compile(
    r"^\w+(?:ase|ose|osis|itis|plast|plasts|some|somes|phyll|cyte|cytes|blast|blasts|"
    r"derm|troph|trophs|phyte|phytes|gamy|ploid|mere|meres|zoa|phyta|mycota)$",
    re.I,
)

# A word that turns up in most chapters is general English or general biology
# ("organism", "presence", "structure") and blanking it tests neither. A word
# concentrated in a few chapters is the load-bearing kind NEET actually asks
# about. This is measured from the corpus rather than guessed at with a
# stopword list, which is what let "secondary" and "individuals" through before.
MAX_CHAPTER_SPREAD = 6
# A lowercase word with no technical suffix is still a domain term if it is this
# concentrated — "thylakoid", "granum", "stroma", "nucleoid" carry no morpheme
# that marks them out, and they are precisely what NEET asks about. The tighter
# threshold is what keeps ordinary words like "secondary" (which turns up all
# over the corpus) from qualifying.
STRICT_CHAPTER_SPREAD = 3
MIN_DOMAIN_WORD_LENGTH = 6

# Words never worth blanking regardless of spread: removing them tests English.
STOPWORDS = {
    "the", "and", "that", "this", "these", "those", "with", "from", "into", "for",
    "are", "was", "were", "have", "has", "had", "which", "their", "there", "then",
    "than", "them", "they", "such", "also", "other", "others", "some", "many",
    "more", "most", "very", "each", "both", "between", "during", "while", "when",
    "where", "what", "because", "however", "therefore", "thus", "example", "known",
    "called", "found", "seen", "made", "used", "using", "given", "shown", "about",
    "under", "over", "above", "below", "after", "before", "through", "within",
    "presence", "absence", "number", "numbers", "process", "processes", "different",
    "various", "several", "important", "certain", "particular", "general", "common",
    "organism", "organisms", "structure", "structures", "individual", "individuals",
    "following", "results", "result", "study", "studies", "another", "possible",
}

WORD_RE = re.compile(r"[A-Za-z][A-Za-z-]+")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


def sentences(passage: str) -> list[str]:
    """Split a grounding passage into candidate sentences.

    The first line of every passage is the concept title, not prose, so it is
    dropped before splitting.
    """
    body = passage.split("\n\n", 1)[-1] if "\n\n" in passage else passage
    out: list[str] = []
    for para in body.split("\n\n"):
        for s in SENTENCE_SPLIT.split(" ".join(para.split())):
            s = s.strip()
            if s:
                out.append(s)
    return out


def chapter_spread(chapters: list[dict], grounding: dict[str, str]) -> dict[str, int]:
    """How many chapters each lowercase word appears in.

    The corpus is the whole of NCERT Biology, so this is a direct measure of how
    specific a term is to its chapter — the property that makes it worth asking
    about.
    """
    spread: dict[str, set[str]] = defaultdict(set)
    for chapter in chapters:
        for concept in chapter["concepts"]:
            for word in WORD_RE.findall(grounding.get(concept["slug"], "").lower()):
                spread[word].add(chapter["slug"])
    return {w: len(s) for w, s in spread.items()}


def _strip(token: str) -> str:
    return token.strip(",;:.()[]\u2019\u2018\u201c\u201d\u2013\u2014\"'?!-")


def _category(token: str, spread: dict[str, int], title_tokens: set[str]) -> str | None:
    """Which pool a blank belongs to, or None if it is not worth blanking.

    Deliberately strict. The first version accepted "any word over seven letters"
    and produced questions about the word "secondary"; a cloze deck is only worth
    studying if every blank is a term a student could actually be asked to know.
    """
    bare = _strip(token)
    low = bare.lower()
    if not bare or len(bare) < 3 or low in STOPWORDS:
        return None
    if QUANTITY.match(bare):
        return "quantity"

    # Rare in the corpus == specific to its chapter == worth asking about.
    rare = spread.get(low, 0) <= MAX_CHAPTER_SPREAD
    if TECHNICAL_SUFFIX.match(bare) and rare:
        return "term"
    if low in title_tokens and rare:
        return "term"
    if bare[0].isupper() and not bare.isupper() and rare and len(bare) >= 4:
        return "name"
    if (
        len(bare) >= MIN_DOMAIN_WORD_LENGTH
        and spread.get(low, 99) <= STRICT_CHAPTER_SPREAD
        and bare.isalpha()
    ):
        return "term"
    return None


def candidate_blanks(
    sentence: str, spread: dict[str, int], title_tokens: set[str]
) -> list[tuple[str, str, int]]:
    """(surface, category, index) for every token worth hiding.

    Two-word binomials are matched first so "Escherichia coli" is hidden as one
    unit — blanking half a species name is not a question anyone would ask.
    """
    tokens = sentence.split()
    out: list[tuple[str, str, int]] = []

    for i in range(1, len(tokens) - 1):  # never start at the sentence's first word
        pair = f"{_strip(tokens[i])} {_strip(tokens[i + 1])}"
        if not BINOMIAL.match(pair):
            continue
        genus, epithet = pair.split()
        # A species epithet is never an inflected verb — this is what separates
        # "Rana tigrina" from "Darwin concluded" and "Finches amazed".
        if VERB_ENDING.match(epithet):
            continue
        # BOTH halves must be rare in the corpus. Checking only the genus let
        # "Solanum includes", "Mammalia along" and "Schwann proposed" through —
        # a capitalised noun followed by any ordinary word. A real epithet
        # ("sapiens", "coli", "melanogaster") is as chapter-specific as the
        # genus; an English verb or preposition is not.
        if (
            spread.get(genus.lower(), 99) <= MAX_CHAPTER_SPREAD
            and spread.get(epithet.lower(), 99) <= MAX_CHAPTER_SPREAD
        ):
            out.append((pair, "binomial", i))

    taken = {i for _, _, i in out} | {i + 1 for _, _, i in out}
    for i, tok in enumerate(tokens):
        # Never blank the opening word: with no preceding context the prompt is
        # unanswerable, and it reads as a broken sentence.
        if i in taken or i == 0:
            continue
        cat = _category(tok, spread, title_tokens)
        if cat:
            out.append((_strip(tok), cat, i))
    return out


# Higher scores are blanked first.
CATEGORY_SCORE = {"quantity": 5, "binomial": 4, "name": 3, "term": 2}


def pick_blank(
    sentence: str, concept_title: str, spread: dict[str, int]
) -> tuple[str, str] | None:
    """Choose the single most examinable term to hide, or None.

    Preference order: a quantity, then a species, then a proper noun, then
    domain vocabulary — with a bonus when the term is what the concept is named
    after, because blanking that turns the sentence into a definition question.
    """
    title_tokens = {w.lower().strip(",.") for w in concept_title.split() if len(w) > 3}
    best: tuple[float, str, str] | None = None
    for surface, cat, idx in candidate_blanks(sentence, spread, title_tokens):
        score = float(CATEGORY_SCORE.get(cat, 1))
        if surface.lower() in title_tokens:
            score += 3
        # Rarer terms are more distinctive, so more worth asking about.
        score += max(0, 4 - spread.get(surface.lower(), 4)) * 0.4
        # A term late in the sentence usually has more context before it.
        score += min(idx, 12) * 0.05
        if best is None or score > best[0]:
            best = (score, surface, cat)
    if best is None:
        return None
    return best[1], best[2]


def blank_sentence(sentence: str, surface: str) -> str | None:
    """Replace the first standalone occurrence of `surface` with a gap."""
    pattern = re.compile(rf"(?<!\w){re.escape(surface)}(?!\w)")
    if not pattern.search(sentence):
        return None
    return pattern.sub("______", sentence, count=1)


def build_items(chapters: list[dict], grounding: dict[str, str], limit: int) -> list[dict]:
    spread = chapter_spread(chapters, grounding)
    raw: list[dict] = []
    # Distractor pools are per chapter and per category: a plausible wrong answer
    # is one the student has actually met in this chapter.
    pools: dict[tuple[str, str], set[str]] = defaultdict(set)

    for chapter in chapters:
        for concept in chapter["concepts"]:
            passage = grounding.get(concept["slug"], "")
            if not passage:
                continue
            made = 0
            seen_answers: set[str] = set()
            for sentence in sentences(passage):
                if made >= limit:
                    break
                words = sentence.split()
                if not (MIN_WORDS <= len(words) <= MAX_WORDS):
                    continue
                if SKIP_SENTENCE.search(sentence):
                    continue

                picked = pick_blank(sentence, concept["title"], spread)
                if picked is None:
                    continue
                answer, category = picked
                if answer.lower() in seen_answers:
                    continue  # don't ask the same term twice in one concept
                prompt = blank_sentence(sentence, answer)
                if prompt is None:
                    continue

                seen_answers.add(answer.lower())
                pools[(chapter["slug"], category)].add(answer)
                raw.append(
                    {
                        "chapter_slug": chapter["slug"],
                        "concept_slug": concept["slug"],
                        "kind": "exception" if EXCEPTION_MARKERS.search(sentence) else "cloze",
                        "prompt": prompt,
                        "answer": answer,
                        "category": category,
                        "source_sentence": sentence,
                    }
                )
                made += 1

    # Second pass: distractors, now that every pool is complete.
    for item in raw:
        answer_tokens = {w.lower() for w in item["answer"].split() if len(w) > 3}
        pool = [
            candidate
            for candidate in pools[(item["chapter_slug"], item["category"])]
            if candidate != item["answer"]
            # A distractor sharing a word with the answer is usually a synonym —
            # "Calvin cycle" against "Calvin pathway" has no defensible right
            # answer, and a question a knowledgeable student cannot answer is
            # worse than no question.
            and not (answer_tokens & {w.lower() for w in candidate.split() if len(w) > 3})
        ]
        # Deterministic pick so a rebuild produces identical decks.
        options = sorted(pool)[:3]
        if len(options) == 3:
            item["options"] = sorted([item["answer"], *options], key=str.lower)
        else:
            # Not enough same-kind terms in this chapter to make honest
            # distractors, so the item is self-graded instead of multiple
            # choice. Inventing options would break the traceability guarantee.
            item["options"] = None
        item.pop("category", None)
    return raw


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit-per-concept", type=int, default=8)
    args = ap.parse_args()

    data = json.loads(CHAPTERS_JSON.read_text(encoding="utf-8"))
    items = build_items(data["chapters"], data["ncert_text"], args.limit_per_concept)

    OUT_JSON.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    by_kind: dict[str, int] = defaultdict(int)
    mcq = 0
    for i in items:
        by_kind[i["kind"]] += 1
        mcq += 1 if i["options"] else 0
    chapters = len({i["chapter_slug"] for i in items})
    print(
        f"{len(items)} items across {chapters} chapters · "
        f"{by_kind['cloze']} cloze, {by_kind['exception']} exception · "
        f"{mcq} multiple choice, {len(items) - mcq} self-graded"
    )
    print(f"wrote {OUT_JSON.relative_to(BACKEND)} ({OUT_JSON.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
