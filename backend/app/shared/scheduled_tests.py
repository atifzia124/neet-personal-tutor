"""Admin-scheduled test series — building the paper and owning the window.

A coaching centre's Sunday mock works because everyone sits the same paper at
the same time. That single property is what makes a rank meaningful, and it is
the only thing self-serve practice cannot give a student. Everything here exists
to preserve it:

* **The paper is built once, at publish time.** Drawing questions per student
  would hand each of them a different exam and quietly destroy comparability.
* **The window is enforced here, on the server.** Hiding a closed test in the UI
  is presentation; refusing to start it is the rule. A student who keeps the tab
  open past the closing time must be refused, not accommodated.
* **One sitting per student**, backed by a unique constraint rather than a
  check-then-insert, so a double-tap on a flaky connection cannot open a second
  attempt and discard the first one's answers.

What is deliberately *not* here: no leaderboard, no percentile against peers.
Those need a cohort large enough that a rank means something, and publishing a
rank derived from four students would be worse than publishing nothing.

Lives in `shared` rather than inside `assessment` because both sides need it and
modules never import each other's internals: **admin** authors and publishes a
test, **assessment** enforces the window when a student starts one.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Batch,
    BatchMembership,
    MembershipStatus,
    MockTest,
    MockTestAttempt,
    ScheduledTest,
    ScheduledTestStatus,
)
from app.shared.paper_builder import ChapterDraw, build_paper
from app.shared.timeutil import as_utc_or_none, utcnow

# A window shorter than the paper is a scheduling mistake, not a tight deadline.
MIN_WINDOW_SLACK_MINUTES = 0


@dataclass(frozen=True)
class TestWindow:
    """Where a test sits relative to now, from the server's point of view."""

    state: str  # "upcoming" | "live" | "closed"
    opens_at: datetime
    closes_at: datetime

    @property
    def is_open(self) -> bool:
        return self.state == "live"


def window_for(test: ScheduledTest, now: datetime | None = None) -> TestWindow:
    now = now or utcnow()
    opens = as_utc_or_none(test.opens_at)
    closes = as_utc_or_none(test.closes_at)
    assert opens is not None and closes is not None
    if now < opens:
        state = "upcoming"
    elif now > closes:
        state = "closed"
    else:
        state = "live"
    return TestWindow(state=state, opens_at=opens, closes_at=closes)


def clamp_deadline(test: ScheduledTest, deadline: datetime) -> datetime:
    """A sitting may not run past the window, however long the paper is.

    A student who starts ten minutes before closing gets ten minutes, not the
    full duration — the same as walking into an exam hall late. Without this the
    server would happily hold a clock open past the window it belongs to, and
    the scores would no longer be comparable, which is the only reason the
    window exists.
    """
    closes = as_utc_or_none(test.closes_at)
    assert closes is not None
    return min(deadline, closes)


