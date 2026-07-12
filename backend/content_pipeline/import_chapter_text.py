"""Full-text NCERT chapter PDF -> ordered, clean reading blocks (for the Reader).

Covers the WHOLE chapter — every section and paragraph, in order — not a slice.
Uses PyMuPDF (fitz) which extracts far cleaner text than pypdf on NCERT's
justified pages. Emits an ordered list of typed blocks + a coverage report so we
can prove nothing was dropped (word-count vs. the raw extraction).

Block types: heading (level 1-3), paragraph, figure, exercise.

Usage:
    cd Application/backend && export PYTHONPATH=.
    python content_pipeline/import_chapter_text.py \
        "/path/to/09 - Biotechnology - Principles and Processes.pdf" 9 \
        content_pipeline/biotechnology/ch09_blocks.json
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata

import fitz  # pymupdf

HEADING_RE = re.compile(r"^(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s+(.+)$")
FIGURE_RE = re.compile(r"^(Fig(?:ure)?\.?\s*\d{1,2}\.\d{1,2})\b[:.]?\s*(.*)$", re.I)
SPECIAL_HEADINGS = {"SUMMARY", "EXERCISES", "EXERCISE"}
# chapter running-header text to strip (upper-cased), per chapter number
CHAPTER_HEADER = {
    9: "BIOTECHNOLOGY : PRINCIPLES AND PROCESSES",
    10: "BIOTECHNOLOGY AND ITS APPLICATIONS",
}
# precise section -> concept slug map (best quality for the launch unit)
SECTION_CONCEPT = {
    9: {
        "9.1": "bt-principles", "9.2": "bt-restriction-enzymes",
        "9.2.1": "bt-restriction-enzymes", "9.2.2": "bt-cloning-vectors",
        "9.2.3": "bt-competent-host", "9.3": "bt-rdna-process",
        "9.3.1": "bt-rdna-process", "9.3.2": "bt-restriction-enzymes",
        "9.3.3": "bt-pcr", "9.3.4": "bt-competent-host",
        "9.3.5": "bt-bioreactors", "9.3.6": "bt-bioreactors",
    },
    10: {
        "10.1": "bt-agriculture", "10.2": "bt-medicine",
        "10.2.1": "bt-medicine", "10.2.2": "bt-medicine", "10.2.3": "bt-medicine",
        "10.3": "bt-transgenic-animals", "10.4": "bt-ethics-biosafety",
    },
}


_SMALL = {"of", "and", "the", "with", "for", "in", "to", "a", "an", "on", "at", "by", "from", "as"}
_ACRONYMS = {"dna", "rna", "pcr", "efb", "adh", "ada", "geac", "gm", "gmo", "hiv", "elisa", "bt"}


def _is_allcaps(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def _titlecase(s: str) -> str:
    words = s.split()
    out = []
    for i, w in enumerate(words):
        lw = re.sub(r"[^a-z]", "", w.lower())
        if lw in _ACRONYMS:
            out.append(w.upper())
        elif i > 0 and lw in _SMALL:
            out.append(lw)
        elif w[:1].isalpha():
            out.append(w[:1].upper() + w[1:].lower())
        else:
            out.append(w)
    return " ".join(out)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return s


def _clean_block(raw: str) -> str:
    """Join a block's visual lines into one clean paragraph (de-hyphenate)."""
    lines = [ln.strip() for ln in _norm(raw).splitlines() if ln.strip()]
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif out.endswith("-") and ln[:1].islower():
            out = out[:-1] + ln  # de-hyphenate word split across lines
        else:
            out = out + " " + ln
    return re.sub(r"\s+", " ", out).strip()


def _is_header_footer(text: str, chapter: int) -> bool:
    t = text.strip()
    if not t:
        return True
    if re.fullmatch(r"\d{1,4}", t):
        return True
    if t.upper() in ("BIOLOGY",):
        return True
    if t.upper() == CHAPTER_HEADER.get(chapter, "").upper():
        return True
    if t.startswith("Reprint"):
        return True
    # header line like "164 BIOLOGY" or "BIOTECHNOLOGY ... 165"
    stripped = re.sub(r"\d+", "", t).strip()
    if stripped.upper() in ("BIOLOGY", CHAPTER_HEADER.get(chapter, "").upper()) and len(t) < 60:
        return True
    return False


