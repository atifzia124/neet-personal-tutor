"""Question-bank PDF -> structured questions.

Handles the NEET question-bank layout:
  - Questions section:  "N. <stem> a) .. b) .. c) .. d) .."
  - ANSWER KEY grid:    "1) a 2) b 3) c 4) c ..."   (authoritative, all questions)
  - HINTS AND SOLUTIONS: "N (x)\n<explanation>"       (subset)

Outputs a list of records and prints a validation report.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pypdf import PdfReader

PAGE_HDR = re.compile(r"P\s*a\s*g\s*e\s*\|\s*\d+")
RUN_HDR = re.compile(r"NEET BIOLOGY|BIOTECHNOLOGY[^\n]*|:\s*ANSWER KEY\s*:|:\s*HINTS AND SOLUTIONS\s*:")
# figure/diagram dependence — these questions need an image we can't extract
FIGURE_RE = re.compile(
    r"\b(diagram|figure|given below|shown below|following graph|in the figure|"
    r"label(l)?ed|the image|adjacent figure|study the)\b",
    re.I,
)


def _clean(s: str) -> str:
    s = PAGE_HDR.sub(" ", s)
    s = RUN_HDR.sub(" ", s)
    s = s.replace("\n", " ")
    # NFKC folds mathematical-italic unicode (e.g. 'A' U+1D434) and ℃ to ASCII
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("−", "-").replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def load_sections(path: str):
    reader = PdfReader(path)
    pages = []
    for p in reader.pages:
        try:
            pages.append(p.extract_text() or "")
        except Exception:
            pages.append("")
    full = "\n".join(pages)
    # split points
    ak = re.search(r":\s*ANSWER KEY\s*:", full)
    hs = re.search(r":\s*HINTS AND SOLUTIONS\s*:", full)
    q_end = ak.start() if ak else (hs.start() if hs else len(full))
    questions = full[:q_end]
    answer_key = full[ak.end():hs.start()] if (ak and hs) else (full[ak.end():] if ak else "")
    solutions = full[hs.end():] if hs else ""
    return questions, answer_key, solutions


def parse_answer_key(text: str) -> dict[int, str]:
    return {int(n): l.lower() for n, l in re.findall(r"(\d{1,3})\)\s*([a-dA-D])", text)}


def parse_solutions(text: str) -> dict[int, str]:
    out: dict[int, str] = {}
    matches = list(re.finditer(r"(?<![\d.])(\d{1,3})\s*\(([a-dA-D])\)", text))
    for i, m in enumerate(matches):
        n = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        expl = _clean(text[start:end])
        if n not in out and len(expl) > 3:
            out[n] = expl
    return out


# stem then a) b) c) d) — non-greedy, dotall; interior "(a)"/"(b)" are safe
OPT_RE = re.compile(
    r"(?s)(?P<stem>.*?)(?:^|\s)a\)\s*(?P<a>.+?)\s+b\)\s*(?P<b>.+?)\s+c\)\s*(?P<c>.+?)\s+d\)\s*(?P<d>.+)"
)


def parse_questions(text: str) -> dict[int, dict]:
    # block boundaries: a number followed by ". " at a line start (after newline)
    marks = list(re.finditer(r"(?:^|\n)\s*(\d{1,3})\.\s", text))
    blocks: dict[int, str] = {}
    for i, m in enumerate(marks):
        n = int(m.group(1))
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        if n not in blocks:  # first occurrence wins
            blocks[n] = text[start:end]
    out: dict[int, dict] = {}
    for n, raw in blocks.items():
        mo = OPT_RE.search(raw)
        if not mo:
            out[n] = {"raw": _clean(raw), "ok": False}
            continue
        stem = _clean(mo.group("stem"))
        opts = {k: _clean(mo.group(k)) for k in "abcd"}
        ok = bool(stem) and all(opts[k] for k in "abcd")
        out[n] = {"stem": stem, "options": opts, "ok": ok}
    return out


def build(path: str):
    qtext, aktext, stext = load_sections(path)
    answers = parse_answer_key(aktext)
    solutions = parse_solutions(stext)
    questions = parse_questions(qtext)

    records = []
    seen: set[str] = set()
    for n in sorted(questions):
        q = questions[n]
        stem = q.get("stem") or ""
        opts = q.get("options") or {}
        ok = q.get("ok", False) and n in answers
        dup_key = re.sub(r"\W+", "", stem.lower())[:80]
        is_dup = ok and dup_key in seen
        if ok and not is_dup:
            seen.add(dup_key)
        rec = {
            "number": n,
            "stem": stem or None,
            "options": opts or None,
            "answer_letter": answers.get(n),
            "answer_text": opts.get(answers.get(n)) if ok else None,
            "explanation": solutions.get(n),
            "needs_figure": bool(FIGURE_RE.search(stem)),
            "duplicate": is_dup,
            "parse_ok": ok,
            # usable in the app = parsed, answer-keyed, no figure, not a duplicate
            "usable": ok and not FIGURE_RE.search(stem) and not is_dup,
        }
        records.append(rec)
    return records, answers, solutions, questions


def report(path: str):
    records, answers, solutions, questions = build(path)
    total = len(records)
    clean = [r for r in records if r["parse_ok"]]
    usable = [r for r in records if r["usable"]]
    with_expl = [r for r in usable if r["explanation"]]
    figs = [r for r in clean if r["needs_figure"]]
    dups = [r for r in records if r["duplicate"]]
    print(f"FILE: {path.split('/')[-1]}")
    print(f"  questions detected : {total}")
    print(f"  answer-key entries : {len(answers)}")
    print(f"  solution entries   : {len(solutions)}")
    print(f"  clean parsed (stem+4 opts+answer): {len(clean)}  ({round(100*len(clean)/max(1,total))}%)")
    print(f"  USABLE (clean, no figure, deduped): {len(usable)}")
    print(f"  ... of which have explanation     : {len(with_expl)}")
    print(f"  excluded - needs figure           : {len(figs)}")
    print(f"  excluded - duplicate              : {len(dups)}")
    return records


if __name__ == "__main__":
    path = sys.argv[1]
    recs = report(path)
    out = sys.argv[2] if len(sys.argv) > 2 else None
    if out:
        json.dump(recs, open(out, "w"), ensure_ascii=False, indent=2)
        print("  wrote:", out)
    print("\n--- 2 sample clean records ---")
    for r in [x for x in recs if x["parse_ok"]][:2]:
        print(json.dumps(r, ensure_ascii=False, indent=2)[:700])
