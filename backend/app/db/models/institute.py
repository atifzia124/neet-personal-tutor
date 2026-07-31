"""Institutes, batches and membership — the B2B tenancy layer.

The shape here answers a commercial question, not a technical one. When an
institute asks *"what happens to our students if we leave?"* and a student asks
*"what happens to my history if I leave the institute?"*, both need an answer
that doesn't require trusting anyone's good intentions. So:

**The student owns the account. The institute owns the batch.**

A `StudentProfile` carries no organisation id. An institute can see a student
only through a `BatchMembership` in one of its own batches, and only the work
done there. That single choice gives, for free:

* A student may belong to two institutes at once — common in this market, where
  a school-linked programme and an evening coaching class overlap.
* A student who leaves keeps everything. Revoking membership removes the
  institute's *view*, never the data.
* A B2C student who later joins an institute is not absorbed by it.
* "We will not market to your students" becomes enforceable rather than
  promised, because the platform has no student list of its own to market to.

The alternative — an `organisation_id` on the student — is simpler to query and
was rejected for exactly these reasons. It makes leaving lossy, makes dual
membership impossible, and makes the ownership question unanswerable.

Isolation is enforced in `app/shared/tenancy.py` rather than repeated at each
call site, because a scoping rule applied in nine places out of ten is not a
scoping rule.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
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
from app.db.mixins import SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import GUID


class MembershipStatus(str, enum.Enum):
    """Why `removed` exists rather than deleting the row.

    A student who leaves mid-year still sat the institute's mocks, and the
    institute still needs its own historical cohort numbers to be stable. So
    membership is ended, not erased — the institute keeps the aggregate it
    already reported, and loses its live view of the student.
    """

    active = "active"
    removed = "removed"


class Organisation(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A coaching institute, school or tuition centre — the billing tenant."""

    __tablename__ = "organisation"
    __table_args__ = (UniqueConstraint("slug", name="uq_organisation_slug"),)

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    # Co-branding. Cheap to store, disproportionately valuable in a negotiation —
    # an institute seeing its own logo on a student report is most of the demo.
    logo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    primary_colour: Mapped[str | None] = mapped_column(String(9), nullable=True)

    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Commercial terms, kept as data so a renewal conversation doesn't need a
    # deploy. `seats` is what they bought; activated seats are counted from
    # memberships, and the gap between the two is the best early churn signal
    # there is.
    seats: Mapped[int | None] = mapped_column(nullable=True)
    contract_ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    batches: Mapped[list[Batch]] = relationship(
        back_populates="organisation", cascade="all, delete-orphan"
    )


