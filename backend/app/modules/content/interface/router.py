"""HTTP routes for the content module. Thin: validate, delegate to the service,
map domain -> response schema. No business logic here.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.modules.content.application.services import ContentService
from app.modules.content.interface.dependencies import get_content_service
from app.modules.content.interface.schemas import ChapterOut, ConceptOut, SubjectOut

router = APIRouter(prefix="/content", tags=["content"])


@router.get("/subjects", response_model=list[SubjectOut])
async def list_subjects(
    service: ContentService = Depends(get_content_service),
) -> list[SubjectOut]:
    return [SubjectOut.from_domain(s) for s in await service.list_subjects()]


@router.get("/subjects/{subject_id}", response_model=SubjectOut)
async def get_subject(
    subject_id: UUID,
    service: ContentService = Depends(get_content_service),
) -> SubjectOut:
    return SubjectOut.from_domain(await service.get_subject(subject_id))


@router.get("/subjects/{subject_id}/chapters", response_model=list[ChapterOut])
async def list_chapters(
    subject_id: UUID,
    service: ContentService = Depends(get_content_service),
) -> list[ChapterOut]:
    return [ChapterOut.from_domain(c) for c in await service.list_chapters(subject_id)]


@router.get("/chapters/{chapter_id}/concepts", response_model=list[ConceptOut])
async def list_concepts(
    chapter_id: UUID,
    service: ContentService = Depends(get_content_service),
) -> list[ConceptOut]:
    return [ConceptOut.from_domain(c) for c in await service.list_concepts(chapter_id)]


@router.get("/concepts/{concept_id}", response_model=ConceptOut)
async def get_concept(
    concept_id: UUID,
    service: ContentService = Depends(get_content_service),
) -> ConceptOut:
    return ConceptOut.from_domain(await service.get_concept(concept_id))
