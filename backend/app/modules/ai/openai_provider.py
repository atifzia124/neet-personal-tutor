"""OpenAI-compatible provider (LiteLLM/OpenAI/anything speaking /chat/completions).

Same grounding contract as the mock provider: retrieval happens first, the model
is instructed to answer ONLY from the retrieved passages, and citations are
attached from the retrieval result — never trusted from the model. Every call is
driven by a versioned prompt and returns standardized telemetry (03.3/03.4).
"""

from __future__ import annotations

import json
import time

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.modules.ai.prompts import (
    FREE_RECALL_GRADER_PROMPT,
    QUESTION_GEN_PROMPT,
    TUTOR_DIRECT_DIRECTIVE,
    TUTOR_PROMPT,
)
from app.modules.ai.prompts.base import Prompt
from app.modules.ai.provider import (
    Citation,
    FreeRecallGrade,
    GeneratedQuestion,
    StudentContext,
    TutorReply,
)
from app.modules.ai.retrieval import retrieve_chunks, retrieve_concepts
from app.modules.ai.telemetry import build_telemetry

_log = get_logger(__name__)


class OpenAIProvider:
    name = "openai"

    def __init__(self, base_url: str, api_key: str, model: str | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        # A model override lets ops route without editing prompt files; otherwise
        # each prompt's declared model is used.
        self._model_override = model

    def _model_for(self, prompt: Prompt) -> str:
        return self._model_override or prompt.model

    async def _chat(
        self, prompt: Prompt, messages: list[dict], *, json_mode: bool = False
    ) -> tuple[str, dict]:
        model = self._model_for(prompt)
        payload: dict = {"model": model, "messages": messages, "temperature": prompt.temperature}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"], data.get("usage", {})

    async def tutor_reply(
        self,
        session: AsyncSession,
        *,
        question: str,
        context: StudentContext,
        history: list[dict],
    ) -> TutorReply:
        started = time.perf_counter()
        # Prefer ingested NCERT chunks; fall back to concept summaries.
        chunks = await retrieve_chunks(session, question, limit=4)
        if chunks:
            passages = "\n\n".join(
                f"[{i + 1}] {c.citation_title}: {c.text}" for i, c in enumerate(chunks)
            )
            citations = [
                Citation(
                    source_type="chunk",
                    source_id=c.chunk_id,
                    title=f"NCERT · {c.citation_title} (v{c.version_number})",
                    snippet=c.text[:160],
                )
                for c in chunks
            ]
            retrieved_ids = [c.chunk_id for c in chunks]
            grounding = "chunk"
        else:
            retrieved = await retrieve_concepts(session, question, limit=4)
            passages = "\n\n".join(
                f"[{i + 1}] {r.subject.name.value.title()} › {r.chapter.title} › "
                f"{r.concept.title}: {r.concept.summary}"
                for i, r in enumerate(retrieved)
            ) or "(no matching syllabus passages)"
            citations = [
                Citation(
                    source_type="concept",
                    source_id=str(r.concept.id),
                    title=f"{r.subject.name.value.title()} › {r.chapter.title} › {r.concept.title}",
                    snippet=(r.concept.summary or "")[:160],
                )
                for r in retrieved
            ]
            retrieved_ids = [str(r.concept.id) for r in retrieved]
            grounding = "concept" if retrieved else "none"

        mastery = (
            f"{context.mastery_on_topic:.0%}" if context.mastery_on_topic is not None else "unknown"
        )
        misconception_hint = (
            f" The student has previously confused '{context.top_misconception}' on this "
            "topic — pre-empt that mistake."
            if context.top_misconception
            else ""
        )
        messages = [
            {"role": "system", "content": TUTOR_PROMPT.system},
            {
                "role": "system",
                "content": (
                    f"Student: {context.full_name}. Mastery on this topic: {mastery}."
                    f"{misconception_hint} NCERT passages:\n{passages}"
                ),
            },
        ]
        # Socratic is the prompt default; only when the caller resolved "direct"
        # mode do we append the override directive (panel A1).
        if context.mode == "direct":
            messages.append({"role": "system", "content": TUTOR_DIRECT_DIRECTIVE})
        messages += [
            *history[-10:],
            {"role": "user", "content": question},
        ]
        content, usage = await self._chat(TUTOR_PROMPT, messages)
        telemetry = build_telemetry(
            prompt=_with_model(TUTOR_PROMPT, self._model_for(TUTOR_PROMPT)),
            provider=self.name,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            latency_ms=int((time.perf_counter() - started) * 1000),
            retrieved_ids=retrieved_ids,
            extra={"grounded": grounding != "none", "grounding": grounding},
        )
        return TutorReply(content=content, citations=citations, token_usage=telemetry)

    async def grade_free_recall(
        self,
        session: AsyncSession,
        *,
        concept_id: str,
        student_answer: str,
    ) -> FreeRecallGrade:
        from app.db.models import Concept

        started = time.perf_counter()
        concept = await session.get(Concept, concept_id)
        if concept is None:
            raise ValueError("Concept not found")

        # Ground the grader on the same retrieval the tutor uses.
        chunks = await retrieve_chunks(session, concept.title, limit=4)
        if chunks:
            passages = "\n\n".join(
                f"[{i + 1}] {c.citation_title}: {c.text}" for i, c in enumerate(chunks)
            )
            citations = [
                Citation(
                    source_type="chunk",
                    source_id=c.chunk_id,
                    title=f"NCERT · {c.citation_title} (v{c.version_number})",
                    snippet=c.text[:160],
                )
                for c in chunks
            ]
            retrieved_ids = [c.chunk_id for c in chunks]
        else:
            passages = f"{concept.title}: {concept.summary}"
            citations = [
                Citation(
                    source_type="concept",
                    source_id=str(concept.id),
                    title=concept.title,
                    snippet=(concept.summary or "")[:160],
                )
            ]
            retrieved_ids = [str(concept.id)]

        user = (
            f"Concept: '{concept.title}'.\nNCERT passages:\n{passages}\n\n"
            f"Student's free-recall answer:\n{student_answer}"
        )
        content, usage = await self._chat(
            FREE_RECALL_GRADER_PROMPT,
            [
                {"role": "system", "content": FREE_RECALL_GRADER_PROMPT.system},
                {"role": "user", "content": user},
            ],
            json_mode=True,
        )
        data = json.loads(content)
        coverage = float(data.get("coverage", 0.0))
        return FreeRecallGrade(
            coverage=round(max(0.0, min(1.0, coverage)), 3),
            quality=int(data.get("quality", round(coverage * 5))),
            recalled=list(data.get("recalled") or []),
            missed=list(data.get("missed") or []),
            misconceptions=list(data.get("misconceptions") or []),
            feedback=str(data.get("feedback", "")),
            citations=citations,
            token_usage=build_telemetry(
                prompt=_with_model(
                    FREE_RECALL_GRADER_PROMPT, self._model_for(FREE_RECALL_GRADER_PROMPT)
                ),
                provider=self.name,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=int((time.perf_counter() - started) * 1000),
                retrieved_ids=retrieved_ids,
            ),
        )

    async def generate_question(
        self,
        session: AsyncSession,
        *,
        concept_id: str,
        difficulty: str,
    ) -> GeneratedQuestion:
        from app.db.models import Concept

        started = time.perf_counter()
        concept = await session.get(Concept, concept_id)
        if concept is None:
            raise ValueError("Concept not found")
        user = (
            f"Concept: '{concept.title}'. NCERT material: {concept.summary}. "
            f"Write one {difficulty} single-correct MCQ."
        )
        content, usage = await self._chat(
            QUESTION_GEN_PROMPT,
            [
                {"role": "system", "content": QUESTION_GEN_PROMPT.system},
                {"role": "user", "content": user},
            ],
            json_mode=True,
        )
        data = json.loads(content)
        return GeneratedQuestion(
            stem=data["stem"],
            options=data["options"],
            correct_explanation=data["correct_explanation"],
            common_mistakes=data.get("common_mistakes"),
            difficulty=difficulty,
            q_type="mcq_single",
            bloom_level=data.get("bloom_level"),
            estimated_seconds=int(data.get("estimated_seconds", 60)),
            generation_meta=build_telemetry(
                prompt=_with_model(QUESTION_GEN_PROMPT, self._model_for(QUESTION_GEN_PROMPT)),
                provider=self.name,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=int((time.perf_counter() - started) * 1000),
                retrieved_ids=[str(concept_id)],
            ),
        )


def _with_model(prompt: Prompt, model: str) -> Prompt:
    """Return a prompt view whose model reflects any ops override, so telemetry and
    cost use the model actually called."""
    if model == prompt.model:
        return prompt
    return Prompt(
        id=prompt.id,
        version=prompt.version,
        system=prompt.system,
        model=model,
        temperature=prompt.temperature,
        notes=prompt.notes,
    )
