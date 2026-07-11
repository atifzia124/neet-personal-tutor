"""Content-versioning ORM models (Phase 3 §4.1, biology-beta 04.1).

Immutable source → versioned processing runs → semantic chunks. Source data is
never overwritten: re-ingesting a chapter creates a new `content_version`; only
one version per source is `published` at a time. Chunks are the grounding units
the RAG retriever searches, and each carries provenance back to its version.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class SourceType(str, enum.Enum):
    ncert_pdf = "ncert_pdf"
    ncert_text = "ncert_text"
    pyq = "pyq"
    reference = "reference"
    manual = "manual"
    ai_generated = "ai_generated"


class ContentStatus(str, enum.Enum):
    ingesting = "ingesting"
    staged = "staged"
    in_review = "in_review"
    published = "published"
    archived = "archived"
    rejected = "rejected"


class ContentSource(UUIDPrimaryKeyMixin, Base):
    """Immutable raw-source registry (checksum-deduped)."""

    __tablename__ = "content_source"
    __table_args__ = (UniqueConstraint("checksum", name="uq_content_source_checksum"),)

    source_type: Mapped[SourceType] = mapped_column(
        Enum(SourceType, name="source_type"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("subject.id"), nullable=True
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("chapter.id"), nullable=True
    )
    uri: Mapped[str] = mapped_column(Text, nullable=False, default="inline://text")
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    versions: Mapped[list[ContentVersion]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )


class ContentVersion(UUIDPrimaryKeyMixin, Base):
    """Each processing run of a source = a new, immutable version."""

    __tablename__ = "content_version"
    __table_args__ = (
        UniqueConstraint("content_source_id", "version_number", name="uq_content_version_number"),
    )

    content_source_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("content_source.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ContentStatus] = mapped_column(
        Enum(ContentStatus, name="content_status"),
        default=ContentStatus.ingesting,
        nullable=False,
        index=True,
    )
    pipeline_meta: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    source: Mapped[ContentSource] = relationship(back_populates="versions")
    chunks: Mapped[list[ContentChunk]] = relationship(
        back_populates="version", cascade="all, delete-orphan"
    )


class ContentChunk(UUIDPrimaryKeyMixin, Base):
    """A semantic chunk produced by ingestion — the unit the retriever searches."""

    __tablename__ = "content_chunk"
    __table_args__ = (
        UniqueConstraint("content_version_id", "chunk_index", name="uq_content_chunk_index"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_nonneg"),
    )

    content_version_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("content_version.id", ondelete="CASCADE"), nullable=False, index=True
    )
    concept_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("concept.id"), nullable=True, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_type: Mapped[str] = mapped_column(String(20), default="text", nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vector_point_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    meta: Mapped[dict | None] = mapped_column("metadata", PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    version: Mapped[ContentVersion] = relationship(back_populates="chunks")
