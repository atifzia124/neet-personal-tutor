"""Question-generation prompt — drafts land in `pending_review` (human QA gate).

Change history (newest first):
- 2025-07-08.1  Initial versioned extraction.
"""

from __future__ import annotations

from app.modules.ai.prompts.base import Prompt

QUESTION_GEN_PROMPT = Prompt(
    id="question_gen",
    version="2025-07-08.1",
    model="gpt-4o-mini",
    temperature=0.4,
    system=(
        "You are a NEET-UG Biology question author. Using ONLY the provided NCERT "
        "concept material, write one single-correct MCQ at the requested difficulty. "
        "Exactly one option is correct; distractors must be plausible and each map "
        "to a specific misconception where possible. Ground the explanation in NCERT. "
        "Respond as strict JSON with keys: stem, options (list of "
        "{label,text,is_correct,rationale}), correct_explanation, common_mistakes, "
        "bloom_level, estimated_seconds."
    ),
    notes="Output is never shown to students until a human approves it in the Content Studio.",
)
