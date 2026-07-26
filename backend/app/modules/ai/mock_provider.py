"""Deterministic, grounded AI provider — no API key, works offline.

Composes tutor answers strictly from retrieved syllabus content (never invents
facts, per PRD principle 1) and generates practice questions from existing
approved questions on the concept (template variation), flagged for admin
review before students see them.
"""

from __future__ import annotations

import random
import re
import time

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Concept, LearningObjective, Question, QuestionStatus
from app.modules.ai.prompts import (
    FREE_RECALL_GRADER_PROMPT,
    QUESTION_GEN_PROMPT,
    TUTOR_PROMPT,
)
from app.modules.ai.provider import (
    Citation,
    FreeRecallGrade,
    GeneratedQuestion,
    StudentContext,
    TutorReply,
)
from app.modules.ai.retrieval import retrieve_chunks, retrieve_concepts
from app.modules.ai.telemetry import build_telemetry

# Lightweight stop-word set for the deterministic free-recall grader (no LLM).
_RECALL_STOP = {
    "the", "a", "an", "is", "are", "of", "in", "on", "to", "and", "or", "for",
    "with", "as", "by", "that", "this", "it", "its", "from", "at", "be", "which",
    "into", "also", "these", "there", "their", "they", "you", "your", "we", "i",
}


def _recall_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]+", text.lower())
        if t not in _RECALL_STOP and len(t) > 2
    }


