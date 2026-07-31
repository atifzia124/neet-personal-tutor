"""Three student screens that needed a server: leaderboard, weak areas, solutions.

  GET /leaderboard                        where I stand in my batch
  GET /weak-areas                         what to fix, ranked by marks
  GET /exam/attempts/{id}/solutions       the paper, question by question

The leaderboard is the one with a real design decision in it. A rank is the most
motivating number in the product for the top third and the most corrosive for
the bottom third, so:

* it is **withheld under five students**, like every other rank in the app;
* it shows a **band and a neighbourhood**, not a full ordered list of names —
  a student needs to know whether they are moving, not who exactly is above
  them;
* it is **per batch**, never global. A global leaderboard across every institute
  would rank a first-year against a dropper and tell neither of them anything.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models import (
    AttemptAnswerState,
    Batch,
    BatchMembership,
    MembershipStatus,
    MockTestAttempt,
    Question,
    QuestionOption,
    ScheduledTest,
    StudentProfile,
)
from app.shared.cohort_thresholds import MIN_STUDENTS_FOR_BATCH_STAT, SAT_STATUSES
from app.shared.deps import CurrentUser, get_current_student, get_session
from app.shared.marks_at_risk import chapter_risk

router = APIRouter(tags=["student-insight"])

# How many places either side of the student to name. Enough to see movement,
# not enough to turn into a public ranking of the whole class.
NEIGHBOURS = 2


# --------------------------------------------------------------- leaderboard
class LeaderboardRow(BaseModel):
    rank: int
    name: str
    average_score: float
    is_me: bool


class LeaderboardOut(BaseModel):
    batch_name: str | None
    students: int
    withheld: bool
    reason: str | None
    my_rank: int | None
    my_average: float | None
    top: list[LeaderboardRow]
    around_me: list[LeaderboardRow]


@router.get("/leaderboard", response_model=LeaderboardOut)
async def leaderboard(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> LeaderboardOut:
    """Where the student stands among the people sitting the same papers.

    Only their own institute's batch, only on scheduled tests everyone sat.
    Comparing self-serve papers would rank the student who practised hardest
    against the one who picked easy chapters, which is worse than no ranking.
    """
    assert principal.student_profile is not None
    student_id = principal.student_profile.id

    membership = (
        await session.execute(
            select(Batch)
            .join(BatchMembership, BatchMembership.batch_id == Batch.id)
            .where(
                BatchMembership.student_id == student_id,
                BatchMembership.status == MembershipStatus.active,
                Batch.deleted_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    if membership is None:
        return LeaderboardOut(
            batch_name=None,
            students=0,
            withheld=True,
            reason="You are not in an institute batch yet.",
            my_rank=None,
            my_average=None,
            top=[],
            around_me=[],
        )

    size = int(
        await session.scalar(
            select(func.count()).select_from(
                select(BatchMembership.student_id)
                .where(
                    BatchMembership.batch_id == membership.id,
                    BatchMembership.status == MembershipStatus.active,
                )
                .subquery()
            )
        )
        or 0
    )
    if size < MIN_STUDENTS_FOR_BATCH_STAT:
        return LeaderboardOut(
            batch_name=membership.name,
            students=size,
            withheld=True,
            reason=(
                f"A rank needs at least {MIN_STUDENTS_FOR_BATCH_STAT} students to mean "
                "anything. Yours has "
                f"{size}."
            ),
            my_rank=None,
            my_average=None,
            top=[],
            around_me=[],
        )

    rows = (
        await session.execute(
            select(
                StudentProfile.id,
                StudentProfile.full_name,
                func.avg(MockTestAttempt.score),
            )
            .join(MockTestAttempt, MockTestAttempt.student_id == StudentProfile.id)
            .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
            .where(
                ScheduledTest.batch_id == membership.id,
                MockTestAttempt.status.in_(SAT_STATUSES),
                MockTestAttempt.score.isnot(None),
            )
            .group_by(StudentProfile.id, StudentProfile.full_name)
        )
    ).all()

    if not rows:
        return LeaderboardOut(
            batch_name=membership.name,
            students=size,
            withheld=True,
            reason="Nobody in your batch has sat a scheduled test yet.",
            my_rank=None,
            my_average=None,
            top=[],
            around_me=[],
        )

    ordered = sorted(rows, key=lambda r: float(r[2] or 0), reverse=True)
    table = [
        LeaderboardRow(
            rank=i + 1,
            # Everyone except the student is anonymised. A batch leaderboard
            # naming who came 38th is a thing a child is shown by a classmate,
            # and the motivation it buys the top is not worth it.
            name="You" if sid == student_id else f"Student {i + 1}",
            average_score=round(float(avg or 0), 1),
            is_me=sid == student_id,
        )
        for i, (sid, _name, avg) in enumerate(ordered)
    ]

    mine = next((r for r in table if r.is_me), None)
    around: list[LeaderboardRow] = []
    if mine is not None:
        lo = max(0, mine.rank - 1 - NEIGHBOURS)
        around = table[lo : mine.rank + NEIGHBOURS]

    return LeaderboardOut(
        batch_name=membership.name,
        students=size,
        withheld=False,
        reason=None,
        my_rank=mine.rank if mine else None,
        my_average=mine.average_score if mine else None,
        top=table[:3],
        around_me=around,
    )


# ---------------------------------------------------------------- weak areas
class WeakAreasOut(BaseModel):
    chapters: list[dict]
    total_marks_at_risk: int


@router.get("/weak-areas", response_model=WeakAreasOut)
async def weak_areas(
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> WeakAreasOut:
    """What to fix, ordered by what fixing it is worth.

    Not by accuracy. A chapter worth 4 marks at 40% and one worth 20 marks at
    60% are not the same problem, and an accuracy-ranked list sends a student to
    the wrong one every time.
    """
    assert principal.student_profile is not None
    rows = await chapter_risk(session, principal.student_profile.id)
    return WeakAreasOut(
        chapters=rows,
        total_marks_at_risk=int(sum(r.get("marks_at_risk") or 0 for r in rows)),
    )


# ----------------------------------------------------------------- solutions
class SolutionOption(BaseModel):
    label: str
    text: str
    is_correct: bool
    chose_it: bool
    rationale: str | None


class SolutionQuestion(BaseModel):
    display_order: int
    stem: str
    options: list[SolutionOption]
    explanation: str | None
    chapter_title: str | None
    outcome: str  # "correct" | "wrong" | "skipped"
    seconds: int | None
    changed: bool


class SolutionsOut(BaseModel):
    attempt_id: uuid.UUID
    title: str | None
    correct: int
    wrong: int
    skipped: int
    questions: list[SolutionQuestion]


@router.get("/exam/attempts/{attempt_id}/solutions", response_model=SolutionsOut)
async def solutions(
    attempt_id: uuid.UUID,
    principal: CurrentUser = Depends(get_current_student),
    session: AsyncSession = Depends(get_session),
) -> SolutionsOut:
    """The paper back, question by question, after it has been submitted.

    **Only after submitting.** An in-progress attempt returns 404 for the same
    reason the tutor is switched off during an exam: an answer key reachable
    mid-paper makes every score the institute holds meaningless.

    Each option carries its rationale where the bank has one, because "B is
    correct" teaches nothing about why the student chose C. The per-distractor
    reasons are the difference between a mark sheet and a lesson.
    """
    assert principal.student_profile is not None
    attempt = await session.get(MockTestAttempt, attempt_id)
    # NotFound rather than Forbidden on both checks — a 403 on someone else's
    # attempt confirms it exists.
    if attempt is None or attempt.student_id != principal.student_profile.id:
        raise NotFoundError("Attempt not found", code="attempt_not_found")
    if attempt.status not in SAT_STATUSES:
        raise NotFoundError(
            "Solutions unlock when you submit.", code="attempt_not_submitted"
        )

    states = list(
        (
            await session.execute(
                select(AttemptAnswerState)
                .where(AttemptAnswerState.mock_attempt_id == attempt_id)
                .order_by(AttemptAnswerState.display_order)
            )
        )
        .scalars()
        .all()
    )
    if not states:
        return SolutionsOut(
            attempt_id=attempt_id, title=None, correct=0, wrong=0, skipped=0, questions=[]
        )

    questions = {
        q.id: q
        for q in (
            await session.execute(
                select(Question).where(Question.id.in_([s.question_id for s in states]))
            )
        )
        .scalars()
        .all()
    }
    options: dict[uuid.UUID, list[QuestionOption]] = {}
    for option in (
        (
            await session.execute(
                select(QuestionOption)
                .where(QuestionOption.question_id.in_(list(questions)))
                .order_by(QuestionOption.display_order)
            )
        )
        .scalars()
        .all()
    ):
        options.setdefault(option.question_id, []).append(option)

    out: list[SolutionQuestion] = []
    tally = {"correct": 0, "wrong": 0, "skipped": 0}
    for state in states:
        question = questions.get(state.question_id)
        if question is None:
            continue
        opts = options.get(question.id, [])
        chosen = state.selected_option_id
        correct_option = next((o for o in opts if o.is_correct), None)

        if chosen is None:
            outcome = "skipped"
        elif correct_option is not None and chosen == correct_option.id:
            outcome = "correct"
        else:
            outcome = "wrong"
        tally[outcome] += 1

        out.append(
            SolutionQuestion(
                display_order=state.display_order,
                stem=question.stem,
                options=[
                    SolutionOption(
                        label=o.label,
                        text=o.text,
                        is_correct=o.is_correct,
                        chose_it=chosen == o.id,
                        rationale=o.rationale,
                    )
                    for o in opts
                ],
                explanation=question.correct_explanation or None,
                chapter_title=None,
                outcome=outcome,
                seconds=round(state.total_ms / 1000) if state.total_ms else None,
                # A changed answer is the most instructive thing in a report:
                # the student knew enough to doubt themselves.
                changed=state.change_count > 0,
            )
        )

    return SolutionsOut(
        attempt_id=attempt_id,
        title=None,
        correct=tally["correct"],
        wrong=tally["wrong"],
        skipped=tally["skipped"],
        questions=out,
    )
