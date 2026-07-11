"""Seed realistic demo students so the dashboards, streaks, analytics and the
error notebook look alive out of the box.

Unlike a normal API-driven seed, this backdates activity across the last few
weeks so the weekly report card, streak and mastery heatmap have real history.
It writes through the ORM + the shared learning-model spine, so mastery,
retention and error profiles are computed exactly as they would be in real use.

Idempotent: re-running deletes and recreates the demo students (identified by
their @demo.aarambh.app emails); it never touches real accounts.

Run (after the content seed):
    cd backend
    export PYTHONPATH=.
    # SQLite dev tier:
    DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./aarambh.db python -m scripts.seed_demo
    # Postgres (uses the POSTGRES_* env / .env):
    python -m scripts.seed_demo

All demo logins use the password:  Password123
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.database import Database
from app.core.security import hash_password
from app.db.models import (
    AccountStatus,
    AppUser,
    Attempt,
    Evaluation,
    MessageRole,
    MockAttemptStatus,
    MockTest,
    MockTestAttempt,
    PlanTier,
    PracticeSession,
    Question,
    QuestionBookmark,
    SessionMode,
    SessionStatus,
    StudentProfile,
    TutorConversation,
    TutorMessage,
    UserRole,
)
from app.shared.learning_model import LearningModelService

DEMO_DOMAIN = "demo.aarambh.app"
PASSWORD = "Password123"
DAYS = 21  # history window


@dataclass
class Archetype:
    handle: str
    full_name: str
    tier: PlanTier
    target: int
    accuracy: float          # base probability of a correct answer
    daily_min: int           # questions/day floor
    daily_max: int           # questions/day ceiling
    active_prob: float       # chance a given past day has any activity
    streak: int
    longest: int
    is_dropper: bool = False


ARCHETYPES = [
    Archetype("aditi", "Aditi Sharma", PlanTier.plus, 330, 0.86, 25, 45, 0.95, 12, 21),
    Archetype("rohan", "Rohan Verma", PlanTier.free, 300, 0.70, 12, 28, 0.75, 4, 9),
    Archetype("sneha", "Sneha Iyer", PlanTier.free, 320, 0.52, 8, 20, 0.6, 1, 5),
    Archetype(
        "vikram", "Vikram Nair", PlanTier.plus, 340, 0.78, 20, 40, 0.9, 8, 15, is_dropper=True
    ),
    Archetype("meera", "Meera Joshi", PlanTier.free, 300, 0.64, 4, 12, 0.35, 0, 3),
]


def _dt(day_offset: int, jitter_minutes: int = 0) -> datetime:
    """A timestamp `day_offset` days ago (0 = today) in the evening, with jitter."""
    d = date.today() - timedelta(days=day_offset)
    base = datetime.combine(d, time(19, 0), tzinfo=timezone.utc)
    return base + timedelta(minutes=jitter_minutes)


async def _wipe_existing(session) -> None:
    rows = (
        await session.execute(
            select(AppUser).where(AppUser.email.like(f"%@{DEMO_DOMAIN}"))
        )
    ).scalars().all()
    for user in rows:
        # ON DELETE CASCADE handles profile/attempts/mastery/etc.
        await session.delete(user)
    await session.flush()


async def _load_questions(session) -> list[Question]:
    return (
        (
            await session.execute(
                select(Question)
                .where(Question.status == "approved")
                .options(selectinload(Question.options))
            )
        )
        .scalars()
        .all()
    )


async def _mock_for_demo(session) -> MockTest | None:
    return (
        await session.execute(select(MockTest).limit(1))
    ).scalar_one_or_none()


async def _seed_student(
    session, arc: Archetype, questions: list[Question], mock: MockTest | None
) -> str:
    email = f"{arc.handle}@{DEMO_DOMAIN}"
    user = AppUser(
        email=email,
        password_hash=hash_password(PASSWORD),
        role=UserRole.student,
        status=AccountStatus.active,
        tier=arc.tier,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    await session.flush()

    profile = StudentProfile(
        user_id=user.id,
        full_name=arc.full_name,
        grade=12,
        is_dropper=arc.is_dropper,
        target_score=arc.target,
        exam_date=date.today() + timedelta(days=168),
        daily_hours_target=4 if arc.tier == PlanTier.plus else 2,
        preferred_study_time="evening",
        onboarding_completed=True,
        current_streak_days=arc.streak,
        longest_streak_days=arc.longest,
        last_active_date=date.today() if arc.streak else date.today() - timedelta(days=2),
    )
    session.add(profile)
    await session.flush()

    model = LearningModelService(session)
    rng = random.Random(arc.handle)  # deterministic per student

    # --- backdated daily practice -------------------------------------------
    for day in range(DAYS, -1, -1):
        if rng.random() > arc.active_prob:
            continue  # a rest day
        n = rng.randint(arc.daily_min, arc.daily_max)
        picks = rng.sample(questions, min(n, len(questions)))

        practice = PracticeSession(
            student_id=profile.id,
            mode=SessionMode.adaptive,
            status=SessionStatus.completed,
            question_count=len(picks),
        )
        session.add(practice)
        await session.flush()
        practice.started_at = _dt(day, 0)
        practice.completed_at = _dt(day, len(picks))

        correct_count = 0
        for i, q in enumerate(picks):
            is_correct = rng.random() < arc.accuracy
            correct = next((o for o in q.options if o.is_correct), None)
            wrong = [o for o in q.options if not o.is_correct]
            chosen = correct if is_correct else (rng.choice(wrong) if wrong else None)
            t = rng.randint(18, 90)
            too_fast = t < 20
            if is_correct:
                correct_count += 1
                error_category = None
                is_guess = False
            elif chosen is not None and chosen.misconception_id is not None:
                error_category, is_guess = "misconception", False
            elif too_fast:
                error_category, is_guess = "guess", True
            else:
                error_category, is_guess = "knowledge_gap", False

            attempt = Attempt(
                student_id=profile.id,
                question_id=q.id,
                practice_session_id=practice.id,
                selected_option_id=chosen.id if chosen else None,
                is_correct=is_correct,
                time_taken_seconds=t,
            )
            session.add(attempt)
            await session.flush()
            attempt.created_at = _dt(day, i)  # backdate for weekly/streak history

            session.add(
                Evaluation(
                    attempt_id=attempt.id,
                    is_correct=is_correct,
                    error_category=error_category,
                    is_likely_guess=is_guess,
                    confidence_estimate=0.9 if not is_guess else 0.6,
                    feedback_text="Correct!" if is_correct else "Review this concept.",
                )
            )
            if is_correct:
                q.times_correct += 1
            q.times_served += 1

            # Update the mastery/retention/error spine (date-insensitive).
            await model.record_attempt(
                student_id=profile.id,
                concept_id=q.concept_id,
                is_correct=is_correct,
                difficulty=q.difficulty.value,
                time_taken_seconds=t,
                is_likely_guess=is_guess,
                error_category=error_category,
            )
        practice.correct_count = correct_count
    await session.flush()

    # --- guarantee a few open notebook mistakes (latest attempt wrong today) --
    notebook_targets = [q for q in questions if len(q.options) > 1][:4]
    for i, q in enumerate(notebook_targets):
        wrong = [o for o in q.options if not o.is_correct]
        attempt = Attempt(
            student_id=profile.id,
            question_id=q.id,
            selected_option_id=wrong[0].id if wrong else None,
            is_correct=False,
            time_taken_seconds=rng.randint(20, 60),
        )
        session.add(attempt)
        await session.flush()
        attempt.created_at = _dt(0, 100 + i)  # latest = today, so it stays "open"
        session.add(
            Evaluation(
                attempt_id=attempt.id,
                is_correct=False,
                error_category="misconception" if i % 2 == 0 else "knowledge_gap",
                is_likely_guess=False,
                confidence_estimate=0.8,
                feedback_text="Not quite — revisit this.",
            )
        )
    # bookmark a couple
    for q in notebook_targets[:2]:
        session.add(QuestionBookmark(student_id=profile.id, question_id=q.id))

    # --- a backdated mock attempt or two ------------------------------------
    if mock is not None:
        for m_day in (10, 3):
            correct = int(mock.total_questions * (arc.accuracy - 0.05))
            incorrect = int(mock.total_questions * 0.18)
            score = correct * 4 - incorrect
            attempt = MockTestAttempt(
                mock_test_id=mock.id,
                student_id=profile.id,
                status=MockAttemptStatus.evaluated,
                score=max(0, score),
                accuracy_pct=round(100 * correct / max(1, correct + incorrect), 2),
                time_used_seconds=mock.duration_minutes * 60 - 300,
                subject_breakdown={
                    "biology": {
                        "correct": correct,
                        "incorrect": incorrect,
                        "unattempted": 0,
                        "score": max(0, score),
                    }
                },
            )
            session.add(attempt)
            await session.flush()
            attempt.started_at = _dt(m_day, 0)
            attempt.submitted_at = _dt(m_day, mock.duration_minutes)

    # --- a tutor conversation ------------------------------------------------
    convo = TutorConversation(student_id=profile.id, title="Cell membrane doubt")
    session.add(convo)
    await session.flush()
    convo.created_at = _dt(2, 0)
    session.add_all(
        [
            TutorMessage(
                conversation_id=convo.id,
                role=MessageRole.student,
                content="Explain the fluid mosaic model of the cell membrane",
            ),
            TutorMessage(
                conversation_id=convo.id,
                role=MessageRole.tutor,
                content=(
                    "The fluid mosaic model (Singer & Nicolson, 1972) describes the plasma "
                    "membrane as a two-dimensional fluid of phospholipids and proteins. The "
                    "bilayer forms the framework; integral and peripheral proteins sit in it "
                    "like a mosaic, and lateral movement gives the membrane its fluidity."
                ),
                citations=[{"title": "NCERT XI · Cell: The Unit of Life"}],
            ),
        ]
    )

    await session.flush()
    return email


async def seed_demo() -> None:
    settings = get_settings()
    db = Database(settings)
    async with db.session() as session:
        questions = await _load_questions(session)
        if not questions:
            raise SystemExit(
                "No approved questions found. Run the content seed first:\n"
                "  python -m app.db.seed"
            )
        mock = await _mock_for_demo(session)

        await _wipe_existing(session)
        emails = []
        for arc in ARCHETYPES:
            emails.append(await _seed_student(session, arc, questions, mock))
        await session.commit()

        # quick summary
        total_students = (
            await session.execute(
                select(func.count(StudentProfile.id))
            )
        ).scalar_one()

    print("\n✅ Demo data seeded.\n")
    print(f"   {len(emails)} demo students created (of {total_students} total profiles).")
    print(f"   Password for all: {PASSWORD}\n")
    for arc, email in zip(ARCHETYPES, emails, strict=False):
        print(f"   • {arc.full_name:<16} {email:<28} tier={arc.tier.value} streak={arc.streak}")
    print()
    await db.dispose()


if __name__ == "__main__":
    asyncio.run(seed_demo())
