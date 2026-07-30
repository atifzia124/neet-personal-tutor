"""The institute isolation boundary.

Every question of the form *"may this teacher see this thing?"* is answered
here and nowhere else. A scoping rule that is applied at nine call sites out of
ten is not a scoping rule, and the tenth is a data breach between two coaching
institutes who compete with each other in the same town.

The rule, in one sentence:

> **A teacher may see a student only through an active membership in a batch
> belonging to the teacher's own organisation, and may see only the work that
> student did in that organisation's tests.**

Two consequences worth stating explicitly, because they are commitments to
customers on both sides of the relationship:

* An institute has **no student list of its own**. It has batches, and batches
  have members. There is no query that returns "all students" for an
  organisation except through its batches — which is what makes "we do not
  market to your students" enforceable rather than promised.
* A student's practice done outside the institute's tests is **not visible to
  the institute**. A teacher sees batch performance and the institute's own
  scheduled tests. What a student does at 11pm on their own is theirs.
"""

from __future__ import annotations

import uuid

from fastapi import Depends
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthorizationError, NotFoundError
from app.db.models import (
    Batch,
    BatchMembership,
    MembershipStatus,
    Organisation,
    StudentProfile,
    TeacherProfile,
    UserRole,
)
from app.shared.deps import CurrentUser, get_session, require_role


async def get_current_teacher(
    principal: CurrentUser = Depends(require_role(UserRole.teacher)),
    session: AsyncSession = Depends(get_session),
) -> TeacherProfile:
    """The teacher's profile, which carries the organisation everything scopes to.

    Returned instead of the `CurrentUser` so that a route cannot accidentally
    proceed without an organisation in hand — there is no way to write a
    teacher endpoint that forgets to scope, because the dependency *is* the
    scope.
    """
    profile = (
        await session.execute(
            select(TeacherProfile).where(TeacherProfile.user_id == principal.user.id)
        )
    ).scalar_one_or_none()
    if profile is None:
        raise AuthorizationError(
            "No teacher profile for this account", code="no_teacher_profile"
        )
    organisation = await session.get(Organisation, profile.organisation_id)
    if organisation is None or not organisation.is_active or organisation.deleted_at is not None:
        # A lapsed contract must close the door on the next request, not at the
        # next deploy.
        raise AuthorizationError(
            "This institute's access is not active", code="organisation_inactive"
        )
    return profile


def batches_of(organisation_id: uuid.UUID) -> Select:
    """Batch ids belonging to one organisation — the root of every scoped query."""
    return select(Batch.id).where(
        Batch.organisation_id == organisation_id, Batch.deleted_at.is_(None)
    )


def student_ids_in(organisation_id: uuid.UUID) -> Select:
    """Every student the organisation may see, and no others.

    Deliberately a subquery rather than a materialised list: used inside an
    `IN (...)`, it is impossible to accidentally widen by forgetting a filter
    downstream.
    """
    return (
        select(BatchMembership.student_id)
        .join(Batch, Batch.id == BatchMembership.batch_id)
        .where(
            Batch.organisation_id == organisation_id,
            Batch.deleted_at.is_(None),
            BatchMembership.status == MembershipStatus.active,
        )
    )


async def assert_batch_in_org(
    session: AsyncSession, batch_id: uuid.UUID, organisation_id: uuid.UUID
) -> Batch:
    """Load a batch, refusing one that belongs to a different institute.

    Raises `NotFoundError` rather than `AuthorizationError` on purpose: a
    teacher probing ids should not be able to learn that a batch exists at
    another institute.
    """
    batch = await session.get(Batch, batch_id)
    if (
        batch is None
        or batch.deleted_at is not None
        or batch.organisation_id != organisation_id
    ):
        raise NotFoundError("Batch not found", code="batch_not_found")
    return batch


async def assert_student_visible(
    session: AsyncSession, student_id: uuid.UUID, organisation_id: uuid.UUID
) -> StudentProfile:
    """Load a student the organisation is entitled to see.

    Same reasoning on the error type: an institute must not be able to discover
    which students exist elsewhere on the platform by trying ids.
    """
    visible = (
        await session.execute(
            student_ids_in(organisation_id).where(BatchMembership.student_id == student_id)
        )
    ).first()
    if visible is None:
        raise NotFoundError("Student not found in your batches", code="student_not_found")
    student = await session.get(StudentProfile, student_id)
    if student is None:  # pragma: no cover - membership implies the profile exists
        raise NotFoundError("Student not found", code="student_not_found")
    return student
