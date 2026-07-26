"""Versioned prompt registry (biology-beta 03.3).

Every student-facing LLM call references a versioned `Prompt` object rather than
an inline string, so we can later prove which prompt/model performed best
(pairs with the evaluation harness). Bump `version` on every change.
"""

from app.modules.ai.prompts.base import Prompt
from app.modules.ai.prompts.free_recall import FREE_RECALL_GRADER_PROMPT
from app.modules.ai.prompts.question_gen import QUESTION_GEN_PROMPT
from app.modules.ai.prompts.tutor import TUTOR_DIRECT_DIRECTIVE, TUTOR_PROMPT

__all__ = [
    "Prompt",
    "TUTOR_PROMPT",
    "TUTOR_DIRECT_DIRECTIVE",
    "QUESTION_GEN_PROMPT",
    "FREE_RECALL_GRADER_PROMPT",
]
