"""NCERT text ingestion (biology-beta 04.2).

Takes clean chapter text and produces a versioned set of retrievable chunks.
No OCR/auto-detection (deferred) — this is the simple, versioned path the beta
needs. Re-ingesting the same text is idempotent (checksum-deduped); ingesting
changed text creates a new immutable version.

Chunking is deterministic (paragraph-aware, greedily merged to a target size) so
re-chunking is reproducible and diff-able.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ContentChunk,
    ContentSource,
    ContentStatus,
    ContentVersion,
    SourceType,
)

TARGET_TOKENS = 280          # ~= words; NCERT paragraphs are short
MAX_TOKENS = 420


def _approx_tokens(text: str) -> int:
    return len(text.split())


def _checksum(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def chunk_text(raw_text: str) -> list[tuple[str, str]]:
    """Split into (chunk_type, text) pairs. Headings become their own short chunks;
    paragraphs are greedily merged toward the target size."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_text.strip()) if b.strip()]
    chunks: list[tuple[str, str]] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            chunks.append(("text", "\n\n".join(buffer)))
            buffer.clear()

    for block in blocks:
        is_heading = len(block) <= 80 and "\n" not in block and not block.endswith(".")
        if is_heading:
            flush()
            chunks.append(("heading", block))
            continue
        buffer.append(block)
        if _approx_tokens("\n\n".join(buffer)) >= TARGET_TOKENS:
            flush()
    flush()

    # Hard-split any oversized chunk.
    final: list[tuple[str, str]] = []
    for ctype, text in chunks:
        if _approx_tokens(text) <= MAX_TOKENS:
            final.append((ctype, text))
            continue
        words = text.split()
        for i in range(0, len(words), MAX_TOKENS):
            final.append((ctype, " ".join(words[i : i + MAX_TOKENS])))
    return final


@dataclass(slots=True)
class IngestResult:
    source_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    chunk_count: int
    reused: bool          # True if this exact text was already ingested


async def ingest_chapter_text(
    session: AsyncSession,
    *,
    title: str,
    raw_text: str,
    subject_id: uuid.UUID | None = None,
    chapter_id: uuid.UUID | None = None,
    concept_id: uuid.UUID | None = None,
    source_type: SourceType = SourceType.ncert_text,
    publish: bool = True,
    uploaded_by: uuid.UUID | None = None,
) -> IngestResult:
    """Idempotent, versioned ingestion of one chapter's text.

    - Same text (by checksum) → returns the existing published version (no dup).
    - New/changed text → new source (if new checksum) + new version + chunks.
    """
    checksum = _checksum(raw_text)

    existing_source = (
        await session.execute(
            select(ContentSource).where(ContentSource.checksum == checksum)
        )
    ).scalar_one_or_none()
    if existing_source is not None:
        published = (
            await session.execute(
                select(ContentVersion)
                .where(
                    ContentVersion.content_source_id == existing_source.id,
                    ContentVersion.status == ContentStatus.published,
                )
                .order_by(ContentVersion.version_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if published is not None:
            count = (
                await session.execute(
                    select(func.count(ContentChunk.id)).where(
                        ContentChunk.content_version_id == published.id
                    )
                )
            ).scalar_one()
            return IngestResult(
                source_id=existing_source.id,
                version_id=published.id,
                version_number=published.version_number,
                chunk_count=int(count),
                reused=True,
            )
        source = existing_source
    else:
        source = ContentSource(
            source_type=source_type,
            title=title,
            subject_id=subject_id,
            chapter_id=chapter_id,
            checksum=checksum,
            uploaded_by=uploaded_by,
        )
        session.add(source)
        await session.flush()

    # Next version number for this source.
    last = (
        await session.execute(
            select(func.max(ContentVersion.version_number)).where(
                ContentVersion.content_source_id == source.id
            )
        )
    ).scalar_one()
    version_number = (last or 0) + 1

    version = ContentVersion(
        content_source_id=source.id,
        version_number=version_number,
        status=ContentStatus.published if publish else ContentStatus.staged,
        published_at=datetime.now(timezone.utc) if publish else None,
        pipeline_meta={"chunker": "paragraph.v1", "target_tokens": TARGET_TOKENS},
    )
    session.add(version)
    await session.flush()

    pieces = chunk_text(raw_text)
    for idx, (ctype, text) in enumerate(pieces):
        session.add(
            ContentChunk(
                content_version_id=version.id,
                concept_id=concept_id,
                chunk_index=idx,
                text=text,
                chunk_type=ctype,
                token_count=_approx_tokens(text),
                meta={"chapter_id": str(chapter_id) if chapter_id else None},
            )
        )
    await session.flush()

    return IngestResult(
        source_id=source.id,
        version_id=version.id,
        version_number=version_number,
        chunk_count=len(pieces),
        reused=False,
    )
