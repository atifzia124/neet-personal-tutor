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
import os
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
    # Human Physiology unit (Class 11)
    14: "BREATHING AND EXCHANGE OF GASES",
    15: "BODY FLUIDS AND CIRCULATION",
    16: "EXCRETORY PRODUCTS AND THEIR ELIMINATION",
    17: "LOCOMOTION AND MOVEMENT",
    18: "NEURAL CONTROL AND COORDINATION",
    19: "CHEMICAL COORDINATION AND INTEGRATION",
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
    # Human Physiology unit (Class 11) — mirrors build_dataset_hp.SECTION_CONCEPT
    14: {
        "14.1": "resp-organs", "14.1.1": "resp-organs", "14.2": "resp-breathing",
        "14.3": "resp-gas-exchange", "14.4": "resp-gas-transport",
        "14.4.1": "resp-gas-transport", "14.4.2": "resp-gas-transport",
        "14.5": "resp-regulation", "14.6": "resp-disorders",
    },
    15: {
        "15.1": "circ-blood", "15.1.1": "circ-blood", "15.1.2": "circ-blood",
        "15.1.3": "circ-blood-groups", "15.1.4": "circ-coagulation", "15.2": "circ-lymph",
        "15.3": "circ-heart", "15.3.1": "circ-heart", "15.3.2": "circ-cardiac-cycle",
        "15.3.3": "circ-cardiac-cycle", "15.4": "circ-double", "15.5": "circ-regulation",
        "15.6": "circ-disorders",
    },
    16: {
        "16.1": "exc-system", "16.2": "exc-urine-formation", "16.3": "exc-tubule",
        "16.4": "exc-concentration", "16.5": "exc-regulation", "16.6": "exc-micturition",
        "16.7": "exc-other-organs", "16.8": "exc-disorders",
    },
    17: {
        "17.1": "loco-movement-types", "17.2": "loco-muscle", "17.2.1": "loco-muscle",
        "17.2.2": "loco-contraction", "17.3": "loco-skeleton", "17.4": "loco-joints",
        "17.5": "loco-disorders",
    },
    18: {
        "18.1": "neuro-system", "18.2": "neuro-system", "18.3": "neuro-neuron",
        "18.3.1": "neuro-impulse", "18.3.2": "neuro-synapse", "18.4": "neuro-brain",
        "18.4.1": "neuro-brain", "18.4.2": "neuro-brain", "18.4.3": "neuro-brain",
    },
    19: {
        "19.1": "endo-intro", "19.2": "endo-intro",
        "19.2.1": "endo-hypothalamus-pituitary", "19.2.2": "endo-hypothalamus-pituitary",
        "19.2.3": "endo-pineal-thymus", "19.2.6": "endo-pineal-thymus",
        "19.2.4": "endo-thyroid-parathyroid", "19.2.5": "endo-thyroid-parathyroid",
        "19.2.7": "endo-adrenal", "19.2.8": "endo-pancreas",
        "19.2.9": "endo-gonads", "19.2.10": "endo-gonads",
        "19.3": "endo-other", "19.4": "endo-hormone-action",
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


TABLE_RE = re.compile(r"^(Table\s+\d{1,2}\.\d{1,2})\b[:.]?\s*(.*)", re.I)
NAME_RE = re.compile(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z.]+){1,2}$")  # stray "Alfonso Corti"

# Set by main() when figures/tables should be rendered to disk.
FIGDIR: str | None = None
FIGURL: str = "/book-figures"


def _chapter_title(chapter: int) -> str:
    raw = CHAPTER_HEADER.get(chapter, "")
    return _titlecase(raw).replace(" :", ":") if raw else f"Chapter {chapter}"


def _caption_kind(text: str):
    """Return ('figure'|'table', ref) if this block is a figure/table caption."""
    m = FIGURE_RE.match(text)
    if m:
        ref = re.search(r"\d{1,2}\.\d{1,2}", m.group(1))
        return ("figure", ref.group(0)) if ref else None
    m = TABLE_RE.match(text)
    if m:
        ref = re.search(r"\d{1,2}\.\d{1,2}", m.group(1))
        return ("table", ref.group(0)) if ref else None
    return None


def _page_shapes(page) -> list:
    """Vector-drawing + non-background image rects — the visual extent of figures."""
    pw, ph = page.rect.width, page.rect.height
    rects = [d["rect"] for d in page.get_drawings()]
    for im in page.get_images(full=True):
        for r in page.get_image_rects(im[0]):
            if r.width * r.height < 0.80 * pw * ph:  # skip full-page backgrounds
                rects.append(r)
    return [r for r in rects if r.width > 4 and r.height > 4]


