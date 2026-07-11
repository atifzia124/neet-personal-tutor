"""Increment 1 — prompt versioning + telemetry."""

from app.modules.ai.cost import estimate_cost_usd
from app.modules.ai.prompts import QUESTION_GEN_PROMPT, TUTOR_PROMPT
from app.modules.ai.telemetry import build_telemetry


def test_prompts_are_versioned() -> None:
    assert TUTOR_PROMPT.id == "tutor"
    assert TUTOR_PROMPT.ref == f"tutor@{TUTOR_PROMPT.version}"
    assert QUESTION_GEN_PROMPT.id == "question_gen"
    # Grounding discipline must be present in the tutor system prompt.
    assert "ONLY" in TUTOR_PROMPT.system


def test_cost_estimation() -> None:
    assert estimate_cost_usd("mock", 1000, 1000) == 0.0
    # gpt-4o-mini: 1M in = $0.15, 1M out = $0.60
    assert estimate_cost_usd("gpt-4o-mini", 1_000_000, 1_000_000) == 0.75
    # unknown model falls back, still non-negative
    assert estimate_cost_usd("some-new-model", 1000, 0) > 0


def test_telemetry_shape() -> None:
    t = build_telemetry(
        prompt=TUTOR_PROMPT,
        provider="mock",
        prompt_tokens=10,
        completion_tokens=20,
        latency_ms=42,
        retrieved_ids=["a", "b"],
        extra={"grounded": True},
    )
    expected_keys = (
        "provider", "prompt_id", "prompt_version", "prompt_ref", "model",
        "temperature", "prompt_tokens", "completion_tokens", "total_tokens",
        "latency_ms", "estimated_cost_usd", "retrieved_ids",
    )
    for key in expected_keys:
        assert key in t
    assert t["total_tokens"] == 30
    assert t["grounded"] is True
    assert t["retrieved_ids"] == ["a", "b"]
