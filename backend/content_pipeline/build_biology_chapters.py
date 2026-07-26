"""Build the whole Biology reader — all 32 NCERT chapters — from the catalogue.

Wraps `import_chapter_text.build()` and adds the two things that were previously
hand-written per chapter and therefore didn't scale past eight:

  1. **Chapter identity comes from the catalogue.** Running headers and output
     filenames are looked up rather than hard-coded, which also fixes the
     Class 11 / Class 12 chapter-9 filename collision.

  2. **Concepts are derived from the chapter's own section headings.** NCERT
     numbers its sections (3.1, 3.2, …) and those divisions *are* the concept
     structure a student is taught. Deriving them is deterministic and
     verifiable; inventing them with an LLM would not be, and this codebase's
     prime directive is that content is traceable to source.

Curated chapters (Biotechnology, Human Physiology) already carry reviewed
concepts, questions and prerequisite edges. They keep their hand-tuned
section→concept maps and are never overwritten here.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/build_biology_chapters.py <data-root> [--only slug,slug]

    <data-root> is the folder containing "CLass 11 TextBook" / "Class 12 TextBook".

Outputs:
    app/db/reading_data/<file_key>_blocks.json      reader blocks per chapter
    app/db/biology_chapters.json                   chapters + concepts + grounding
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import content_pipeline.import_chapter_text as ict
from app.db.biology_catalogue import (
    ALL_CHAPTERS,
    CURATED_SLUGS,
    BiologyChapter,
    concept_prefix,
    textbook_dir,
)

BACKEND = Path(__file__).resolve().parents[1]
READING_DIR = BACKEND / "app" / "db" / "reading_data"
OUT_JSON = BACKEND / "app" / "db" / "biology_chapters.json"

# Words per minute a Class 11/12 student reads dense textbook prose. Used only to
# estimate `learn_minutes` for the planner; deliberately conservative.
READING_WPM = 130
# Grounding passages are what the tutor retrieves and cites. Long enough to
# actually answer from, short enough to stay a single coherent passage.
MAX_GROUNDING_CHARS = 6000
MIN_GROUNDING_CHARS = 220

_STOP_TITLES = {"summary", "exercises", "exercise"}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)[:60]


# A chapter modelled as one or two concepts is useless for mastery tracking —
# "Populations" covering all of Organisms and Populations tells a student
# nothing about what to revise. Below this count we drop a level and use the
# subsections, which is how the chapter is actually taught anyway.
MIN_CONCEPTS_PER_CHAPTER = 4


def _parent(section_ref: str) -> str:
    parts = section_ref.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else section_ref


def plan_sections(headings: list[tuple[str, str]]) -> dict[str, str]:
    """Decide which section refs become concepts, and map every ref onto one.

    NCERT's numbered divisions *are* the concept structure, but the depth that
    carries the meaning varies: most chapters split sensibly at `x.y`, while a
    few (Organisms and Populations, Biodiversity, Animal Kingdom) put everything
    under one or two umbrella sections and do the real teaching at `x.y.z`.

    So: prefer top-level sections, and if that yields too few, expand any
    top-level section that has subsections into those subsections. Sections
    without subsections stay as they are, so nothing is lost either way.
    """
    tops = [ref for ref, _ in headings if ref.count(".") == 1]
    subs_by_top: dict[str, list[str]] = {}
    for ref, _ in headings:
        if ref.count(".") >= 2:
            subs_by_top.setdefault(_parent(ref), []).append(ref)

    if len(tops) >= MIN_CONCEPTS_PER_CHAPTER:
        return {ref: _parent(ref) for ref, _ in headings}

    chosen: dict[str, str] = {}
    for top in tops:
        subs = subs_by_top.get(top, [])
        if len(subs) >= 2:
            chosen[top] = top  # the section's own intro prose stays with it
            for s in subs:
                chosen[s] = s
        else:
            chosen[top] = top
            for s in subs:
                chosen[s] = top
    return chosen


def derive_concepts(blocks: list[dict], chapter: BiologyChapter) -> list[dict]:
    """Turn the chapter's numbered sections into concepts, in reading order."""
    prefix = concept_prefix(chapter)
    headings = [
        (b["section_ref"], b["text"].strip())
        for b in blocks
        if b["type"] == "heading" and b.get("section_ref")
    ]
    section_map = plan_sections(headings)

    order: list[str] = []
    titles: dict[str, str] = {}
    subsections: dict[str, list[str]] = {}
    paragraphs: dict[str, list[str]] = {}

    heading_titles = dict(headings)
    for b in blocks:
        ref = b.get("section_ref")
        sec = section_map.get(ref) if ref else None
        if sec is None:
            continue
        if b["type"] == "heading":
            if ref == sec:  # this heading *is* the concept
                if sec not in titles:
                    titles[sec] = b["text"].strip()
                    order.append(sec)
            else:  # folded under a concept: becomes a learning objective
                subsections.setdefault(sec, []).append(b["text"].strip())
        elif b["type"] == "paragraph":
            paragraphs.setdefault(sec, []).append(b["text"])

    concepts: list[dict] = []
    used_slugs: set[str] = set()
    for i, sec in enumerate(order):
        title = titles.get(sec) or heading_titles.get(sec, sec)
        if title.lower() in _STOP_TITLES:
            continue
        body = paragraphs.get(sec, [])
        if not body:
            # A heading with no prose beneath it is a layout artefact, not a
            # concept — skip rather than seed an empty shell.
            continue

        base = f"{prefix}-{slugify(title)}"
        slug = base
        n = 2
        while slug in used_slugs:
            slug = f"{base}-{n}"
            n += 1
        used_slugs.add(slug)

        words = sum(len(p.split()) for p in body)
        summary = body[0]
        if len(summary) > 320:
            cut = summary[:320].rsplit(" ", 1)[0]
            summary = cut + "…"

        objectives: list[tuple[str, str]] = []
        for sub in subsections.get(sec, [])[:4]:
            objectives.append((f"Explain {sub[0].lower()}{sub[1:]}", "understand"))
        if not objectives:
            objectives.append((f"Explain {title[0].lower()}{title[1:]}", "understand"))
        objectives.append((f"Apply {title[0].lower()}{title[1:]} to NEET-style questions", "apply"))

        concepts.append(
            {
                "slug": slug,
                "title": title,
                "summary": summary,
                # Derived structurally, so difficulty is left at the syllabus
                # midpoint rather than guessed. The learning model re-estimates
                # it from real attempts anyway.
                "difficulty": 3,
                "minutes": max(6, min(45, round(words / READING_WPM) + 4)),
                "objectives": objectives,
                "prereqs": [],
                # Auto-derived chapters ship no questions: a real, answer-keyed
                # bank is a separate import, and inventing MCQs here would break
                # the grounding guarantee.
                "questions": [],
                "section_ref": sec,
                "_words": words,
            }
        )
        # Reading order is meaningful; keep it explicit for the seed.
        concepts[-1]["display_order"] = i
    return concepts


