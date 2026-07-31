"""Fees and notices — what an institute tells families.

  Institute side
    GET    /institute/fees              the ledger, filterable
    POST   /institute/fees              raise an instalment
    PATCH  /institute/fees/{id}         mark it paid or waived
    GET    /institute/notices           what we have posted
    POST   /institute/notices           post one
    DELETE /institute/notices/{id}      take it down

  Family side
    GET    /parent/children/{id}/fees   what is due for my child
    GET    /notices                     posted to me

**Nothing here takes money.** This is a ledger, not a payment processor.
Handling payments means PCI scope, refunds, chargebacks and reconciliation — a
different business with different regulation, and every institute already has a
way to collect. What they do not have is a parent who can see what is
outstanding without phoning the front desk, and that is the whole problem worth
solving.

Which means every number here is only as true as the person who typed it. The
parent screen says so, rather than implying a bank feed.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Batch,
    BatchMembership,
    FeeRecord,
    FeeStatus,
    MembershipStatus,
    Notice,
    Organisation,
    ParentStudentLink,
    StudentProfile,
    TeacherProfile,
    UserRole,
)
from app.shared.deps import CurrentUser, get_current_user, get_session
from app.shared.tenancy import assert_student_visible, get_current_teacher
from app.shared.timeutil import utcnow

router = APIRouter(tags=["institute-notices"])


# ------------------------------------------------------------------ schemas
class FeeIn(BaseModel):
    student_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    # Whole rupees. Fractions of a rupee do not exist in this market, and a
    # float would eventually show a parent ₹24,999.999999.
    amount: int = Field(ge=1, le=10_000_000)
    due_on: date
    note: str | None = Field(default=None, max_length=1000)


class FeePatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(due|paid|waived)$")
    paid_on: date | None = None
    note: str | None = Field(default=None, max_length=1000)


class FeeOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str | None
    title: str
    amount: int
    due_on: date
    status: str
    paid_on: date | None
    note: str | None
    days_overdue: int


def _fee_out(row: FeeRecord, name: str | None) -> FeeOut:
    overdue = (
        (date.today() - row.due_on).days
        if row.status == FeeStatus.due and row.due_on < date.today()
        else 0
    )
    return FeeOut(
        id=row.id,
        student_id=row.student_id,
        student_name=name,
        title=row.title,
        amount=row.amount,
        due_on=row.due_on,
        status=row.status.value,
        paid_on=row.paid_on,
        note=row.note,
        days_overdue=max(0, overdue),
    )


async def _names(session: AsyncSession, rows: list[FeeRecord]) -> dict[uuid.UUID, str]:
    if not rows:
        return {}
    return dict(
        (
            await session.execute(
                select(StudentProfile.id, StudentProfile.full_name).where(
                    StudentProfile.id.in_([r.student_id for r in rows])
                )
            )
        ).all()
    )


# ------------------------------------------------------------ institute side
@router.get("/institute/fees", response_model=list[FeeOut])
async def list_fees(
    status: str | None = Query(default=None, pattern="^(due|paid|waived)$"),
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[FeeOut]:
    """The institute's own ledger. Overdue first — that is what it is opened for."""
    query = select(FeeRecord).where(
        FeeRecord.organisation_id == teacher.organisation_id,
        FeeRecord.deleted_at.is_(None),
    )
    if status:
        query = query.where(FeeRecord.status == FeeStatus(status))
    rows = list((await session.execute(query.order_by(FeeRecord.due_on))).scalars().all())
    names = await _names(session, rows)
    out = [_fee_out(r, names.get(r.student_id)) for r in rows]
    out.sort(key=lambda f: (f.status != "due", -f.days_overdue, f.due_on))
    return out