class Batch(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A teaching group inside an institute — "NEET 2027 Droppers — Morning".

    The unit cohort analytics are computed over, and the unit a scheduled test
    is offered to.
    """

    __tablename__ = "batch"
    __table_args__ = (
        UniqueConstraint("organisation_id", "slug", name="uq_batch_org_slug"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    # Which NEET sitting this batch is preparing for — a dropper batch and a
    # Class 11 batch need different pacing and should never be compared.
    target_year: Mapped[int | None] = mapped_column(nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    organisation: Mapped[Organisation] = relationship(back_populates="batches")
    memberships: Mapped[list[BatchMembership]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class BatchMembership(UUIDPrimaryKeyMixin, Base):
    """The only link between a student and an institute.

    Everything an institute may see about a student is reachable from here and
    nowhere else, which is what makes the isolation claim checkable rather than
    aspirational.
    """

    __tablename__ = "batch_membership"
    __table_args__ = (
        UniqueConstraint("batch_id", "student_id", name="uq_batch_membership"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("batch.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The institute's own identifier for the student — roll number, admission
    # number. Teachers navigate by this, not by email.
    roll_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[MembershipStatus] = mapped_column(
        Enum(MembershipStatus, name="membership_status"),
        default=MembershipStatus.active,
        nullable=False,
        index=True,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    batch: Mapped[Batch] = relationship(back_populates="memberships")


class TeacherProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A teacher or institute administrator, scoped to one organisation.

    Deliberately not a student with extra permissions: a teacher has no learning
    history, no mastery model and no streak, and modelling them as a student
    would put a teacher's practice attempts into their own batch analytics.
    """

    __tablename__ = "teacher_profile"

    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    organisation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Two independent capabilities rather than a role ladder, because the two
    # jobs genuinely come apart: the owner of a small institute often teaches,
    # and a senior faculty member often should not see billing.
    #
    #   is_owner   -> manage teachers, seats, branding, billing
    #   is_faculty -> upload material, write questions, schedule tests
    is_owner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_faculty: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ContentKind(str, enum.Enum):
    """What a piece of institute material *is*, from a student's point of view.

    Kept coarse on purpose. An institute will want twenty categories; a student
    scanning a list wants four. The finer organisation is the subject/chapter
    tagging, not the type.
    """

    notes = "notes"           # PDFs, scans, written notes
    assignment = "assignment"  # homework, worksheets, DPPs
    video = "video"           # a link, never a hosted file
    reference = "reference"   # syllabus, formula sheets, timetables


class InstituteContent(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A study material an institute has shared with its students.

    **The institute owns this row and everything it points at.** That is a
    contractual promise, so it is also a structural one: `organisation_id` is
    not nullable, the storage key is namespaced by organisation, and deleting an
    institute takes its files with it. The export endpoint exists for the same
    reason — "you can leave with your content" has to be a button, not a support
    ticket.

    Files and links share one table because they are the same thing to a
    student: something their teacher put in front of them. Video is deliberately
    a link only — hosting is a different business with different unit economics,
    and every institute already has its lectures somewhere.
    """

    __tablename__ = "institute_content"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Null means the whole institute can see it. Set means one batch only —
    # a Class 11 batch should not be shown the droppers' revision sheets.
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("batch.id", ondelete="CASCADE"), nullable=True, index=True
    )

    kind: Mapped[ContentKind] = mapped_column(
        Enum(ContentKind, name="content_kind"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Exactly one of these is set. A file lives in object storage under a key
    # this row owns; a link is just a URL we never fetch.
    storage_key: Mapped[str | None] = mapped_column(String(400), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(200), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    external_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Where it sits in the syllabus. Both nullable: an institute's timetable
    # belongs to no chapter, and refusing to accept it until one is chosen is
    # how a library ends up empty.
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("subject.id", ondelete="SET NULL"), nullable=True
    )
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("chapter.id", ondelete="SET NULL"), nullable=True, index=True
    )
    topic: Mapped[str | None] = mapped_column(String(160), nullable=True)

    # A date, not a timestamp. "Due Friday" is how a worksheet is actually set;
    # inventing a time of day would make a student late at 00:01 for something
    # their teacher meant to collect in the evening class. Only assignments use
    # it, but the column is not constrained to them — a reference sheet that is
    # only relevant until the Sunday mock is a real thing to want.
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)

    # Drafts exist so a teacher can stage a week's material and release it on
    # the day, rather than students seeing tomorrow's worksheet tonight.
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, index=True
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    @property
    def is_file(self) -> bool:
        return self.storage_key is not None


class FeeStatus(str, enum.Enum):
    due = "due"
    paid = "paid"
    waived = "waived"


class FeeRecord(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """One instalment an institute is expecting from one student.

    **This is a ledger the institute keeps, not a payment processor.** Nothing
    here takes money. Handling payments means PCI scope, refunds, chargebacks
    and reconciliation — a different business with different regulation, and the
    institute already has a way to collect. What they do not have is a parent
    who can see what is due without phoning the front desk, which is the
    entirety of the problem worth solving.

    So `status` is set by the institute when they have been paid. The number
    here is only ever as true as the person who typed it, and the screen says
    so rather than implying a bank feed.
    """

    __tablename__ = "fee_record"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("student_profile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("batch.id", ondelete="SET NULL"), nullable=True
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Stored in whole rupees. Fractions of a rupee do not exist in this market
    # and a float here would eventually show a parent ₹24,999.999999.
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[FeeStatus] = mapped_column(
        Enum(FeeStatus, name="fee_status"), default=FeeStatus.due, nullable=False, index=True
    )
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class Notice(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Something the institute wants families to know.

    Separate from study material on purpose: a holiday announcement and a
    worksheet are read by different people at different moments, and putting a
    notice in the chapter shelf buries it while putting a worksheet here
    interrupts a parent who cannot act on it.

    `audience` decides who sees it. A notice for parents is not automatically a
    notice for students — "fees are due Friday" is a message to the person
    paying, and sending it to a sixteen-year-old sitting a mock on Sunday adds
    pressure that changes nothing.
    """

    __tablename__ = "notice"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("organisation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("batch.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # "parents" | "students" | "everyone"
    audience: Mapped[str] = mapped_column(String(20), default="everyone", nullable=False)
    # Pinned notices stay at the top until unpinned. Used sparingly — an exam
    # timetable, not a weekly update.
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