def _looks_like_toc(text: str) -> bool:
    """A contents block: 3+ section-numbered lines stacked together."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    numbered = sum(1 for ln in lines if HEADING_RE.match(ln.strip()))
    return numbered >= 3


def build(path: str, chapter: int) -> tuple[list[dict], dict]:
    doc = fitz.open(path)
    raw_words = 0
    for p in doc:
        raw_words += len(_norm(p.get_text("text")).split())

    blocks: list[dict] = []
    order = 0
    current_section = None
    seen_sections: set[str] = set()
    concept_map = SECTION_CONCEPT.get(chapter, {})

    for pi, page in enumerate(doc):
        raw_blocks = page.get_text("blocks")  # (x0,y0,x1,y1,text,no,type)
        raw_blocks.sort(key=lambda b: (round(b[1]), round(b[0])))  # reading order
        for b in raw_blocks:
            if b[6] != 0:  # non-text (image) block
                continue
            block_raw = b[4]
            if _looks_like_toc(block_raw):
                continue
            text = _clean_block(block_raw)
            if not text or _is_header_footer(text, chapter):
                continue
            # unit-opener navigation ("Chapter 9 …") and standalone "CHAPTER 9"
            if re.match(r"^Chapter\s+\d+\b", text) or re.fullmatch(r"CHAPTER\s+\d+", text, re.I):
                continue

            fig = FIGURE_RE.match(text)
            head = HEADING_RE.match(text)
            special = text.strip().upper() in SPECIAL_HEADINGS

            if head and len(text) < 90:
                section = head.group(1)
                title = head.group(2).strip()
                level = section.count(".")
                # Main sections (X.Y) appear twice: a title-case overview on the
                # opener and the real ALL-CAPS heading in the body. Keep only the
                # body (ALL-CAPS) one; skip the overview without marking it seen.
                if level == 1 and not _is_allcaps(title):
                    continue
                if section in seen_sections:
                    continue
                seen_sections.add(section)
                current_section = section
                blocks.append({
                    "order_index": order, "type": "heading", "level": level,
                    "text": _titlecase(title) if _is_allcaps(title) else title,
                    "section_ref": section, "page": pi,
                    "concept_slug": concept_map.get(section),
                })
                order += 1
            elif special:
                current_section = None
                blocks.append({
                    "order_index": order, "type": "heading", "level": 1,
                    "text": text.strip().title(), "section_ref": None, "page": pi,
                    "concept_slug": None,
                })
                order += 1
            elif fig:
                blocks.append({
                    "order_index": order, "type": "figure", "level": None,
                    "text": text, "section_ref": current_section, "page": pi,
                    "concept_slug": concept_map.get(current_section or ""),
                })
                order += 1
            else:
                blocks.append({
                    "order_index": order, "type": "paragraph", "level": None,
                    "text": text, "section_ref": current_section, "page": pi,
                    "concept_slug": concept_map.get(current_section or ""),
                })
                order += 1

    kept_words = sum(len(b["text"].split()) for b in blocks)
    report = {
        "pdf_pages": doc.page_count,
        "blocks": len(blocks),
        "headings": sum(1 for b in blocks if b["type"] == "heading"),
        "paragraphs": sum(1 for b in blocks if b["type"] == "paragraph"),
        "figures": sum(1 for b in blocks if b["type"] == "figure"),
        "raw_words": raw_words,
        "kept_words": kept_words,
        "coverage_pct": round(100 * kept_words / max(1, raw_words), 1),
    }
    return blocks, report


def main():
    path, chapter, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    blocks, report = build(path, chapter)
    json.dump(blocks, open(out, "w"), ensure_ascii=False, indent=2)
    print("FILE:", path.split("/")[-1])
    for k, v in report.items():
        print(f"  {k}: {v}")
    if report["coverage_pct"] < 90:
        print("  ⚠️  coverage < 90% — investigate dropped content")
    print("  wrote:", out)
    print("\n--- first 6 blocks ---")
    for b in blocks[:6]:
        tag = f"[{b['type']}{('/L'+str(b['level'])) if b['level'] else ''}]"
        print(f"  {tag} {b['text'][:80]}")


if __name__ == "__main__":
    main()
