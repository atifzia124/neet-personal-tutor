"""LLM cost estimation (biology-beta 03.6 / 08).

A small, overridable price table (USD per 1M tokens) so every AI call can record
an estimated cost — the number that must trend *down* per active student. Prices
are approximate and easy to update as providers change.
"""

from __future__ import annotations

# (input_per_1m, output_per_1m) in USD.
_PRICES: dict[str, tuple[float, float]] = {
    "mock": (0.0, 0.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gemini-1.5-flash": (0.075, 0.30),
}

_DEFAULT = (0.50, 1.50)  # conservative fallback for unknown models


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    inp, out = _PRICES.get(model, _DEFAULT)
    cost = (prompt_tokens / 1_000_000) * inp + (completion_tokens / 1_000_000) * out
    return round(cost, 6)
