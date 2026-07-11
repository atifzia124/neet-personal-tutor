"""Typed contracts for the AI agents (Phase 2 §5.2) and the provider port.

Providers are stateless: all student/context state is passed in, all persistence
happens in the calling module. That is what keeps the AI layer extractable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(slots=True)
class Citation:
    source_type: str          # "concept" | "question"
    source_id: str
    title: str
    snippet: str | None = None


@dataclass(slots=True)
class StudentContext:
    """What the tutor knows about the student when answering."""

    student_id: str
    full_name: str
    mastery_on_topic: float | None = None    # 0..1 on the best-matching concept
    overall_accuracy: float | None = None
    conversation_summary: str | None = None
    # The student's most frequent misconception on this concept, so the tutor can
    # pre-empt it ("you've mixed this up before — here's the distinction").
    top_misconception: str | None = None


@dataclass(slots=True)
class TutorReply:
    content: str
    citations: list[Citation] = field(default_factory=list)
    token_usage: dict | None = None


@dataclass(slots=True)
class GeneratedQuestion:
    stem: str
    options: list[dict]        # {label, text, is_correct, rationale}
    correct_explanation: str
    common_mistakes: str | None
    difficulty: str
    q_type: str
    bloom_level: str | None
    estimated_seconds: int
    generation_meta: dict


class AIProvider(Protocol):
    """Port implemented by mock_provider and openai_provider."""

    name: str

    async def tutor_reply(
        self,
        session: AsyncSession,
        *,
        question: str,
        context: StudentContext,
        history: list[dict],
    ) -> TutorReply: ...

    async def generate_question(
        self,
        session: AsyncSession,
        *,
        concept_id: str,
        difficulty: str,
    ) -> GeneratedQuestion: ...
