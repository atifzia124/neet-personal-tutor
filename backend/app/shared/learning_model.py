"""The student learning model — shared write path (PRD §7.2: "the student model
is the product").

Every learning interaction funnels through here: attempts update per-concept
mastery, spaced-repetition schedules, and the study streak. Deterministic,
explainable math (Phase 2 ADR-7) — no LLM involvement.

Lives in `shared` because assessment, revision, tutor, and planner all write to
the same model and modules must not import each other.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConceptMastery, RevisionSchedule, StudentProfile

WEAK_THRESHOLD = 0.5
MIN_ATTEMPTS_FOR_WEAK_FLAG = 2

# Learning-rate per difficulty: harder questions move mastery more when correct,
# and hurt it less when wrong (getting a NEET-level question wrong is expected
# early; getting an easy one wrong is a strong negative signal).
_DIFFICULTY_GAIN = {"easy": 0.10, "medium": 0.15, "hard": 0.20, "neet_level": 0.25}
_DIFFICULTY_LOSS = {"easy": 0.20, "medium": 0.15, "hard": 0.10, "neet_level": 0.08}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class LearningModelService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ---------------------------------------------------------------- mastery
    async def get_or_create_mastery(
        self, student_id: uuid.UUID, concept_id: uuid.UUID
    ) -> ConceptMastery:
        result = await self._session.execute(
            select(ConceptMastery).where(
                ConceptMastery.student_id == student_id,
                ConceptMastery.concept_id == concept_id,
            )
        )
        mastery = result.scalar_one_or_none()
        if mastery is None:
            mastery = ConceptMastery(student_id=student_id, concept_id=concept_id)
            self._session.add(mastery)
            await self._session.flush()
        return mastery

    async def record_attempt(
        self,
        *,
        student_id: uuid.UUID,
        concept_id: uuid.UUID,
        is_correct: bool,
        difficulty: str,
        time_taken_seconds: int | None,
        is_likely_guess: bool = False,
        error_category: str | None = None,
        misconception_name: str | None = None,
        self_confidence: int | None = None,
    ) -> ConceptMastery:
        """Update mastery/accuracy/speed for one evaluated attempt, and aggregate
        the student's recurring errors per concept (07.1)."""
        m = await self.get_or_create_mastery(student_id, concept_id)

        m.total_attempts += 1
        if is_correct:
            m.correct_attempts += 1
        else:
            self._record_error(
                m,
                error_category=error_category,
                misconception_name=misconception_name,
                self_confidence=self_confidence,
            )

        current = float(m.mastery_score)
        if is_correct:
            gain = _DIFFICULTY_GAIN.get(difficulty, 0.15)
            if is_likely_guess:
                gain *= 0.3  # a lucky guess earns little credit (PRD §2.3)
            new_score = current + gain * (1.0 - current)
        else:
            loss = _DIFFICULTY_LOSS.get(difficulty, 0.15)
            new_score = current - loss * current
        m.mastery_score = round(min(1.0, max(0.0, new_score)), 4)

        m.accuracy = round(m.correct_attempts / m.total_attempts, 4)
        if time_taken_seconds is not None:
            prev = float(m.avg_time_seconds) if m.avg_time_seconds is not None else None
            m.avg_time_seconds = (
                round(time_taken_seconds, 2)
                if prev is None
                else round(0.7 * prev + 0.3 * time_taken_seconds, 2)
            )
        m.retention_score = m.mastery_score  # fresh practice = full retention
        m.confidence_score = round(
            float(m.mastery_score) * (0.5 + 0.5 * min(1.0, m.total_attempts / 10)), 4
        )
        m.last_practiced_at = _now()
        # Weak = enough evidence, low mastery, AND poor accuracy. A concept the
        # student answers correctly (even if mastery is still building) is not
        # "weak" — it just needs more reps to consolidate.
        m.is_weak = (
            m.total_attempts >= MIN_ATTEMPTS_FOR_WEAK_FLAG
            and float(m.mastery_score) < WEAK_THRESHOLD
            and (m.accuracy is None or float(m.accuracy) < 0.6)
        )
        await self._session.flush()

        await self._reschedule_revision(m)
        return m

    @staticmethod
    def _record_error(
        m: ConceptMastery,
        *,
        error_category: str | None,
        misconception_name: str | None,
        self_confidence: int | None,
    ) -> None:
        """Increment the per-concept error profile. Building proprietary
        intelligence like 'this student always confuses meiosis with mitosis'."""
        profile = dict(m.error_profile or {})
        by_cat = dict(profile.get("by_category") or {})
        by_mis = dict(profile.get("by_misconception") or {})

        if error_category:
            by_cat[error_category] = by_cat.get(error_category, 0) + 1
        if misconception_name:
            by_mis[misconception_name] = by_mis.get(misconception_name, 0) + 1
        # Confident-but-wrong is the most dangerous signal (a real misconception,
        # not a careless slip) — track it for prioritised remediation.
        confident_wrong = profile.get("confident_wrong", 0)
        if self_confidence is not None and self_confidence >= 4:
            confident_wrong += 1

        profile["by_category"] = by_cat
        profile["by_misconception"] = by_mis
        profile["confident_wrong"] = confident_wrong
        # Reassign (not mutate) so SQLAlchemy detects the JSON change.
        m.error_profile = profile

    # --------------------------------------------------------------- revision
    async def get_or_create_schedule(
        self, student_id: uuid.UUID, concept_id: uuid.UUID
    ) -> RevisionSchedule:
        result = await self._session.execute(
            select(RevisionSchedule).where(
                RevisionSchedule.student_id == student_id,
                RevisionSchedule.concept_id == concept_id,
            )
        )
        schedule = result.scalar_one_or_none()
        if schedule is None:
            schedule = RevisionSchedule(
                student_id=student_id,
                concept_id=concept_id,
                next_revision_at=date.today() + timedelta(days=1),
            )
            self._session.add(schedule)
            await self._session.flush()
        return schedule

    async def _reschedule_revision(self, mastery: ConceptMastery) -> None:
        """Keep the schedule's snapshot in sync after practice."""
        s = await self.get_or_create_schedule(mastery.student_id, mastery.concept_id)
        s.mastery_score = mastery.mastery_score
        s.retention_score = mastery.retention_score
        s.confidence_score = mastery.confidence_score
        await self._session.flush()

    async def review_concept(
        self, *, student_id: uuid.UUID, concept_id: uuid.UUID, quality: int
    ) -> RevisionSchedule:
        """SM-2 style spaced-repetition update. quality: 0 (blackout) .. 5 (perfect)."""
        quality = min(5, max(0, quality))
        s = await self.get_or_create_schedule(student_id, concept_id)

        ease = float(s.ease_factor)
        ease = max(1.3, ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        s.ease_factor = round(ease, 3)

        if quality >= 3:
            if s.review_count == 0:
                interval = 1
            elif s.review_count == 1:
                interval = 6
            else:
                interval = max(1, round(s.interval_days * ease))
        else:
            interval = 1  # failed recall -> relearn tomorrow

        s.interval_days = interval
        s.review_count += 1
        s.last_reviewed_at = _now()
        s.next_revision_at = date.today() + timedelta(days=interval)

        # Retention reflects recall quality; mastery nudges with it.
        s.retention_score = round(quality / 5, 4)
        m = await self.get_or_create_mastery(student_id, concept_id)
        m.retention_score = s.retention_score
        if quality >= 4:
            m.mastery_score = round(min(1.0, float(m.mastery_score) + 0.05), 4)
        elif quality <= 1:
            m.mastery_score = round(max(0.0, float(m.mastery_score) - 0.05), 4)
        s.mastery_score = m.mastery_score
        await self._session.flush()
        return s

    # ----------------------------------------------------------------- streak
    async def touch_streak(self, student_id: uuid.UUID) -> StudentProfile | None:
        profile = await self._session.get(StudentProfile, student_id)
        if profile is None:
            return None
        today = date.today()
        if profile.last_active_date == today:
            return profile
        if profile.last_active_date == today - timedelta(days=1):
            profile.current_streak_days += 1
        else:
            profile.current_streak_days = 1
        profile.longest_streak_days = max(
            profile.longest_streak_days, profile.current_streak_days
        )
        profile.last_active_date = today
        await self._session.flush()
        return profile