class ScheduledTestService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------- authoring
    async def create(
        self,
        *,
        title: str,
        description: str | None,
        opens_at: datetime,
        closes_at: datetime,
        duration_minutes: int,
        blueprint: dict,
        created_by_id: uuid.UUID | None,
        organisation_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
    ) -> ScheduledTest:
        if closes_at <= opens_at:
            raise DomainRuleError(
                "The test must close after it opens.", code="invalid_window"
            )
        available = (closes_at - opens_at).total_seconds() / 60
        if duration_minutes > available - MIN_WINDOW_SLACK_MINUTES:
            # Otherwise a student who starts legitimately runs out of window
            # before running out of clock, and loses marks to arithmetic.
            raise DomainRuleError(
                f"The window is {int(available)} minutes but the paper allows "
                f"{duration_minutes}. Widen the window or shorten the paper.",
                code="window_shorter_than_paper",
            )
        test = ScheduledTest(
            title=title,
            description=description,
            opens_at=opens_at,
            closes_at=closes_at,
            duration_minutes=duration_minutes,
            blueprint=blueprint,
            created_by_id=created_by_id,
            organisation_id=organisation_id,
            batch_id=batch_id,
            status=ScheduledTestStatus.draft,
        )
        self._session.add(test)
        await self._session.flush()
        return test

    async def build_paper(self, test: ScheduledTest) -> MockTest:
        """Draw the paper from the seeded bank according to the blueprint.

        Salted with the test's own id, which is what makes every student sit the
        identical paper — and what makes a rebuild after a typo return the paper
        the admin reviewed rather than a new one. Self-serve papers use the same
        builder with a per-attempt salt, so a retake is a fresh draw.
        """
        blueprint = test.blueprint or {}
        wanted = blueprint.get("chapters") or []
        # A teacher's own paper carries an explicit list instead of, or as well
        # as, chapters to draw from. Their questions keep the order they wrote
        # them in; see `build_paper`.
        own = [uuid.UUID(str(q)) for q in (blueprint.get("question_ids") or [])]
        if not wanted and not own:
            raise DomainRuleError(
                "The blueprint has no questions and no chapters to draw from.",
                code="empty_blueprint",
            )
        draws = [
            ChapterDraw(uuid.UUID(str(e["chapter_id"])), int(e.get("count") or 0))
            for e in wanted
        ]
        return await build_paper(
            self._session,
            title=test.title,
            draws=draws,
            question_ids=own,
            salt=str(test.id),
            duration_minutes=test.duration_minutes,
            organisation_id=test.organisation_id,
            marks_correct=int(blueprint.get("marks_correct") or 4),
            marks_incorrect=int(blueprint.get("marks_incorrect") or -1),
        )

    async def publish(self, test_id: uuid.UUID) -> ScheduledTest:
        test = await self._get(test_id)
        if test.status == ScheduledTestStatus.published:
            return test
        if test.status == ScheduledTestStatus.cancelled:
            raise DomainRuleError(
                "This test was cancelled. Create a new one.", code="test_cancelled"
            )
        mock = await self.build_paper(test)
        test.mock_test_id = mock.id
        test.status = ScheduledTestStatus.published
        test.published_at = utcnow()
        await self._session.flush()
        return test

    async def cancel(self, test_id: uuid.UUID) -> ScheduledTest:
        test = await self._get(test_id)
        test.status = ScheduledTestStatus.cancelled
        await self._session.flush()
        return test

    # -------------------------------------------------------------- reading
    async def _get(self, test_id: uuid.UUID) -> ScheduledTest:
        test = await self._session.get(ScheduledTest, test_id)
        if test is None:
            raise NotFoundError("Scheduled test not found", code="scheduled_test_not_found")
        return test

    async def list_for_admin(
        self, organisation_id: uuid.UUID | None = None
    ) -> list[ScheduledTest]:
        """Platform admin sees everything; a teacher sees only their institute's."""
        stmt = select(ScheduledTest).order_by(ScheduledTest.opens_at.desc())
        if organisation_id is not None:
            stmt = stmt.where(ScheduledTest.organisation_id == organisation_id)
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_student(self, student_id: uuid.UUID) -> list[dict]:
        """Published tests with their window state and this student's attempt.

        Closed tests stay in the list rather than disappearing: a student who
        missed one should see that it happened, and one who sat it needs the
        route back to their report.

        **Scoped to the student's own batches.** A test belonging to an
        institute is visible only to students in that institute's batches;
        platform-wide tests (no organisation) are visible to everyone. Without
        this, two coaching institutes on the same platform would see each
        other's test series — including, before it opens, the fact that it
        exists at all.
        """
        my_batches = (
            select(BatchMembership.batch_id)
            .where(
                BatchMembership.student_id == student_id,
                BatchMembership.status == MembershipStatus.active,
            )
            .scalar_subquery()
        )
        my_orgs = (
            select(Batch.organisation_id)
            .join(BatchMembership, BatchMembership.batch_id == Batch.id)
            .where(
                BatchMembership.student_id == student_id,
                BatchMembership.status == MembershipStatus.active,
                Batch.deleted_at.is_(None),
            )
            .scalar_subquery()
        )
        tests = list(
            (
                await self._session.execute(
                    select(ScheduledTest)
                    .where(
                        ScheduledTest.status == ScheduledTestStatus.published,
                        or_(
                            # Platform-wide.
                            ScheduledTest.organisation_id.is_(None),
                            # Aimed at one batch this student is in.
                            ScheduledTest.batch_id.in_(my_batches),
                            # Aimed at the whole institute.
                            and_(
                                ScheduledTest.batch_id.is_(None),
                                ScheduledTest.organisation_id.in_(my_orgs),
                            ),
                        ),
                    )
                    .order_by(ScheduledTest.opens_at)
                )
            )
            .scalars()
            .all()
        )
        attempts = {
            a.scheduled_test_id: a
            for a in (
                await self._session.execute(
                    select(MockTestAttempt).where(
                        MockTestAttempt.student_id == student_id,
                        MockTestAttempt.scheduled_test_id.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        }
        counts = dict(
            (
                await self._session.execute(
                    select(
                        MockTestAttempt.scheduled_test_id,
                        func.count(MockTestAttempt.id),
                    )
                    .where(MockTestAttempt.scheduled_test_id.is_not(None))
                    .group_by(MockTestAttempt.scheduled_test_id)
                )
            ).all()
        )

        now = utcnow()
        out = []
        for test in tests:
            window = window_for(test, now)
            attempt = attempts.get(test.id)
            out.append(
                {
                    "test": test,
                    "window": window,
                    "attempt": attempt,
                    "sat_count": int(counts.get(test.id, 0)),
                }
            )
        return out

    # ------------------------------------------------------------ the rule
    async def _may_sit(self, test: ScheduledTest, student_id: uuid.UUID) -> bool:
        """Is this test offered to this student?

        Platform-wide tests are open to all. An institute's test needs an active
        membership — in the specific batch if one is named, otherwise anywhere
        in that institute.
        """
        if test.organisation_id is None and test.batch_id is None:
            return True

        stmt = (
            select(BatchMembership.id)
            .join(Batch, Batch.id == BatchMembership.batch_id)
            .where(
                BatchMembership.student_id == student_id,
                BatchMembership.status == MembershipStatus.active,
                Batch.deleted_at.is_(None),
            )
        )
        if test.batch_id is not None:
            stmt = stmt.where(Batch.id == test.batch_id)
        else:
            stmt = stmt.where(Batch.organisation_id == test.organisation_id)
        return (await self._session.execute(stmt.limit(1))).first() is not None

    async def assert_startable(self, test_id: uuid.UUID, student_id: uuid.UUID) -> ScheduledTest:
        """The whole point of a scheduled test. Raises unless it may start now."""
        test = await self._get(test_id)
        if test.status != ScheduledTestStatus.published:
            raise DomainRuleError("This test is not open to students.", code="test_not_published")

        # Filtering the *list* is presentation; this is the rule. Without it a
        # student could sit a rival institute's paper by pasting its id.
        if not await self._may_sit(test, student_id):
            raise NotFoundError(
                "Scheduled test not found", code="scheduled_test_not_found"
            )

        window = window_for(test)
        if window.state == "upcoming":
            raise DomainRuleError(
                f"This test opens at {window.opens_at:%d %b %Y, %H:%M} UTC.",
                code="test_not_open_yet",
                details={"opens_at": window.opens_at.isoformat()},
            )
        if window.state == "closed":
            raise DomainRuleError(
                "This test has closed.",
                code="test_closed",
                details={"closed_at": window.closes_at.isoformat()},
            )

        existing = (
            await self._session.execute(
                select(MockTestAttempt).where(
                    MockTestAttempt.scheduled_test_id == test.id,
                    MockTestAttempt.student_id == student_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise DomainRuleError(
                "You have already sat this test.",
                code="already_attempted",
                details={"attempt_id": str(existing.id)},
            )
        return test
