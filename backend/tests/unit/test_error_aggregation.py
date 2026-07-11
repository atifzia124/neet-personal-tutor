"""Increment 5 — per-concept error aggregation (pure logic)."""

from types import SimpleNamespace

from app.shared.learning_model import LearningModelService


def _mastery():
    return SimpleNamespace(error_profile=None)


def test_records_misconception_and_category() -> None:
    m = _mastery()
    LearningModelService._record_error(
        m, error_category="misconception", misconception_name="Pepsin Alkaline",
        self_confidence=5,
    )
    assert m.error_profile["by_category"]["misconception"] == 1
    assert m.error_profile["by_misconception"]["Pepsin Alkaline"] == 1
    assert m.error_profile["confident_wrong"] == 1


def test_aggregates_repeated_errors_and_top_misconception() -> None:
    m = _mastery()
    for _ in range(3):
        LearningModelService._record_error(
            m, error_category="misconception", misconception_name="Meiosis vs Mitosis",
            self_confidence=2,
        )
    LearningModelService._record_error(
        m, error_category="guess", misconception_name=None, self_confidence=None
    )
    assert m.error_profile["by_misconception"]["Meiosis vs Mitosis"] == 3
    assert m.error_profile["by_category"]["guess"] == 1
    # confident_wrong only increments for confidence >= 4
    assert m.error_profile["confident_wrong"] == 0
    # top misconception is the most frequent
    by_mis = m.error_profile["by_misconception"]
    assert max(by_mis, key=by_mis.get) == "Meiosis vs Mitosis"
