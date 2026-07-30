"""What a parent is shown, and what they are deliberately not shown.

Parents pay for this product in India, and they are the audience most likely to
misread it. Two failure modes shape everything here.

**The first is surveillance.** A parent given raw tutor transcripts and
minute-by-minute activity turns the product into something a student learns to
route around — a second phone, a friend's account, an app deleted before dinner.
So a parent sees aggregates, trends and attendance at *scheduled* tests. Never
conversations, never individual questions, never what was searched at 11pm.

**The second is false precision.** "Predicted score: 612" is the number a parent
will repeat to their child, and it is not knowable — NEET 2027 normalises across
~20 shifts. The old parent summary showed exactly that. It now shows the band,
same as the student sees, because a parent and a child working from different
numbers is worse than either number alone.

The weekly summary is assembled from observed facts and templated, not written
by a model. A generated paragraph about someone's child is a place where
plausible-sounding invention does real damage, and there is nothing here a
template cannot say.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attempt,
    Batch,
    BatchMembership,
    MembershipStatus,
    MockAttemptStatus,
    MockTestAttempt,
    Organisation,
    ScheduledTest,
    ScheduledTestStatus,
    StudentProfile,
)
from app.shared.marks_at_risk import chapter_risk
from app.shared.readiness_band import readiness_band
from app.shared.timeutil import as_utc, utcnow

# A week where the student worked on fewer than this many days is worth naming.
CONSISTENT_DAYS = 4
# Below this the week's accuracy is noise and is not reported.
MIN_ATTEMPTS_FOR_WEEKLY_ACCURACY = 20

SAT_STATUSES = (MockAttemptStatus.submitted, MockAttemptStatus.evaluated)


async def week_activity(
    session: AsyncSession, student_id: uuid.UUID, *, days: int = 7, offset_weeks: int = 0
) -> dict:
    """Questions, accuracy, active days and minutes over a window.

    `offset_weeks` walks backwards so this week can be compared with last —
    the comparison is the only part a parent can act on, because a raw number
    means nothing without knowing whether it is going up.
    """
    end = utcnow() - timedelta(days=days * offset_weeks)
    start = end - timedelta(days=days)
    total, correct, seconds, active_days = (
        await session.execute(
            select(
                func.count(Attempt.id),
                func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                func.coalesce(func.sum(Attempt.time_taken_seconds), 0),
                func.count(func.distinct(func.date(Attempt.created_at))),
            ).where(
                Attempt.student_id == student_id,
                Attempt.created_at >= start,
                Attempt.created_at < end,
            )
        )
    ).one()

    total = int(total or 0)
    return {
        "questions": total,
        "correct": int(correct or 0),
        "accuracy": (
            round((correct or 0) / total, 4)
            if total >= MIN_ATTEMPTS_FOR_WEEKLY_ACCURACY
            else None
        ),
        "active_days": int(active_days or 0),
        "study_minutes": int(seconds or 0) // 60,
    }


async def upcoming_and_missed(session: AsyncSession, student_id: uuid.UUID) -> dict:
    """Scheduled tests ahead, and the ones that closed without a sitting.

    A missed test is the single most useful thing a parent can be told, because
    it is specific, recent, and something a conversation at home can actually
    fix — unlike "accuracy fell 4%".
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
            await session.execute(
                select(ScheduledTest, Organisation.name)
                .join(Organisation, Organisation.id == ScheduledTest.organisation_id)
                .where(
                    ScheduledTest.status == ScheduledTestStatus.published,
                    or_(
                        ScheduledTest.batch_id.in_(my_batches),
                        ScheduledTest.batch_id.is_(None)
                        & ScheduledTest.organisation_id.in_(my_orgs),
                    ),
                )
                .order_by(ScheduledTest.opens_at)
            )
        ).all()
    )
    sat = {
        row.scheduled_test_id
        for row in (
            await session.execute(
                select(MockTestAttempt).where(
                    MockTestAttempt.student_id == student_id,
                    MockTestAttempt.scheduled_test_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    }

    now = utcnow()
    upcoming, missed = [], []
    for test, org_name in tests:
        opens, closes = as_utc(test.opens_at), as_utc(test.closes_at)
        entry = {
            "id": str(test.id),
            "title": test.title,
            "institute": org_name,
            "opens_at": opens,
            "closes_at": closes,
        }
        if closes < now:
            if test.id not in sat:
                missed.append(entry)
        else:
            entry["sat"] = test.id in sat
            upcoming.append(entry)

    # Only recent misses. A test skipped in March is not a conversation to have
    # in July, and a growing list of old failures is discouraging rather than
    # useful.
    cutoff = now - timedelta(days=30)
    missed = [m for m in missed if m["closes_at"] >= cutoff]
    return {"upcoming": upcoming[:5], "missed": missed[:5]}


async def scheduled_results(session: AsyncSession, student_id: uuid.UUID) -> list[dict]:
    """Scores in institute tests, oldest first — the trend line a parent reads."""
    rows = (
        await session.execute(
            select(
                ScheduledTest.title,
                ScheduledTest.opens_at,
                MockTestAttempt.score,
                MockTestAttempt.accuracy_pct,
            )
            .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
            .where(
                MockTestAttempt.student_id == student_id,
                MockTestAttempt.status.in_(SAT_STATUSES),
            )
            .order_by(ScheduledTest.opens_at)
        )
    ).all()
    return [
        {
            "title": title,
            "taken_on": opens_at,
            "score": int(score) if score is not None else None,
            "accuracy": float(acc) if acc is not None else None,
        }
        for title, opens_at, score, acc in rows
    ]


def _trend(this_week: dict, last_week: dict) -> str | None:
    """One word for the direction, or nothing when there is nothing to compare."""
    if this_week["accuracy"] is None or last_week["accuracy"] is None:
        return None
    delta = this_week["accuracy"] - last_week["accuracy"]
    if delta > 0.03:
        return "improving"
    if delta < -0.03:
        return "slipping"
    return "steady"


def compose_summary(
    name: str,
    this_week: dict,
    last_week: dict,
    trend: str | None,
    missed: list[dict],
    band: dict | None,
) -> list[str]:
    """The weekly note, as a list of plain sentences.

    Templated from observed facts rather than generated. A paragraph about
    someone's child is exactly where a fluent invention does damage, and there
    is nothing here that needs a model to say it.

    Ordered so the actionable thing comes first: a missed test is something a
    parent can do something about tonight; an accuracy trend is not.
    """
    lines: list[str] = []

    if missed:
        titles = ", ".join(m["title"] for m in missed[:2])
        lines.append(
            f"{name} missed {len(missed)} scheduled test"
            f"{'s' if len(missed) > 1 else ''} recently ({titles}). "
            "These are the ones their institute set for the whole batch."
        )

    if this_week["questions"] == 0:
        lines.append(f"{name} did not practise at all this week.")
        return lines

    lines.append(
        f"{name} answered {this_week['questions']} questions across "
        f"{this_week['active_days']} day{'s' if this_week['active_days'] != 1 else ''}, "
        f"about {this_week['study_minutes']} minutes of focused practice."
    )

    if this_week["active_days"] < CONSISTENT_DAYS:
        lines.append(
            "Fewer days than a steady week. Consistency matters more than long "
            "sessions at this stage."
        )

    if trend == "improving":
        lines.append("Accuracy is up on last week.")
    elif trend == "slipping":
        lines.append(
            "Accuracy is down on last week. One week is not a pattern — worth "
            "watching rather than worrying about."
        )
    elif trend == "steady":
        lines.append("Accuracy is holding steady.")

    if band:
        lines.append(
            f"On current evidence they are tracking around {band['low']}–{band['high']} "
            f"out of {band['out_of']} in Biology. This is a range, not a prediction: "
            "NEET 2027 is normalised across many shifts, so nobody can convert "
            "practice into a final score."
        )
    else:
        lines.append(
            "Not enough practice yet to estimate a score range. A full-length "
            "paper would give the clearest picture."
        )
    return lines


async def child_report(session: AsyncSession, student: StudentProfile) -> dict:
    """Everything the parent view needs, in one round of queries."""
    this_week = await week_activity(session, student.id)
    last_week = await week_activity(session, student.id, offset_weeks=1)
    trend = _trend(this_week, last_week)
    schedule = await upcoming_and_missed(session, student.id)
    band = await readiness_band(session, student.id)
    band_dict = (
        {
            "low": band.low,
            "high": band.high,
            "out_of": band.out_of,
            "attempts": band.attempts,
            "narrows_at": band.narrows_at,
            "basis": band.basis,
        }
        if band
        else None
    )
    weak = await chapter_risk(session, student.id)

    return {
        "student_id": str(student.id),
        "full_name": student.full_name,
        "this_week": this_week,
        "last_week": last_week,
        "trend": trend,
        "current_streak_days": student.current_streak_days,
        "days_to_exam": (
            (student.exam_date - date.today()).days if student.exam_date else None
        ),
        "readiness_band": band_dict,
        # Named in the parent's language: these are topics to ask about, not a
        # scoreboard. Capped at four because a list of twelve is a wall.
        "topics_to_ask_about": [
            {"title": c["title"], "marks_at_risk": c["marks_at_risk"]} for c in weak[:4]
        ],
        "upcoming_tests": schedule["upcoming"],
        "missed_tests": schedule["missed"],
        "results": await scheduled_results(session, student.id),
        "summary": compose_summary(
            student.full_name.split()[0],
            this_week,
            last_week,
            trend,
            schedule["missed"],
            band_dict,
        ),
    }