def _caption_region(page, cap, kind, shapes, body, texts, x_lo, x_hi):
    """Clip rect for a figure/table: grow OUT from the caption through visually
    contiguous shapes (stopping at any whitespace gap), so the region hugs the
    figure/table and never swallows the body paragraphs around it."""
    crect = fitz.Rect(cap[0], cap[1], cap[2], cap[3])
    cy0, cy1 = cap[1], cap[3]
    REACH = 60  # how far from the caption to find the figure/table's first shape
    BRIDGE = 22  # whitespace to bridge once inside the figure/table

    def in_col(r):
        return r.x1 > x_lo - 14 and r.x0 < x_hi + 14

    def grow(direction: int, items):
        reg = fitz.Rect(crect)
        idx = [i for i, r in enumerate(items) if in_col(r) and r.height > 3]
        used: set[int] = set()
        changed = True
        while changed:
            changed = False
            gap = BRIDGE if reg.height > crect.height + 1 else REACH
            for i in idx:
                if i in used:
                    continue
                r = items[i]
                if direction > 0 and cy1 - 3 <= r.y0 <= reg.y1 + gap:
                    reg |= r; used.add(i); changed = True
                elif direction < 0 and reg.y0 - gap <= r.y1 <= cy0 + 3:
                    reg |= r; used.add(i); changed = True
        return reg

    prefer = 1 if kind == "table" else -1  # tables sit below their caption, figures above
    reg = grow(prefer, shapes)
    if reg.height <= crect.height + 6:  # nothing that side — try the other
        reg = grow(-prefer, shapes)
    if reg.height <= crect.height + 6:  # borderless table: grow through text rows
        txt = [fitz.Rect(t[0], t[1], t[2], t[3]) for t in texts
               if not _caption_kind(_clean_block(t[4]))]
        reg = grow(prefer, txt) if kind == "table" else grow(-prefer, txt)
    reg.x0 = max(reg.x0 - 5, x_lo - 10)
    reg.x1 = min(reg.x1 + 5, x_hi + 10)
    reg.y0 -= 4
    reg.y1 += 4
    return reg


def _render(page, reg, chapter, kind, ref) -> str | None:
    if not FIGDIR or reg.height < 24 or reg.width < 50:
        return None
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=reg)
    fn = f"ch{chapter:02d}_{kind}_{ref.replace('.', '_')}.png"
    # write bytes (truncate in place) rather than pix.save(), which unlinks first
    with open(os.path.join(FIGDIR, fn), "wb") as fh:
        fh.write(pix.tobytes("png"))
    return f"{FIGURL}/{fn}"


