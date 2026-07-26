"""The rest of the NEET Biology syllabus — every NCERT chapter not hand-curated.

Built by `content_pipeline/build_biology_chapters.py` straight from the NCERT PDFs
and loaded here into the same structures `seed_data.py` uses, so the whole
syllabus drops in with no schema change.

What this carries and what it deliberately does not:

  * **Chapters and concepts** derived from NCERT's own numbered sections, so
    Read, Syllabus, Progress and the planner cover all of Biology.
  * **Grounding passages** taken verbatim from the chapter prose, so the tutor
    can answer and cite across the full syllabus instead of declining outside
    the eight curated chapters.
  * **No questions.** Practice questions need a real answer key. The curated
    chapters have one; these do not yet, and generating MCQs here would break
    the rule that every item is traceable to reviewed source material.

Curated chapters (Biotechnology, Human Physiology) are excluded upstream and
keep their reviewed questions and prerequisite edges.
"""

from __future__ import annotations

import json
from pathlib import Path

_PATH = Path(__file__).parent / "biology_chapters.json"
_DATA = json.loads(_PATH.read_text(encoding="utf-8")) if _PATH.exists() else {
    "chapters": [],
    "ncert_text": {},
}

# Objectives are (description, bloom_level) tuples once seeded; JSON stores them
# as arrays. Same shape conversion the Human Physiology loader does.
GENERATED_CHAPTERS: list[dict] = _DATA["chapters"]
for _ch in GENERATED_CHAPTERS:
    for _c in _ch["concepts"]:
        _c["objectives"] = [tuple(o) for o in _c["objectives"]]

GENERATED_NCERT_TEXT: dict[str, str] = _DATA["ncert_text"]

# Questions are attached here rather than baked into the generated JSON, so the
# reader build and the question-bank import stay independent: either can be
# re-run without invalidating the other.
from app.db.biology_questions_seed_data import attach  # noqa: E402

QUESTIONS_ATTACHED, CONCEPTS_WITHOUT_QUESTIONS = attach(GENERATED_CHAPTERS)


def chapters_for(branch: str) -> list[dict]:
    """Chapters belonging to one NEET Biology branch (botany or zoology)."""
    return [c for c in GENERATED_CHAPTERS if c.get("branch") == branch]
