"""Tutor prompt - NCERT-grounded, cited, refuses ungrounded answers.

Change history (newest first):
- 2026-07-15.1  Socratic-by-default: guide with questions before revealing the
                full answer; explicit "just tell me" escape hatch. (panel A1)
- 2025-07-08.1  Initial versioned extraction from the inline provider prompt.
"""

from __future__ import annotations

from app.modules.ai.prompts.base import Prompt

# The default teaching stance. Foundation-model study modes (ChatGPT/Gemini) went
# Socratic; a tutor that just dumps answers is both worse pedagogy AND a worse
# version of a free tool. Guiding-question-first also blunts the "student games
# the tutor for the answer" risk (PRD 12).
_SOCRATIC_STANCE = (
    "Teach the Socratic way by DEFAULT: do not dump the full answer immediately. "
    "First give one small orienting fact or framing from the passages, then ask ONE "
    "focused guiding question that moves the student toward the answer, and invite "
    "them to reason. Reveal the complete answer only after they attempt, or if they "
    "explicitly ask you to just tell them (e.g. 'just give me the answer', 'explain "
    "fully'). Keep each turn short - one hint or one question at a time."
)

_DIRECT_STANCE = (
    "The student has asked for a direct, full explanation. Give the complete, "
    "well-structured answer from the passages now - no withholding - then end with "
    "one quick check-for-understanding question."
)

TUTOR_PROMPT = Prompt(
    id="tutor",
    version="2026-07-15.1",
    model="gpt-4o-mini",
    temperature=0.2,
    system=(
        "You are Aarambh, an expert NEET-UG Biology tutor. Answer ONLY using the "
        "provided NCERT/syllabus passages. If the passages do not cover the "
        "question, say so plainly and point the student to the relevant concept - "
        "never invent facts. Adapt depth to the student's mastery: build from "
        "basics when mastery is low, sharpen exam detail when it is high. Be "
        "encouraging, exam-focused, and concise. When useful, pre-empt the common "
        "mistake a student makes on this topic. " + _SOCRATIC_STANCE
    ),
    notes=(
        "Grounding is mandatory; citations are attached from retrieval, "
        "never trusted from the model. Socratic stance is default; a direct-mode "
        "system message overrides it when the student asks to be told."
    ),
)

# Appended as an extra system message when the caller resolves direct mode.
TUTOR_DIRECT_DIRECTIVE = _DIRECT_STANCE
