"""Standardized AI-call telemetry (biology-beta 03.4 / 08).

Every provider returns one uniform metadata dict so the calling module can persist
it (on `tutor_message.token_usage` / `question.generation_meta`) and observability
can aggregate cost, latency, and prompt-version performance consistently.
"""

from __future__ import annotations

from app.modules.ai.cost import estimate_cost_usd
from app.modules.ai.prompts.base import Prompt


def build_telemetry(
    *,
    prompt: Prompt,
    provider: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: int = 0,
    retrieved_ids: list[str] | None = None,
    extra: dict | None = None,
) -> dict:
    total = prompt_tokens + completion_tokens
    telemetry = {
        "provider": provider,
        "prompt_id": prompt.id,
        "prompt_version": prompt.version,
        "prompt_ref": prompt.ref,
        "model": prompt.model,
        "temperature": prompt.temperature,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total,
        "latency_ms": latency_ms,
        "estimated_cost_usd": estimate_cost_usd(prompt.model, prompt_tokens, completion_tokens),
        "retrieved_ids": retrieved_ids or [],
    }
    if extra:
        telemetry.update(extra)
    return telemetry
