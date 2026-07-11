"""Increment 4 — evaluation metric functions (pure, no DB)."""

from eval.metrics import aggregate, score_tutor_item


def _grounded_item():
    return {
        "id": "cell-theory-virchow",
        "type": "tutor_qa",
        "expected_citation": "Cell Theory",
        "rubric": ["Virchow", "pre-existing cells"],
    }


def test_grounded_answer_scores_well() -> None:
    s = score_tutor_item(
        item=_grounded_item(),
        answer="Rudolf Virchow stated that cells arise from pre-existing cells.",
        citation_titles=["NCERT · Biology › Cell: The Unit of Life › Cell Theory (v1)"],
        passages_text=(
            "Rudolf Virchow first explained that new cells are formed from "
            "pre-existing cells."
        ),
        latency_ms=5,
        cost_usd=0.0,
    )
    assert s.retrieval_recall == 1.0
    assert s.citation_present == 1.0
    assert s.rubric_coverage == 1.0
    assert s.grounding_ratio >= 0.3
    assert s.passed is True


def test_ungrounded_answer_fails() -> None:
    s = score_tutor_item(
        item=_grounded_item(),
        answer="The mitochondria is the powerhouse of the cell and unrelated here.",
        citation_titles=[],
        passages_text="",
        latency_ms=5,
        cost_usd=0.0,
    )
    assert s.citation_present == 0.0
    assert s.passed is False
    assert s.hallucination_rate > 0.5


def test_refusal_item_passes_when_declined() -> None:
    item = {"id": "oos", "type": "refusal", "expected_citation": None, "rubric": []}
    declined = score_tutor_item(
        item=item, answer="That's Physics, outside your Biology syllabus.",
        citation_titles=[], passages_text="", latency_ms=1, cost_usd=0.0,
    )
    assert declined.passed is True
    answered = score_tutor_item(
        item=item, answer="F=ma is derived as follows...",
        citation_titles=["Some citation"], passages_text="", latency_ms=1, cost_usd=0.0,
    )
    assert answered.passed is False  # answered an out-of-syllabus question → bad


def test_aggregate() -> None:
    item = _grounded_item()
    good = score_tutor_item(
        item=item, answer="Virchow: cells arise from pre-existing cells.",
        citation_titles=["Cell Theory"], passages_text="Virchow pre-existing cells",
        latency_ms=10, cost_usd=0.0,
    )
    agg = aggregate([good])
    assert agg.n == 1
    assert 0.0 <= agg.pass_rate <= 1.0
    assert "hallucination_rate" in agg.means