def build(path: str, chapter: int) -> tuple[list[dict], dict]:
    doc = fitz.open(path)
    raw_words = 0
    for p in doc:
        if re.search(r"(?m)^\s*UNIT\s+\d+\s*$", p.get_text("text")):
            continue
        raw_words += len(_norm(p.get_text("text")).split())

    blocks: list[dict] = []
    order = 0
    current_section = None
    seen_sections: set[str] = set()
    seen_heading = False
    concept_map = SECTION_CONCEPT.get(chapter, {})

    for pi, page in enumerate(doc):
        if re.search(r"(?m)^\s*UNIT\s+\d+\s*$", page.get_text("text")):
            continue
        raw_blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
        raw_blocks.sort(key=lambda b: (round(b[1]), round(b[0])))  # reading order

        # ---- pass 1: render figures/tables, collect caption + suppression info ----
        x_lo = min((b[0] for b in raw_blocks), default=0)
        x_hi = max((b[2] for b in raw_blocks), default=page.rect.width)
        content_w = x_hi - x_lo
        body = [b for b in raw_blocks
                if (b[2] - b[0]) > 0.45 * content_w and len(b[4].split()) > 12
                and not _caption_kind(_clean_block(b[4]))]
        shapes = _page_shapes(page)
        cap_img: dict[int, tuple] = {}   # id(block) -> (kind, ref, image_url)
        regions: list[tuple] = []        # (Rect, kind) for text suppression
        # Only isolate + suppress figure/table regions when we are actually
        # rendering images (FIGDIR set). Otherwise NOTHING is removed — every
        # paragraph is kept so the text stays complete, exactly like NCERT.
        if FIGDIR:
            for b in raw_blocks:
                ck = _caption_kind(_clean_block(b[4]))
                if not ck:
                    continue
                kind, ref = ck
                reg = _caption_region(page, b, kind, shapes, body, raw_blocks, x_lo, x_hi)
                cap_img[id(b)] = (kind, ref, _render(page, reg, chapter, kind, ref))
                regions.append((reg, kind))

        def suppressed(b) -> bool:
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            for reg, kind in regions:
                if reg.x0 <= cx <= reg.x1 and reg.y0 <= cy <= reg.y1:
                    if kind == "table" or len(b[4].split()) <= 14:  # labels/cells only
                        return True
            return False

        # ---- pass 2: classify ----
        for b in raw_blocks:
            block_raw = b[4]
            if id(b) in cap_img:  # figure/table caption -> image block
                kind, ref, url = cap_img[id(b)]
                cap_text = re.sub(
                    r"\b((?:Figure|Table)\s+\d+\.\d+)\b(?:\s+\1\b)+", r"\1",
                    _clean_block(block_raw), flags=re.I,
                )
                blocks.append({
                    "order_index": order, "type": kind, "level": None,
                    "text": cap_text, "section_ref": current_section,
                    "page": pi, "concept_slug": concept_map.get(current_section or ""),
                    "image": url,
                })
                order += 1
                continue
            ck = _caption_kind(_clean_block(block_raw))
            if ck:  # figure/table caption with no rendered image (figures deferred)
                kind, ref = ck
                cap_text = re.sub(
                    r"\b((?:Figure|Table)\s+\d+\.\d+)\b(?:\s+\1\b)+", r"\1",
                    _clean_block(block_raw), flags=re.I,
                )
                blocks.append({
                    "order_index": order, "type": kind, "level": None,
                    "text": cap_text, "section_ref": current_section, "page": pi,
                    "concept_slug": concept_map.get(current_section or ""), "image": None,
                })
                order += 1
                continue
            if suppressed(b):  # figure label / table cell now inside the image
                continue
            if _looks_like_toc(block_raw):
                continue
            text = _clean_block(block_raw)
            if not text or _is_header_footer(text, chapter):
                continue
            if re.match(r"^Chapter\s+\d+\b", text) or re.fullmatch(r"CHAPTER\s+\d+", text, re.I):
                continue
            residual = re.sub(r"(?i)\bchapter\s+\d+\b", "", text).strip()
            if re.search(r"\bCHAPTER\s+\d+\b", text, re.I) and residual and _is_allcaps(residual):
                continue
            if re.match(r"^[A-Z][A-Z.'\- ]{4,},.*\bborn\b", text) or re.fullmatch(r"\(\d{4}\s*[–\-]\s*\d{4}\)", text):
                continue
            if _is_allcaps(text) and text.upper() in CHAPTER_HEADER.get(chapter, "").upper():
                continue
            # stray scientist name ("Alfonso Corti") sitting before the chapter body
            if not seen_heading and NAME_RE.match(text) and len(text) < 32:
                continue

            head = HEADING_RE.match(text)
            special = text.strip().upper() in SPECIAL_HEADINGS

            if head and len(text) < 90:
                section = head.group(1)
                title = head.group(2).strip()
                level = section.count(".")
                if level == 1 and not _is_allcaps(title):
                    continue
                if section in seen_sections:
                    continue
                seen_sections.add(section)
                current_section = section
                seen_heading = True
                blocks.append({
                    "order_index": order, "type": "heading", "level": level,
                    "text": _titlecase(title) if _is_allcaps(title) else title,
                    "section_ref": section, "page": pi,
                    "concept_slug": concept_map.get(section),
                })
                order += 1
            elif special:
                current_section = None
                seen_heading = True
                blocks.append({
                    "order_index": order, "type": "heading", "level": 1,
                    "text": text.strip().title(), "section_ref": None, "page": pi,
                    "concept_slug": None,
                })
                order += 1
            else:
                blocks.append({
                    "order_index": order, "type": "paragraph", "level": None,
                    "text": text, "section_ref": current_section, "page": pi,
                    "concept_slug": concept_map.get(current_section or ""),
                })
                order += 1

    # prepend the chapter title as the opening block, then renumber
    blocks.insert(0, {
        "order_index": 0, "type": "heading", "level": 0, "text": _chapter_title(chapter),
        "section_ref": None, "page": 0, "concept_slug": None,
    })
    for i, b in enumerate(blocks):
        b["order_index"] = i

    kept_words = sum(len(b["text"].split()) for b in blocks if b["type"] in ("paragraph", "heading"))
    report = {
        "pdf_pages": doc.page_count,
        "blocks": len(blocks),
        "headings": sum(1 for b in blocks if b["type"] == "heading"),
        "paragraphs": sum(1 for b in blocks if b["type"] == "paragraph"),
        "figures": sum(1 for b in blocks if b["type"] == "figure"),
        "tables": sum(1 for b in blocks if b["type"] == "table"),
        "images_rendered": sum(1 for b in blocks if b.get("image")),
        "raw_words": raw_words,
        "kept_words": kept_words,
        "coverage_pct": round(100 * kept_words / max(1, raw_words), 1),
    }
    return blocks, report


def main():
    global FIGDIR, FIGURL
    path, chapter, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    # optional: python import_chapter_text.py <pdf> <ch> <out.json> <figdir> [figurl]
    if len(sys.argv) > 4:
        FIGDIR = sys.argv[4]
        os.makedirs(FIGDIR, exist_ok=True)
    if len(sys.argv) > 5:
        FIGURL = sys.argv[5].rstrip("/")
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
        tag = f"[{b['type']}{('/L'+str(b['level'])) if b['level'] is not None else ''}]"
        img = "  🖼" if b.get("image") else ""
        print(f"  {tag} {b['text'][:76]}{img}")


if __name__ == "__main__":
    main()