class MockAIProvider:
    name = "mock"

    # The mock reuses the same versioned prompts as the real provider so telemetry
    # and eval reports are directly comparable across providers.
    tutor_prompt = TUTOR_PROMPT
    question_prompt = QUESTION_GEN_PROMPT
    free_recall_prompt = FREE_RECALL_GRADER_PROMPT

    async def tutor_reply(
        self,
        session: AsyncSession,
        *,
        question: str,
        context: StudentContext,
        history: list[dict],
    ) -> TutorReply:
        started = time.perf_counter()
        # Retrieve BOTH grounding sources up front. Chunks (actual NCERT text) are
        # the authoritative source; concepts add adaptive framing. We only refuse
        # when neither surfaces anything — never gate chunk grounding behind a
        # concept-title match (a bug the eval harness caught: "trypsinogen
        # activated" matches a chunk but no concept title).
        chunks = await retrieve_chunks(session, question, limit=2)
        retrieved = await retrieve_concepts(session, question, limit=3)

        if not chunks and not retrieved:
            return TutorReply(
                content=(
                    f"I couldn't find this topic in your NEET Biology syllabus, "
                    f"{context.full_name.split(' ')[0]}. I only teach from verified, "
                    "cited NCERT material — could you rephrase, or mention the chapter "
                    "or concept name? You can also browse the syllabus and start from a "
                    "concept page."
                ),
                token_usage=build_telemetry(
                    prompt=self.tutor_prompt,
                    provider=self.name,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    retrieved_ids=[],
                    extra={"grounded": False, "grounding": "none"},
                ),
            )

        citations: list[Citation] = []
        parts: list[str] = []
        mastery = context.mastery_on_topic
        first_name = context.full_name.split(" ")[0]

        # Adaptive framing (only when a concept matched).
        top = retrieved[0] if retrieved else None
        if top is not None:
            if mastery is None or mastery < 0.4:
                parts.append(
                    f"Let's build **{top.concept.title}** from the ground up, {first_name}."
                )
            elif mastery < 0.75:
                parts.append(
                    f"You already have a working grasp of **{top.concept.title}** "
                    f"(mastery {mastery:.0%}), so let's sharpen the details."
                )
            else:
                parts.append(
                    f"You're strong on **{top.concept.title}** ({mastery:.0%}) — "
                    "here's the exam-level view."
                )

        # Pre-empt the student's recurring mistake on this concept (07.1).
        if context.top_misconception:
            parts.append(
                f"Heads-up: you've previously slipped on **{context.top_misconception}** "
                "here — watch for it as you read on."
            )

        # Grounding: prefer NCERT chunks; fall back to concept summaries.
        chunk_ids: list[str] = []
        if chunks:
            for ch in chunks:
                parts.append(f"From NCERT ({ch.citation_title}):\n{ch.text}")
                citations.append(
                    Citation(
                        source_type="chunk",
                        source_id=ch.chunk_id,
                        title=f"NCERT · {ch.citation_title} (v{ch.version_number})",
                        snippet=ch.text[:160],
                    )
                )
                chunk_ids.append(ch.chunk_id)
        else:
            for r in retrieved:
                if r.concept.summary:
                    parts.append(
                        f"**{r.concept.title}** ({r.chapter.title}): {r.concept.summary}"
                    )
                    citations.append(
                        Citation(
                            source_type="concept",
                            source_id=str(r.concept.id),
                            title=(
                                f"{r.subject.name.value.title()} › "
                                f"{r.chapter.title} › {r.concept.title}"
                            ),
                            snippet=(r.concept.summary or "")[:160],
                        )
                    )

        if top is not None:
            objectives = (
                await session.execute(
                    select(LearningObjective)
                    .where(LearningObjective.concept_id == top.concept.id)
                    .order_by(LearningObjective.display_order)
                )
            ).scalars().all()
            if objectives:
                goals = "; ".join(o.description for o in objectives[:3])
                parts.append(f"For NEET, you should be able to: {goals}.")

            if top.prerequisites and (mastery is None or mastery < 0.5):
                names = ", ".join(p.title for p in top.prerequisites)
                parts.append(
                    f"If any step felt shaky, revisit the prerequisite concept(s) first: {names}."
                )

        # Socratic-by-default (panel A1): unless the student explicitly asked to be
        # told, end on a guiding question rather than a closing summary, so they
        # retrieve the answer themselves (stronger than being handed it).
        if context.mode == "direct":
            parts.append(
                "Want to test yourself? Start a practice session on this topic and "
                "I'll adapt the difficulty as you go."
            )
        elif top is not None:
            parts.append(
                f"Before I say more - in your own words, why does **{top.concept.title}** "
                "work the way it does? Take a shot and I'll build on your answer. "
                "(Say 'just tell me' if you'd rather I explain it fully.)"
            )
        else:
            parts.append(
                "Have a go at answering in your own words first, and I'll build on it. "
                "(Say 'just tell me' if you'd rather I explain it fully.)"
            )

        fallback_ids = [str(r.concept.id) for r in retrieved]
        return TutorReply(
            content="\n\n".join(parts),
            citations=citations,
            token_usage=build_telemetry(
                prompt=self.tutor_prompt,
                provider=self.name,
                latency_ms=int((time.perf_counter() - started) * 1000),
                retrieved_ids=chunk_ids or fallback_ids,
                extra={"grounded": True, "grounding": "chunk" if chunks else "concept"},
            ),
        )

    async def generate_question(
        self,
        session: AsyncSession,
        *,
        concept_id: str,
        difficulty: str,
    ) -> GeneratedQuestion:
        """Generate a review-gated variant from approved questions on the concept.

        Grounded-by-construction: stems/options come from the curated bank; the
        variant shuffles option order and rephrases the stem frame. Output lands
        in `pending_review`, satisfying the human-QA gate (PRD §12 risk 1).
        """
        base = (
            await session.execute(
                select(Question)
                .where(
                    Question.concept_id == concept_id,
                    Question.status == QuestionStatus.approved,
                )
                .options(selectinload(Question.options))
                .order_by(func.random())
                .limit(1)
            )
        ).scalar_one_or_none()
        if base is None:
            raise ValueError("No approved source questions exist for this concept yet")

        rng = random.Random()
        frames = [
            "Consider the following and choose the correct option: {stem}",
            "{stem}",
            "For NEET practice — {stem}",
        ]
        stem = frames[rng.randrange(len(frames))].format(stem=base.stem)

        labels = ["A", "B", "C", "D"]
        shuffled = list(base.options)
        rng.shuffle(shuffled)
        options = [
            {
                "label": labels[i],
                "text": o.text,
                "is_correct": o.is_correct,
                "rationale": o.rationale,
            }
            for i, o in enumerate(shuffled)
        ]

        return GeneratedQuestion(
            stem=stem,
            options=options,
            correct_explanation=base.correct_explanation,
            common_mistakes=base.common_mistakes,
            difficulty=difficulty,
            q_type=base.q_type.value,
            bloom_level=base.bloom_level,
            estimated_seconds=base.estimated_seconds or 60,
            generation_meta=build_telemetry(
                prompt=self.question_prompt,
                provider=self.name,
                retrieved_ids=[str(base.concept_id)],
                extra={"strategy": "curated_variant", "base_question_id": str(base.id)},
            ),
        )

    async def grade_free_recall(
        self,
        session: AsyncSession,
        *,
        concept_id: str,
        student_answer: str,
    ) -> FreeRecallGrade:
        """Deterministic, grounded free-recall grader (panel A2).

        Coverage = fraction of the concept's key terms (from its NCERT summary and
        learning objectives) that appear in the student's written recall. No LLM,
        works offline, and never introduces facts beyond the grounded material.
        """
        started = time.perf_counter()
        concept = await session.get(Concept, concept_id)
        if concept is None:
            raise ValueError("Concept not found")

        objectives = (
            await session.execute(
                select(LearningObjective)
                .where(LearningObjective.concept_id == concept.id)
                .order_by(LearningObjective.display_order)
            )
        ).scalars().all()

        reference = " ".join(
            [concept.summary or ""] + [o.description for o in objectives]
        )
        key_terms = _recall_tokens(reference)
        answer_terms = _recall_tokens(student_answer)
        hit_terms = key_terms & answer_terms
        coverage = round(len(hit_terms) / len(key_terms), 3) if key_terms else 0.0
        quality = int(round(coverage * 5))

        # Surface up to a handful of missed key points (objectives not touched).
        missed = [
            o.description
            for o in objectives
            if not (_recall_tokens(o.description) & answer_terms)
        ][:3]
        recalled = [
            o.description
            for o in objectives
            if _recall_tokens(o.description) & answer_terms
        ][:3]

        if coverage >= 0.75:
            feedback = (
                f"Strong recall on {concept.title} - you reconstructed most of the key "
                "points from memory, which is exactly the retrieval practice that sticks."
            )
        elif coverage >= 0.4:
            feedback = (
                f"A solid start on {concept.title}. You've got the core, but a few key "
                "points slipped - review them and try recalling again tomorrow."
            )
        else:
            feedback = (
                f"This one needs another pass. Re-read {concept.title}, then write it "
                "from memory again - free recall is hard on purpose, and that's why it works."
            )

        citations = [
            Citation(
                source_type="concept",
                source_id=str(concept.id),
                title=concept.title,
                snippet=(concept.summary or "")[:160],
            )
        ]
        return FreeRecallGrade(
            coverage=coverage,
            quality=quality,
            recalled=recalled,
            missed=missed,
            misconceptions=[],
            feedback=feedback,
            citations=citations,
            token_usage=build_telemetry(
                prompt=self.free_recall_prompt,
                provider=self.name,
                latency_ms=int((time.perf_counter() - started) * 1000),
                retrieved_ids=[str(concept.id)],
                extra={"strategy": "term_overlap", "coverage": coverage},
            ),
        )
