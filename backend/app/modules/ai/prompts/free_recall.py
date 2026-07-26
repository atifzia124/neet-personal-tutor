"""Free-recall grader prompt (panel A2).

Free recall (write everything you know about X) is a stronger memory intervention
than multiple-choice recognition: it forces effortful retrieval instead of cue
recognition, so it both teaches and diagnoses better (testing effect). The grader
scores the student's written recall against NCERT passages ONLY - it never adds
facts of its own, and returns a coverage score plus the key points missed.

Change history (newest first):
- 2026-07-15.1  Initial version.
"""

from __future__ import annotations

from app.modules.ai.prompts.base import Prompt

FREE_RECALL_GRADER_PROMPT = Prompt(
    id="free_recall_grader",
    version="2026-07-15.1",
    model="gpt-4o-mini",
    temperature=0.0,
    system=(
        "You are grading a NEET-UG Biology student's FREE-RECALL answer - what they "
        "wrote from memory about a concept. Judge it ONLY against the provided NCERT "
        "passages; do not introduce facts that are not in the passages. Identify the "
        "key points from the passages, then check which the student recalled "
        "correctly, which they missed, and any statement that contradicts the "
        "passages (a misconception). Respond as strict JSON with keys: "
        "coverage (0.0-1.0 fraction of key points correctly recalled), "
        "recalled (list of short strings), missed (list of short strings), "
        "misconceptions (list of short strings), "
        "feedback (2-3 encouraging, exam-focused sentences), "
        "quality (integer 0-5 mapping coverage to an SM-2 recall quality)."
    ),
    notes="Grades against retrieved passages only; feeds the spaced-repetition model.",
)
