import uuid

import pytest

from app.core.errors import NotFoundError
from app.modules.content.application.services import ContentService


async def test_get_subject_found(content_service: ContentService, seed_data: dict) -> None:
    subject = await content_service.get_subject(seed_data["subject"].id)
    assert subject.name.value == "biology"


async def test_get_subject_missing_raises(content_service: ContentService) -> None:
    with pytest.raises(NotFoundError):
        await content_service.get_subject(uuid.uuid4())


async def test_list_chapters_validates_subject(content_service: ContentService) -> None:
    with pytest.raises(NotFoundError):
        await content_service.list_chapters(uuid.uuid4())


async def test_list_concepts_returns_seeded(
    content_service: ContentService, seed_data: dict
) -> None:
    concepts = await content_service.list_concepts(seed_data["chapter"].id)
    assert len(concepts) == 1
    assert concepts[0].title == "Taxonomy"
