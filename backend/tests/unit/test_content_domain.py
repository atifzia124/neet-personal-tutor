import uuid

import pytest

from app.core.errors import DomainRuleError
from app.modules.content.domain.entities import (
    BioBranch,
    Concept,
    NeetSubject,
    Subject,
)


def test_biology_may_have_branch() -> None:
    s = Subject(id=uuid.uuid4(), name=NeetSubject.biology, branch=BioBranch.zoology)
    assert s.is_biology is True


def test_non_biology_with_branch_rejected() -> None:
    with pytest.raises(DomainRuleError):
        Subject(id=uuid.uuid4(), name=NeetSubject.physics, branch=BioBranch.botany)


def test_concept_difficulty_bounds_enforced() -> None:
    with pytest.raises(DomainRuleError):
        Concept(
            id=uuid.uuid4(), chapter_id=uuid.uuid4(), title="x", slug="x", difficulty_baseline=9
        )
    # valid boundary
    ok = Concept(
        id=uuid.uuid4(), chapter_id=uuid.uuid4(), title="x", slug="x", difficulty_baseline=5
    )
    assert ok.difficulty_baseline == 5
