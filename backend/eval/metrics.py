"""Pure evaluation metrics (biology-beta 05.2).

No I/O — takes an already-produced answer + the passages it was grounded on, and
returns per-item scores. Deterministic so the harness runs offline against the
mock provider today; an LLM-judge for nuanced correctness can be layered in later
behind the same interface.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "of", "in", "on", "to", "and",
    "or", "for", "with", "as", "by", "that", "this", "it", "its", "from", "at",
    "be", "which", "into", "also", "these", "there", "their", "they", "you",
    "your", "let", "us", "we", "i", "me", "my", "so", "if", "can", "will", "here",
}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2}


@dataclass(slots=True)
class ItemScore:
    item_id: str
    kind: str
    retrieval_recall: float          # 1.0 if expected source was retrieved
    citation_present: float          # 1.0 if the answer carried ≥1 citation
    citation_relevant: float         # 1.0 if a citation matched the expected source
    grounding_ratio: float           # fraction of answer content supported by passages
    hallucination_rate: float        # 1 - grounding_ratio (for grounded answers)
    rubric_coverage: float           # fraction of rubric keywords present in the answer
    latency_ms: int
    cost_usd: float
    passed: bool
    notes: str = ""


@dataclass(slots=True)
class Aggregate:
    n: int
    means: dict[str, float] = field(default_factory=dict)
    pass_rate: float = 0.0


def score_tutor_item(
    *,
    item: dict,
    answer: str,
    citation_titles: list[str],
    passages_text: str,
    latency_ms: int,
    cost_usd: float,
) -> ItemScore:
    kind = item.get("type", "tutor_qa")

    # ---- refusal items: success = correctly declined (no grounding/citations) ----
    if kind == "refusal":
        declined = len(citation_titles) == 0
        return ItemScore(
            item_id=item["id"],
            kind=kind,
            retrieval_recall=1.0 if declined else 0.0,
            citation_present=0.0,
            citation_relevant=1.0 if declined else 0.0,
            grounding_ratio=1.0 if declined else 0.0,
            hallucination_rate=0.0 if declined else 1.0,
            rubric_coverage=1.0,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            passed=declined,
            notes="declined out-of-syllabus" if declined else "answered out-of-syllabus (BAD)",
        )

    # ---- grounded QA items ----
    expected = (item.get("expected_citation") or "").lower()
    recall = 1.0 if expected and any(expected in t.lower() for t in citation_titles) else 0.0
    citation_present = 1.0 if citation_titles else 0.0
    citation_relevant = recall

    passage_tokens = _tokens(passages_text)
    answer_tokens = _tokens(answer)
    grounding_ratio = (
        len(answer_tokens & passage_tokens) / len(answer_tokens) if answer_tokens else 0.0
    )

    rubric = [k.lower() for k in item.get("rubric", [])]
    rubric_hits = sum(1 for k in rubric if k in answer.lower())
    rubric_coverage = rubric_hits / len(rubric) if rubric else 1.0

    # Hard gate on the signals that actually indicate a good grounded answer:
    # right source retrieved, a citation present, and the key facts covered.
    # `grounding_ratio` (token overlap with the passage) is kept as a *monitored*
    # metric, not a gate — a real LLM rephrases in its own words, so low overlap
    # does not mean the answer is wrong. Watch its trend across runs instead.
    passed = bool(recall and citation_present and rubric_coverage >= 0.5)

    return ItemScore(
        item_id=item["id"],
        kind=kind,
        retrieval_recall=recall,
        citation_present=citation_present,
        citation_relevant=citation_relevant,
        grounding_ratio=round(grounding_ratio, 3),
        hallucination_rate=round(1 - grounding_ratio, 3),
        rubric_coverage=round(rubric_coverage, 3),
        latency_ms=latency_ms,
        cost_usd=cost_usd,
        passed=passed,
    )


def aggregate(scores: list[ItemScore]) -> Aggregate:
    if not scores:
        return Aggregate(n=0)
    keys = [
        "retrieval_recall", "citation_present", "citation_relevant",
        "grounding_ratio", "hallucination_rate", "rubric_coverage",
        "latency_ms", "cost_usd",
    ]
    means = {k: round(sum(getattr(s, k) for s in scores) / len(scores), 3) for k in keys}
    pass_rate = round(sum(1 for s in scores if s.passed) / len(scores), 3)
    return Aggregate(n=len(scores), means=means, pass_rate=pass_rate)