def derive_grounding(blocks: list[dict], concepts: list[dict]) -> dict[str, str]:
    """The passages the tutor retrieves and cites, straight from NCERT prose."""
    headings = [
        (b["section_ref"], b["text"].strip())
        for b in blocks
        if b["type"] == "heading" and b.get("section_ref")
    ]
    section_map = plan_sections(headings)
    by_section: dict[str, list[str]] = {}
    for b in blocks:
        if b["type"] != "paragraph":
            continue
        sec = section_map.get(b.get("section_ref"))
        if sec:
            by_section.setdefault(sec, []).append(b["text"])

    out: dict[str, str] = {}
    for c in concepts:
        body = by_section.get(c["section_ref"], [])
        text = f"{c['title']}\n\n" + "\n\n".join(body)
        if len(text) > MAX_GROUNDING_CHARS:
            text = text[:MAX_GROUNDING_CHARS].rsplit("\n\n", 1)[0]
        if len(text) >= MIN_GROUNDING_CHARS:
            out[c["slug"]] = text
    return out


def tag_blocks(blocks: list[dict], concepts: list[dict]) -> None:
    """Point every block at the concept whose section it lives in, so reading a
    section marks that concept started and feeds the planner."""
    headings = [
        (b["section_ref"], b["text"].strip())
        for b in blocks
        if b["type"] == "heading" and b.get("section_ref")
    ]
    section_map = plan_sections(headings)
    by_section = {c["section_ref"]: c["slug"] for c in concepts}
    for b in blocks:
        sec = section_map.get(b.get("section_ref"))
        if sec and sec in by_section:
            b["concept_slug"] = by_section[sec]


def derive_from_blocks(chapter: BiologyChapter) -> dict:
    """Re-derive concepts and grounding from a blocks file already on disk.

    Extraction is the slow half (PDF parse + figure rendering); concept
    derivation is pure data transformation. When the section→concept logic
    changes — or a run is interrupted after the blocks were written — this
    rebuilds the seed payload in milliseconds instead of minutes.
    """
    path = READING_DIR / chapter.blocks_file
    blocks = json.loads(path.read_text(encoding="utf-8"))
    curated = chapter.slug in CURATED_SLUGS
    concepts: list[dict] = []
    grounding: dict[str, str] = {}
    if not curated:
        concepts = derive_concepts(blocks, chapter)
        grounding = derive_grounding(blocks, concepts)
        tag_blocks(blocks, concepts)
        path.write_text(json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "chapter": chapter,
        "report": {
            "blocks": len(blocks),
            "coverage_pct": 100.0,  # not recomputed: the PDF was not re-read
        },
        "concepts": concepts,
        "grounding": grounding,
        "curated": curated,
    }


