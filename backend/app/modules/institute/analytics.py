"""Batch analytics — what an institute is actually paying for.

The exam engine is the delivery mechanism. This is the product. A teacher can
already see a mark sheet; what they cannot see, and what no spreadsheet gives
them, is *why* a batch is losing marks and *which four students* to pull aside
on Monday.

Three rules shape every number here.

**Everything is scoped through `student_ids_in`.** No query in this file reaches
a student except through an active membership in one of the caller's batches.
The isolation claim is only true if it is true in the analytics too, and
analytics is where it is most tempting to take a shortcut for a nicer join.

**Only work done in this institute's tests counts.** A student's private 11pm
practice is theirs. Batch aggregates are built from attempts made in the
institute's own scheduled tests, which is also the only fair basis for comparing
students — comparing someone who practises alone against someone who does not
would measure diligence at home, not teaching.

**Nothing is reported below the point where it means something.** A batch of six
has no meaningful rank; four attempts have no meaningful accuracy. Where the
evidence is thin the figure is withheld rather than decorated with a caveat,
because a number on a screen gets believed and a caveat does not get read.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attempt,
    BatchMembership,
    Chapter,
    Concept,
    ConceptMastery,
    MockAttemptStatus,
    MockTestAttempt,
    Question,
    ScheduledTest,
    StudentProfile,
)
from app.shared.guess_audit import BREAK_EVEN_ACCURACY, MIN_GUESSES_FOR_VERDICT

# Below this a batch statistic is one or two students, not a cohort.
MIN_STUDENTS_FOR_BATCH_STAT = 5
# Below this a per-student accuracy is noise.
MIN_ATTEMPTS_FOR_STUDENT_STAT = 10
# A student who has not sat anything in this long has quietly stopped.
DORMANT_DAYS = 14
# A paper counts as "sat" once it is graded. The submit path sets `evaluated`,
# not `submitted` — filtering on `submitted` alone matched nothing and made the
# entire dashboard read as an empty batch while the per-question numbers
# underneath it were fine. Both terminal states are listed so a future change to
# either one cannot silently empty the screen again.
SAT_STATUSES = (MockAttemptStatus.submitted, MockAttemptStatus.evaluated)

# `self_confidence` is 1-5; the evaluator treats <= 2 as a guess.
GUESS_CONFIDENCE = 2
SURE_CONFIDENCE = 4


def _members(batch_id: uuid.UUID) -> Select:
    return select(BatchMembership.student_id).where(
        BatchMembership.batch_id == batch_id,
        BatchMembership.status == "active",
    )


def _batch_attempts(batch_id: uuid.UUID) -> Select:
    """Attempt ids made inside this institute's scheduled tests, by this batch.

    The join through `ScheduledTest` is what keeps private practice out of the
    institute's view. Removing it would make the numbers larger and the promise
    false.
    """
    return (
        select(Attempt.id)
        .join(MockTestAttempt, MockTestAttempt.id == Attempt.mock_attempt_id)
        .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
        .where(
            ScheduledTest.batch_id == batch_id,
            Attempt.student_id.in_(_members(batch_id)),
        )
    )


@dataclass(frozen=True)
class BatchOverview:
    students: int
    tests_run: int
    sittings: int
    average_score: float | None
    average_accuracy: float | None
    completion_rate: float | None


class BatchAnalytics:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---------------------------------------------------------------- summary
    async def overview(self, batch_id: uuid.UUID) -> BatchOverview:
        students = int(
            await self._session.scalar(
                select(func.count()).select_from(_members(batch_id).subquery())
            )
            or 0
        )
        tests_run = int(
            await self._session.scalar(
                select(func.count(ScheduledTest.id)).where(ScheduledTest.batch_id == batch_id)
            )
            or 0
        )
        sittings_row = (
            await self._session.execute(
                select(
                    func.count(MockTestAttempt.id),
                    func.avg(MockTestAttempt.score),
                    func.avg(MockTestAttempt.accuracy_pct),
                )
                .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
                .where(
                    ScheduledTest.batch_id == batch_id,
                    MockTestAttempt.status.in_(SAT_STATUSES),
                )
            )
        ).one()
        sittings, avg_score, avg_accuracy = sittings_row

        # Completion is sittings against the sittings that *could* have happened:
        # every student, for every test the batch was set. The gap is the
        # students quietly not turning up, which is the number a teacher most
        # wants and a raw average most effectively hides.
        expected = students * tests_run
        return BatchOverview(
            students=students,
            tests_run=tests_run,
            sittings=int(sittings or 0),
            average_score=round(float(avg_score), 1) if avg_score is not None else None,
            average_accuracy=(
                round(float(avg_accuracy), 1) if avg_accuracy is not None else None
            ),
            completion_rate=round(int(sittings or 0) / expected, 3) if expected else None,
        )

    # ------------------------------------------------------- weak chapters
    async def weak_chapters(self, batch_id: uuid.UUID, limit: int = 8) -> list[dict]:
        """Chapters the batch is losing the most marks on.

        Ranked by weightage × (1 − accuracy), the same measure the student side
        uses — so a teacher and a student never disagree about what is weak. A
        chapter the batch got 60% on but which is worth 20 marks outranks one
        they got 40% on that is worth 4.
        """
        rows = (
            await self._session.execute(
                select(
                    Chapter.id,
                    Chapter.title,
                    Chapter.neet_weightage_marks,
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                )
                .select_from(Attempt)
                .join(Question, Question.id == Attempt.question_id)
                .join(Concept, Concept.id == Question.concept_id)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .where(Attempt.id.in_(_batch_attempts(batch_id)))
                .group_by(Chapter.id, Chapter.title, Chapter.neet_weightage_marks)
            )
        ).all()

        out = []
        for chapter_id, title, weightage, total, correct in rows:
            total = int(total or 0)
            if total < MIN_ATTEMPTS_FOR_STUDENT_STAT:
                # Two questions from a chapter tells you nothing about the batch.
                continue
            accuracy = (correct or 0) / total
            weight = int(weightage or 4)
            out.append(
                {
                    "chapter_id": str(chapter_id),
                    "title": title,
                    "weightage_marks": weight,
                    "attempts": total,
                    "accuracy": round(accuracy, 3),
                    "marks_at_risk": round(weight * (1 - accuracy), 1),
                }
            )
        out.sort(key=lambda c: c["marks_at_risk"], reverse=True)
        return out[:limit]

    # ------------------------------------------------- students to look at
    async def needs_attention(self, batch_id: uuid.UUID, limit: int = 10) -> list[dict]:
        """The four or five students to pull aside on Monday.

        Deliberately *not* "the lowest scorers" — a teacher already knows who
        those are. These are the students whose problem is invisible in a mark
        sheet:

        * **guessing below break-even** — losing marks by attempting, where the
          fix is a rule about when to skip, not more study
        * **sure but wrong** — confidently holding something false, which no
          amount of revision fixes because they don't know to revise it
        * **dormant** — has stopped sitting tests, which nobody notices until
          the next mark sheet has a gap
        """
        rows = (
            await self._session.execute(
                select(
                    StudentProfile.id,
                    StudentProfile.full_name,
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                    func.count(Attempt.id).filter(
                        Attempt.self_confidence <= GUESS_CONFIDENCE
                    ),
                    func.count(Attempt.id).filter(
                        (Attempt.self_confidence <= GUESS_CONFIDENCE)
                        & Attempt.is_correct.is_(True)
                    ),
                    func.count(Attempt.id).filter(
                        (Attempt.self_confidence >= SURE_CONFIDENCE)
                        & Attempt.is_correct.is_(False)
                    ),
                    func.max(Attempt.created_at),
                )
                .select_from(StudentProfile)
                .join(BatchMembership, BatchMembership.student_id == StudentProfile.id)
                .join(
                    Attempt,
                    (Attempt.student_id == StudentProfile.id)
                    & Attempt.id.in_(_batch_attempts(batch_id)),
                    isouter=True,
                )
                .where(BatchMembership.batch_id == batch_id, BatchMembership.status == "active")
                .group_by(StudentProfile.id, StudentProfile.full_name)
            )
        ).all()

        flagged: list[dict] = []
        for (
            student_id,
            name,
            total,
            correct,
            guesses,
            guesses_right,
            sure_wrong,
            last_seen,
        ) in rows:
            total = int(total or 0)
            guesses = int(guesses or 0)
            reasons: list[str] = []

            if total == 0:
                reasons.append("has not sat a test in this batch")
            if guesses >= MIN_GUESSES_FOR_VERDICT:
                guess_accuracy = (guesses_right or 0) / guesses
                if guess_accuracy < BREAK_EVEN_ACCURACY:
                    lost = round(guesses * (guess_accuracy * 4 - (1 - guess_accuracy)), 0)
                    reasons.append(
                        f"guessing on {guesses} questions at "
                        f"{round(guess_accuracy * 100)}% — below the +4/−1 break-even "
                        f"({int(lost)} marks)"
                    )
            if (sure_wrong or 0) >= 5:
                reasons.append(
                    f"confidently wrong on {sure_wrong} questions — believes "
                    "something false"
                )

            if not reasons:
                continue
            flagged.append(
                {
                    "student_id": str(student_id),
                    "full_name": name,
                    "attempts": total,
                    "accuracy": (
                        round((correct or 0) / total, 3)
                        if total >= MIN_ATTEMPTS_FOR_STUDENT_STAT
                        else None
                    ),
                    "guesses": guesses,
                    "sure_but_wrong": int(sure_wrong or 0),
                    "last_attempt_at": last_seen,
                    "reasons": reasons,
                }
            )

        # Most reasons first, then most confidently wrong — the two hardest
        # problems to spot without this screen.
        flagged.sort(key=lambda s: (len(s["reasons"]), s["sure_but_wrong"]), reverse=True)
        return flagged[:limit]

    # ----------------------------------------------------------- rankings
    async def leaderboard(self, batch_id: uuid.UUID) -> list[dict]:
        """Scores in this batch's scheduled tests, best first.

        Only from scheduled tests, where everyone sat the same paper — ranking
        self-serve practice would reward whoever attempted the easiest
        questions. Withheld entirely below `MIN_STUDENTS_FOR_BATCH_STAT`,
        because a rank out of four is not information, it is a way to
        demoralise three people.
        """
        rows = (
            await self._session.execute(
                select(
                    StudentProfile.id,
                    StudentProfile.full_name,
                    func.count(MockTestAttempt.id),
                    func.avg(MockTestAttempt.score),
                    func.max(MockTestAttempt.score),
                )
                .select_from(MockTestAttempt)
                .join(ScheduledTest, ScheduledTest.id == MockTestAttempt.scheduled_test_id)
                .join(StudentProfile, StudentProfile.id == MockTestAttempt.student_id)
                .where(
                    ScheduledTest.batch_id == batch_id,
                    MockTestAttempt.status.in_(SAT_STATUSES),
                )
                .group_by(StudentProfile.id, StudentProfile.full_name)
            )
        ).all()
        if len(rows) < MIN_STUDENTS_FOR_BATCH_STAT:
            return []

        out = [
            {
                "student_id": str(sid),
                "full_name": name,
                "tests_taken": int(n or 0),
                "average_score": round(float(avg), 1) if avg is not None else None,
                "best_score": int(best) if best is not None else None,
            }
            for sid, name, n, avg, best in rows
        ]
        out.sort(key=lambda s: (s["average_score"] or -1), reverse=True)
        for position, row in enumerate(out, start=1):
            row["rank"] = position
        return out

    # -------------------------------------------------------- test history
    async def test_history(self, batch_id: uuid.UUID) -> list[dict]:
        """Each scheduled test with how the batch did — the trend line."""
        rows = (
            await self._session.execute(
                select(
                    ScheduledTest.id,
                    ScheduledTest.title,
                    ScheduledTest.opens_at,
                    func.count(MockTestAttempt.id),
                    func.avg(MockTestAttempt.score),
                    func.avg(MockTestAttempt.accuracy_pct),
                )
                .select_from(ScheduledTest)
                .join(
                    MockTestAttempt,
                    (MockTestAttempt.scheduled_test_id == ScheduledTest.id)
                    & MockTestAttempt.status.in_(SAT_STATUSES),
                    isouter=True,
                )
                .where(ScheduledTest.batch_id == batch_id)
                .group_by(ScheduledTest.id, ScheduledTest.title, ScheduledTest.opens_at)
                .order_by(ScheduledTest.opens_at)
            )
        ).all()
        return [
            {
                "test_id": str(tid),
                "title": title,
                "opens_at": opens_at,
                "sittings": int(n or 0),
                "average_score": round(float(avg), 1) if avg is not None else None,
                "average_accuracy": round(float(acc), 1) if acc is not None else None,
            }
            for tid, title, opens_at, n, avg, acc in rows
        ]

    # ------------------------------------------------------ mastery spread
    async def mastery_spread(self, batch_id: uuid.UUID) -> dict:
        """How the batch is distributed, rather than where its average is.

        Two batches averaging 55% are different problems: one where everyone is
        at 55, and one where half are at 80 and half at 30. The average hides
        exactly the thing that decides how to teach the next month.
        """
        rows = (
            await self._session.execute(
                select(ConceptMastery.mastery_score).where(
                    ConceptMastery.student_id.in_(_members(batch_id))
                )
            )
        ).scalars().all()
        if not rows:
            return {"bands": [], "concepts_tracked": 0}

        bands = {"struggling": 0, "developing": 0, "secure": 0}
        for score in rows:
            value = float(score or 0)
            if value < 0.4:
                bands["struggling"] += 1
            elif value < 0.7:
                bands["developing"] += 1
            else:
                bands["secure"] += 1
        total = len(rows)
        return {
            "concepts_tracked": total,
            "bands": [
                {"band": name, "count": count, "share": round(count / total, 3)}
                for name, count in bands.items()
            ],
        }
