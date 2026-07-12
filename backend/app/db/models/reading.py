"""Reader (Books) models: full-text reading blocks + annotations + progress.

`reading_block` holds the whole chapter as ordered, typed blocks (the reflowable
book content). `annotation` stores a student's highlights, notes and bookmarks,
anchored to block ids + character offsets (stable across font-size/theme) with a
`quote` fallback. `reading_progress` remembers where each student left off.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin
from app.db.types import GUID, PortableJSON


class ReadingBlock(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "reading_block"
    __table_args__ = (
        UniqueConstraint("chapter_id", "order_index", name="uq_reading_block_order"),
    )

    chapter_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("chapter.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    block_type: Mapped[str] = mapped_column(String(20), nullable=False)  # heading|paragraph|figure
    level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)  # source PDF page (0-based)
    section_ref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    concept_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("concept.id"), nullable=True
    )
    meta: Mapped[dict | None] = mapped_column("metadata", PortableJSON, nullable=True)


class Annotation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "annotation"

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("chapter.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # highlight|note|bookmark
    color: Mapped[str | None] = mapped_column(String(12), nullable=True)
    start_block_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("reading_block.id", ondelete="CASCADE"), nullable=True
    )
    start_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_block_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("reading_block.id", ondelete="CASCADE"), nullable=True
    )
    end_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    note_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ReadingProgress(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "reading_progress"
    __table_args__ = (
        UniqueConstraint("student_id", "chapter_id", name="uq_reading_progress_student_chapter"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("chapter.id", ondelete="CASCADE"), nullable=False, index=True
    )
    block_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    percent: Mapped[float] = mapped_column(Numeric(5, 2), default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