def build_chapter(chapter: BiologyChapter, data_root: str) -> dict:
    pdf = Path(textbook_dir(data_root, chapter.ncert_class)) / chapter.pdf
    if not pdf.exists():
        raise FileNotFoundError(pdf)

    # `import_chapter_text` keys its header/concept maps by bare chapter number,
    # which collides across classes. Scope them to this chapter for the run.
    saved_header, saved_section = ict.CHAPTER_HEADER, ict.SECTION_CONCEPT
    curated = chapter.slug in CURATED_SLUGS
    ict.CHAPTER_HEADER = {chapter.number: chapter.header}
    ict.SECTION_CONCEPT = (
        {chapter.number: saved_section.get(chapter.number, {})} if curated else {}
    )
    try:
        blocks, report = ict.build(str(pdf), chapter.number)
    finally:
        ict.CHAPTER_HEADER, ict.SECTION_CONCEPT = saved_header, saved_section

    concepts: list[dict] = []
    grounding: dict[str, str] = {}
    if not curated:
        concepts = derive_concepts(blocks, chapter)
        grounding = derive_grounding(blocks, concepts)
        tag_blocks(blocks, concepts)

    (READING_DIR / chapter.blocks_file).write_text(
        json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {
        "chapter": chapter,
        "report": report,
        "concepts": concepts,
        "grounding": grounding,
        "curated": curated,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data_root", help='folder holding "CLass 11 TextBook" / "Class 12 TextBook"')
    ap.add_argument("--only", default="", help="comma-separated chapter slugs to rebuild")
    ap.add_argument(
        "--from-blocks",
        action="store_true",
        help="re-derive concepts from existing blocks files instead of re-reading the PDFs",
    )
    args = ap.parse_args()

    READING_DIR.mkdir(parents=True, exist_ok=True)
    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    chapters = [c for c in ALL_CHAPTERS if not wanted or c.slug in wanted]

    results = []
    failures: list[tuple[str, str]] = []
    for chapter in chapters:
        try:
            res = (
                derive_from_blocks(chapter)
                if args.from_blocks
                else build_chapter(chapter, args.data_root)
            )
        except Exception as exc:  # keep going: one bad PDF must not stall 31 others
            failures.append((chapter.slug, f"{type(exc).__name__}: {exc}"))
            print(f"  !! {chapter.slug}: {exc}", flush=True)
            continue
        results.append(res)
        r = res["report"]
        tag = "curated" if res["curated"] else f"{len(res['concepts'])} concepts"
        print(
            f"  {chapter.ncert_class[-2:]} ch{chapter.number:02d}  {chapter.title[:38]:<38} "
            f"blocks={r['blocks']:<5} coverage={r['coverage_pct']:>5}%  {tag}",
            flush=True,
        )

    # ---- emit the generated seed payload (auto-derived chapters only) ----
    fresh = {
        res["chapter"].slug: {
            "class": res["chapter"].ncert_class,
            "number": res["chapter"].number,
            "title": res["chapter"].title,
            "slug": res["chapter"].slug,
            "branch": res["chapter"].branch,
            "concepts": [
                {k: v for k, v in c.items() if not k.startswith("_")} for c in res["concepts"]
            ],
        }
        for res in results
        if not res["curated"]
    }
    grounding = {k: v for res in results for k, v in res["grounding"].items()}

    # A partial run (--only) updates the payload rather than truncating it, so
    # one chapter can be re-extracted without rebuilding the other thirty-one.
    #
    # A *full* run must NOT merge: the payload is keyed by chapter slug, so
    # merging after a slug is corrected in the catalogue leaves the old key
    # behind and the seed then creates two chapters for one NCERT chapter.
    if wanted and OUT_JSON.exists():
        prior = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        merged = {c["slug"]: c for c in prior.get("chapters", [])}
        merged.update(fresh)
        fresh = merged
        grounding = {**prior.get("ncert_text", {}), **grounding}

    ordered = sorted(fresh.values(), key=lambda c: (c["class"], c["number"]))
    payload = {"chapters": ordered, "ncert_text": grounding}
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    low = [
        (res["chapter"].slug, res["report"]["coverage_pct"])
        for res in results
        if res["report"]["coverage_pct"] < 90
    ]
    print(
        f"\n{len(results)}/{len(chapters)} chapters built · "
        f"{len(payload['chapters'])} auto-derived · "
        f"{sum(len(c['concepts']) for c in payload['chapters'])} concepts · "
        f"{len(payload['ncert_text'])} grounding passages"
    )
    print(f"wrote {OUT_JSON.relative_to(BACKEND)}")
    if low:
        print("\n⚠️  coverage below 90% — investigate dropped content:")
        for slug, pct in low:
            print(f"   {slug}: {pct}%")
    if failures:
        print("\n⚠️  failed chapters:")
        for slug, err in failures:
            print(f"   {slug}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