@router.post("/institute/fees", response_model=FeeOut, status_code=201)
async def raise_fee(
    body: FeeIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> FeeOut:
    """Raise an instalment against a student the institute actually teaches."""
    # Re-derived from membership rather than trusted from the body, so an id
    # from another institute is a 404 and not a row in their ledger.
    await assert_student_visible(session, body.student_id, teacher.organisation_id)
    row = FeeRecord(
        organisation_id=teacher.organisation_id,
        student_id=body.student_id,
        batch_id=body.batch_id,
        title=body.title,
        amount=body.amount,
        due_on=body.due_on,
        note=body.note,
        status=FeeStatus.due,
    )
    session.add(row)
    await session.commit()
    names = await _names(session, [row])
    return _fee_out(row, names.get(row.student_id))


@router.patch("/institute/fees/{fee_id}", response_model=FeeOut)
async def update_fee(
    fee_id: uuid.UUID,
    body: FeePatch,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> FeeOut:
    """Mark it paid or waived.

    Marking paid without a date stamps today, because a fee marked paid with no
    date is the row that causes the argument three months later.
    """
    row = await session.get(FeeRecord, fee_id)
    if (
        row is None
        or row.organisation_id != teacher.organisation_id
        or row.deleted_at is not None
    ):
        raise NotFoundError("Fee not found", code="fee_not_found")

    if body.status is not None:
        row.status = FeeStatus(body.status)
        if row.status == FeeStatus.paid and row.paid_on is None:
            row.paid_on = body.paid_on or date.today()
        if row.status == FeeStatus.due:
            row.paid_on = None
    if body.paid_on is not None:
        row.paid_on = body.paid_on
    if body.note is not None:
        row.note = body.note
    await session.commit()
    names = await _names(session, [row])
    return _fee_out(row, names.get(row.student_id))


class NoticeIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=8000)
    batch_id: uuid.UUID | None = None
    audience: str = Field(default="everyone", pattern="^(parents|students|everyone)$")
    is_pinned: bool = False


class NoticeOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    audience: str
    is_pinned: bool
    batch_id: uuid.UUID | None
    institute_name: str | None
    published_at: datetime | None
    created_at: datetime


def _notice_out(row: Notice, org_name: str | None) -> NoticeOut:
    return NoticeOut(
        id=row.id,
        title=row.title,
        body=row.body,
        audience=row.audience,
        is_pinned=row.is_pinned,
        batch_id=row.batch_id,
        institute_name=org_name,
        published_at=row.published_at,
        created_at=row.created_at,
    )


@router.get("/institute/notices", response_model=list[NoticeOut])
async def list_notices(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[NoticeOut]:
    rows = list(
        (
            await session.execute(
                select(Notice)
                .where(
                    Notice.organisation_id == teacher.organisation_id,
                    Notice.deleted_at.is_(None),
                )
                .order_by(Notice.is_pinned.desc(), Notice.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    org = await session.get(Organisation, teacher.organisation_id)
    return [_notice_out(r, org.name if org else None) for r in rows]


@router.post("/institute/notices", response_model=NoticeOut, status_code=201)
async def post_notice(
    body: NoticeIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> NoticeOut:
    """Post a notice.

    `audience` is not a formality. "Fees are due Friday" is a message to the
    person paying; sending it to a sixteen-year-old sitting a mock on Sunday
    adds pressure and changes nothing.
    """
    if not (teacher.is_faculty or teacher.is_owner):
        raise DomainRuleError("Your account cannot post notices.", code="not_faculty")
    row = Notice(
        organisation_id=teacher.organisation_id,
        batch_id=body.batch_id,
        title=body.title,
        body=body.body,
        audience=body.audience,
        is_pinned=body.is_pinned,
        published_at=utcnow(),
        created_by_id=teacher.user_id,
    )
    session.add(row)
    await session.commit()
    org = await session.get(Organisation, teacher.organisation_id)
    return _notice_out(row, org.name if org else None)


@router.delete("/institute/notices/{notice_id}", status_code=204)
async def delete_notice(
    notice_id: uuid.UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.get(Notice, notice_id)
    if (
        row is None
        or row.organisation_id != teacher.organisation_id
        or row.deleted_at is not None
    ):
        raise NotFoundError("Notice not found", code="notice_not_found")
    row.deleted_at = utcnow()
    await session.commit()


# --------------------------------------------------------------- family side
async def _may_see_student(
    principal: CurrentUser, student_id: uuid.UUID, session: AsyncSession
) -> None:
    """A parent may see a child they are linked to. A student, themselves.

    NotFound rather than Forbidden, as everywhere else: a 403 on someone else's
    child confirms that child exists on the platform.
    """
    if principal.user.role == UserRole.student:
        if (
            principal.student_profile is None
            or principal.student_profile.id != student_id
        ):
            raise NotFoundError("Not found", code="student_not_found")
        return
    if principal.parent_profile is None:
        raise NotFoundError("Not found", code="student_not_found")
    link = (
        await session.execute(
            select(ParentStudentLink).where(
                ParentStudentLink.parent_id == principal.parent_profile.id,
                ParentStudentLink.student_id == student_id,
                ParentStudentLink.status == "active",
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise NotFoundError("Not found", code="student_not_found")


class FamilyFeesOut(BaseModel):
    total_due: int
    overdue: int
    fees: list[FeeOut]
    disclaimer: str


@router.get("/parent/children/{student_id}/fees", response_model=FamilyFeesOut)
async def child_fees(
    student_id: uuid.UUID,
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> FamilyFeesOut:
    """What the institute says is outstanding for this child.

    The disclaimer is part of the response rather than a UI decision, because
    it is the single most important sentence on the screen: this is a record an
    institute keeps by hand, and a parent who assumes it is a bank feed will
    think they have paid when the front desk has not updated it.
    """
    await _may_see_student(principal, student_id, session)
    rows = list(
        (
            await session.execute(
                select(FeeRecord)
                .where(
                    FeeRecord.student_id == student_id,
                    FeeRecord.deleted_at.is_(None),
                )
                .order_by(FeeRecord.due_on)
            )
        )
        .scalars()
        .all()
    )
    names = await _names(session, rows)
    fees = [_fee_out(r, names.get(r.student_id)) for r in rows]
    return FamilyFeesOut(
        total_due=sum(f.amount for f in fees if f.status == "due"),
        overdue=sum(1 for f in fees if f.days_overdue > 0),
        fees=fees,
        disclaimer=(
            "This is the record your institute keeps, updated by hand. If you have "
            "paid and it still shows as due, it has not been marked yet — check with "
            "them rather than paying twice."
        ),
    )


@router.get("/notices", response_model=list[NoticeOut])
async def my_notices(
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[NoticeOut]:
    """Notices posted to this family, newest first, pinned on top.

    A parent sees the notices for every child they are linked to; a student sees
    their own. Audience is respected in both directions — a notice for parents
    does not reach the student, which is the point of the field.
    """
    if principal.user.role == UserRole.student:
        assert principal.student_profile is not None
        student_ids = [principal.student_profile.id]
        wanted = ("students", "everyone")
    elif principal.parent_profile is not None:
        student_ids = list(
            (
                await session.execute(
                    select(ParentStudentLink.student_id).where(
                        ParentStudentLink.parent_id == principal.parent_profile.id,
                        ParentStudentLink.status == "active",
                    )
                )
            )
            .scalars()
            .all()
        )
        wanted = ("parents", "everyone")
    else:
        return []

    if not student_ids:
        return []

    memberships = (
        await session.execute(
            select(BatchMembership.batch_id, Batch.organisation_id)
            .join(Batch, Batch.id == BatchMembership.batch_id)
            .where(
                BatchMembership.student_id.in_(student_ids),
                BatchMembership.status == MembershipStatus.active,
                Batch.deleted_at.is_(None),
            )
        )
    ).all()
    if not memberships:
        return []
    batch_ids = {b for b, _ in memberships}
    org_ids = {o for _, o in memberships}

    rows = list(
        (
            await session.execute(
                select(Notice)
                .where(
                    Notice.deleted_at.is_(None),
                    Notice.published_at.isnot(None),
                    Notice.audience.in_(wanted),
                    # Either aimed at a batch this family is in, or at the whole
                    # institute. Never another institute's, and never a batch
                    # they left.
                    or_(
                        Notice.batch_id.in_(batch_ids),
                        Notice.batch_id.is_(None)
                        & Notice.organisation_id.in_(org_ids),
                    ),
                )
                .order_by(Notice.is_pinned.desc(), Notice.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    org_names = dict(
        (
            await session.execute(
                select(Organisation.id, Organisation.name).where(
                    Organisation.id.in_([r.organisation_id for r in rows] or [None])
                )
            )
        ).all()
    )
    return [_notice_out(r, org_names.get(r.organisation_id)) for r in rows]
