"""Import the NEET question banks for every auto-derived Biology chapter.

The reader gave the app all 32 chapters of text; this gives them questions, so
Practice, Revision, the Error Notebook and the mocks work across the whole
syllabus instead of the eight curated chapters.

Design constraints, in order of importance:

1. **Every question is real and answer-keyed.** These come from the bank PDFs
   with their published answer key and, for most, the official worked solution.
   Nothing is invented here — the codebase's prime directive is that content is
   traceable to source, and an LLM-written MCQ is not.

2. **Concept tagging is deterministic and measurable.** A question is assigned
   to the concept whose title and NCERT grounding passage it overlaps most.
   Every assignment carries a confidence, low-confidence ones are counted and
   reported rather than hidden, and the chapter's largest concept is the
   fallback so nothing is silently dropped.

3. **Figure-dependent questions are excluded.** The bank references diagrams we
   cannot extract, so those questions would be unanswerable in the app.

What this deliberately does not produce: per-distractor rationales and
misconception tags. Those need the LLM enrichment pass (`enrich_questions.py`,
which requires an API key). Questions ship with the official explanation on the
correct answer, and enrichment can be run later without re-importing.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/build_biology_questions.py <data-root> [--only slug,slug] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import content_pipeline.import_question_bank as iqb
from app.db.biology_catalogue import ALL_CHAPTERS, CURATED_SLUGS, BiologyChapter

BACKEND = Path(__file__).resolve().parents[1]
GENERATED = BACKEND / "app" / "db" / "biology_chapters.json"
OUT_JSON = BACKEND / "app" / "db" / "biology_questions.json"

# Bank folders sit beside the textbooks, one per class.
BANK_DIR = {
    "class_11": "Question Banks Class 11/Internet",
    "class_12": "Question Banks Class 12/Internet",
}

_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "of", "in", "on", "to", "and",
    "or", "for", "with", "which", "what", "why", "how", "does", "do", "not",
    "following", "correct", "incorrect", "statement", "true", "false", "all",
    "none", "above", "given", "from", "that", "this", "these", "those", "its",
    "their", "has", "have", "can", "may", "one", "two", "both", "also", "by",
    "at", "as", "be", "it", "if", "than", "then", "when", "where", "who",
}


def _stem(word: str) -> str:
    """Crude singular form. Biology vocabulary alternates constantly between
    singular and plural — alga/algae, bryophyte/bryophytes, hypha/hyphae — and
    without this a stem saying "bryophyte" fails to match a concept titled
    "Bryophytes", which is exactly how questions end up under the wrong heading.
    """
    for suffix, repl in (("ies", "y"), ("ae", "a"), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: len(word) - len(suffix)] + repl
    return word


def tokens(text: str) -> list[str]:
    return [
        _stem(t)
        for t in re.findall(r"[a-z]+", text.lower())
        if t not in _STOP and len(t) > 3
    ]


def infer_difficulty(stem: str, opts: list[str]) -> str:
    """Same heuristic the curated Human Physiology builder uses, so difficulty
    means the same thing across every chapter."""
    s = stem.lower()
    joined = " ".join(opts)
    has_roman = any(re.search(r"\b(I{1,3}|IV|V)\b", o) for o in opts)
    is_tf = any(o.strip().lower() in ("true", "false") for o in opts)
    is_assertion = (
        "assertion" in s or ("reason" in s and "reason (r)" in s) or (" (a)" in s and " (r)" in s)
    )
    is_statement = (
        "statement" in s or "following is correct" in s or "consider the following" in s
    )
    has_number = bool(re.search(r"\d", stem)) and bool(re.search(r"\d", joined))
    avg_opt_words = sum(len(o.split()) for o in opts) / max(1, len(opts))
    if is_assertion or has_roman or is_statement:
        return "neet_level"
    if is_tf or len(stem) > 140 or avg_opt_words > 7 or (has_number and len(stem) > 90):
        return "hard"
    if len(stem) < 62 and avg_opt_words <= 3:
        return "easy"
    return "medium"


class ConceptIndex:
    """Scores a question against a chapter's concepts.

    The concept title is weighted far above the body: a stem that names the
    concept is a much stronger signal than one that happens to share vocabulary
    with a long passage.
    """

    TITLE_WEIGHT = 6

    def __init__(self, concepts: list[dict], grounding: dict[str, str]) -> None:
        self.concepts = concepts
        self.profiles: dict[str, dict[str, float]] = {}
        raw: dict[str, dict[str, int]] = {}
        for c in concepts:
            counts: dict[str, int] = {}
            for t in tokens(c["title"]):
                counts[t] = counts.get(t, 0) + self.TITLE_WEIGHT
            for t in tokens(grounding.get(c["slug"], "") + " " + c.get("summary", "")):
                counts[t] = counts.get(t, 0) + 1
            raw[c["slug"]] = counts

        # Inverse concept frequency: a word that appears in every concept of the
        # chapter ("plant", "cell") says nothing about which one a question
        # belongs to, while a word unique to one concept is decisive. Without
        # this, long passages win on sheer volume of common vocabulary.
        n = max(1, len(concepts))
        appears_in: dict[str, int] = {}
        for counts in raw.values():
            for t in counts:
                appears_in[t] = appears_in.get(t, 0) + 1
        for slug, counts in raw.items():
            self.profiles[slug] = {
                t: v * (n / appears_in[t]) for t, v in counts.items()
            }
        # Fallback = the concept with the most grounding text, i.e. the chapter's
        # main body — better than the first section, which is often an intro.
        self.fallback = max(
            concepts, key=lambda c: len(grounding.get(c["slug"], "")), default=None
        )

    def assign(self, stem: str, answer: str, distractors: list[str]) -> tuple[str | None, float]:
        """Score a question against every concept in its chapter.

        The parts are weighted by how much they reveal about what is being
        tested: the correct answer most of all (it names the thing), then the
        stem, then the distractors — which are often drawn from *neighbouring*
        concepts on purpose and would otherwise pull the tagging sideways.
        """
        if not self.concepts:
            return None, 0.0
        weighted: dict[str, float] = {}
        for text, w in ((answer, 3.0), (stem, 2.0), (" ".join(distractors), 0.5)):
            for tok in set(tokens(text)):
                weighted[tok] = weighted.get(tok, 0.0) + w
        if not weighted:
            return (self.fallback or self.concepts[0])["slug"], 0.0
        scores = {
            slug: sum(counts.get(t, 0) * w for t, w in weighted.items())
            for slug, counts in self.profiles.items()
        }
        best = max(scores, key=lambda s: scores[s])
        total = sum(scores.values())
        confidence = scores[best] / total if total else 0.0
        if scores[best] == 0:
            return (self.fallback or self.concepts[0])["slug"], 0.0
        return best, confidence


def bank_path(data_root: str, chapter: BiologyChapter) -> Path:
    return Path(data_root) / BANK_DIR[chapter.ncert_class] / chapter.pdf


def build_chapter(
    chapter: BiologyChapter, data_root: str, concepts: list[dict], grounding: dict[str, str],
    limit: int | None,
) -> dict:
    path = bank_path(data_root, chapter)
    records, _, _, _ = iqb.build(str(path))
    usable = [r for r in records if r["usable"]]

    # Prefer questions that carry the official worked solution: the product
    # shows an explanation after every attempt, and "no explanation available"
    # is a worse experience than a smaller bank.
    usable.sort(key=lambda r: (r["explanation"] is None, r["number"]))
    if limit:
        usable = usable[:limit]

    index = ConceptIndex(concepts, grounding)
    by_concept: dict[str, list[dict]] = {}
    low_conf = 0
    for r in usable:
        opts = r["options"]
        letters = ["a", "b", "c", "d"]
        answer = r["answer_letter"]
        slug, conf = index.assign(
            r["stem"],
            opts.get(answer, ""),
            [v for k, v in opts.items() if k != answer],
        )
        if slug is None:
            continue
        if conf < 0.20:
            low_conf += 1
        by_concept.setdefault(slug, []).append(
            {
                "difficulty": infer_difficulty(r["stem"], [opts[x] for x in letters]),
                "stem": r["stem"],
                # (text, is_correct, rationale, misconception) — rationale and
                # misconception stay null until the enrichment pass runs.
                "options": [[opts[x], x == answer, None, None] for x in letters],
                "explanation": r["explanation"] or "Refer to the NCERT passage for this concept.",
                "common_mistakes": None,
            }
        )
    return {"by_concept": by_concept, "count": sum(len(v) for v in by_concept.values()),
            "low_confidence": low_conf, "parsed": len(records)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data_root")
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0, help="max questions per chapter (0 = all)")
    args = ap.parse_args()

    generated = json.loads(GENERATED.read_text(encoding="utf-8"))
    grounding = generated["ncert_text"]
    concepts_by_chapter = {c["slug"]: c["concepts"] for c in generated["chapters"]}

    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    prior = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}

    out: dict[str, dict] = dict(prior)
    missing: list[str] = []
    totals = low = 0
    for chapter in ALL_CHAPTERS:
        if chapter.slug in CURATED_SLUGS:
            continue  # already has reviewed, enriched questions
        if wanted and chapter.slug not in wanted:
            continue
        concepts = concepts_by_chapter.get(chapter.slug, [])
        if not concepts:
            continue
        if not bank_path(args.data_root, chapter).exists():
            missing.append(chapter.slug)
            continue
        try:
            res = build_chapter(chapter, args.data_root, concepts, grounding, args.limit or None)
        except Exception as exc:
            print(f"  !! {chapter.slug}: {type(exc).__name__}: {exc}", flush=True)
            continue
        out[chapter.slug] = res["by_concept"]
        totals += res["count"]
        low += res["low_confidence"]
        print(
            f"  {chapter.ncert_class[-2:]} ch{chapter.number:02d} "
            f"{chapter.title[:36]:<38} parsed={res['parsed']:<4} kept={res['count']:<4} "
            f"concepts={len(res['by_concept']):<3} low-confidence={res['low_confidence']}",
            flush=True,
        )

    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    grand = sum(len(q) for ch in out.values() for q in ch.values())
    print(
        f"\n{len(out)} chapters · {grand} questions total "
        f"(this run: {totals}, low-confidence {low})"
    )
    print(f"wrote {OUT_JSON.relative_to(BACKEND)} ({OUT_JSON.stat().st_size / 1e6:.1f} MB)")
    if missing:
        print(f"\nno question bank on disk for {len(missing)}: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
