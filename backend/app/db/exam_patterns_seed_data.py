"""Seed definitions for exam blueprints.

These are *data*, deliberately. NEET-UG moves to CBT in 2027 but no official NTA
notification exists yet (as of July 2026) — the switch is confirmed by NTA's
submission to the Supreme Court and by the Union Education Minister, and the
pattern details below follow the widely-reported structure. When the notification
lands, correcting the product must be a config change, not a release.

`is_provisional` and `source_note` carry that uncertainty all the way into the
UI. Being the product that says "this isn't notified yet" is a trust asset.
"""

from __future__ import annotations

from typing import Any

# Standard NEET section split: 45 Physics, 45 Chemistry, 45 Botany, 45 Zoology.
# All 180 compulsory — the optional Section-B format was discontinued from
# 2025-26 and is expected to stay discontinued.
_NEET_SECTIONS: list[dict[str, Any]] = [
    {"key": "physics", "label": "Physics", "subject": "physics", "question_count": 45},
    {"key": "chemistry", "label": "Chemistry", "subject": "chemistry", "question_count": 45},
    {"key": "botany", "label": "Botany", "subject": "biology", "question_count": 45},
    {"key": "zoology", "label": "Zoology", "subject": "biology", "question_count": 45},
]

EXAM_PATTERNS: list[dict[str, Any]] = [
    {
        "code": "neet_cbt_2027",
        "version": 1,
        "label": "NEET-UG 2027 — Computer-Based Test (provisional)",
        "mode": "cbt",
        "duration_minutes": 180,
        "total_questions": 180,
        "total_marks": 720,
        "marks_correct": 4,
        "marks_incorrect": -1,
        "sections": _NEET_SECTIONS,
        "navigation": {
            "reading_period_minutes": 15,
            "section_locked": False,
            "allow_back": True,
            "allow_clear_response": True,
            "allow_mark_for_review": True,
            "allow_question_paper_view": True,
            "calculator": "none",
            "rough_sheet": "physical",
            "lock_viewport_width": 1366,
            "block_copy_paste": True,
            "block_context_menu": True,
            "autosave_seconds": 10,
            "warn_minutes_remaining": [30, 10, 5],
        },
        "is_provisional": True,
        "is_default": True,
        "source_note": (
            "CBT mode confirmed by NTA (Supreme Court submission, May 2026) and the "
            "Union Education Minister. Section counts, marking and duration follow the "
            "current NEET structure. No official NTA notification published yet — "
            "treat timing and navigation rules as provisional."
        ),
    },
    {
        "code": "neet_omr_2026",
        "version": 1,
        "label": "NEET-UG 2026 — Pen & paper (OMR)",
        "mode": "omr",
        "duration_minutes": 180,
        "total_questions": 180,
        "total_marks": 720,
        "marks_correct": 4,
        "marks_incorrect": -1,
        "sections": _NEET_SECTIONS,
        "navigation": {
            "reading_period_minutes": 0,
            "section_locked": False,
            "allow_back": True,
            "allow_clear_response": True,
            "allow_mark_for_review": True,
            "allow_question_paper_view": True,
            "calculator": "none",
            "rough_sheet": "booklet",
            "lock_viewport_width": 0,
            "block_copy_paste": False,
            "block_context_menu": False,
            "autosave_seconds": 15,
            "warn_minutes_remaining": [30, 10, 5],
        },
        "is_provisional": False,
        "is_default": False,
        # Inactive: NEET 2026 has been and gone, so everyone using this product
        # is training for the 2027 computer-based paper. Offering an OMR mode
        # alongside it only invites a student to practise the wrong interface.
        # The row stays so past attempts keep resolving their pattern.
        "is_active": False,
        "source_note": "The outgoing pen-and-paper pattern. Retired — NEET 2027 is computer-based.",
    },
    {
        "code": "neet_cbt_sectional",
        "version": 1,
        "label": "CBT sectional — 45 questions, 45 minutes",
        "mode": "cbt",
        "duration_minutes": 45,
        "total_questions": 45,
        "total_marks": 180,
        "marks_correct": 4,
        "marks_incorrect": -1,
        "sections": [
            {"key": "section", "label": "Sectional", "subject": None, "question_count": 45}
        ],
        "navigation": {
            "reading_period_minutes": 2,
            "section_locked": False,
            "allow_back": True,
            "allow_clear_response": True,
            "allow_mark_for_review": True,
            "allow_question_paper_view": True,
            "calculator": "none",
            "rough_sheet": "physical",
            "lock_viewport_width": 1366,
            "block_copy_paste": True,
            "block_context_menu": True,
            "autosave_seconds": 10,
            "warn_minutes_remaining": [10, 5],
        },
        "is_provisional": True,
        "is_default": False,
        "source_note": (
            "Not an NTA format. A short CBT session for weekday practice — full "
            "three-hour mocks are a weekend commitment and cannot carry the training load alone."
        ),
    },
]
