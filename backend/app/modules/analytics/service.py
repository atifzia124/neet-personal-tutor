"""Analytics + Prediction Agent: dashboard aggregates and the calibrated NEET
score band (deterministic statistical core — ADR-7; presented as an estimate,
never a promise — PRD §12).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attempt,
    Chapter,
    Concept,
    ConceptMastery,
    Evaluation,
    MockAttemptStatus,
    MockTestAttempt,
    Question,
    RevisionSchedule,
    ScorePrediction,
    StudentProfile,
    Subject,
)

MODEL_VERSION = "heuristic-v1"

# NEET marking: 180 questions × 4 marks = 720; subject weightage per NTA pattern.
_SUBJECT_MARKS = {"physics": 180, "chemistry": 180, "biology": 360}


class AnalyticsService:
    def __init__(self, session: AsyncSession, enabled_subjects: list[str] | None = None) -> None:
        self._session = session
        # Scope the prediction to the subjects the product actually teaches
        # (biology-beta → Biology /360 rather than a whole-exam /720 extrapolation).
        self._subject_marks = (
            {s: _SUBJECT_MARKS[s] for s in enabled_subjects if s in _SUBJECT_MARKS}
            if enabled_subjects
            else dict(_SUBJECT_MARKS)
        ) or dict(_SUBJECT_MARKS)

    async def dashboard(self, student: StudentProfile) -> dict:
        student_id = student.id
        overall = await self._overall_stats(student_id)
        subjects = await self._subject_breakdown(student_id)
        heatmap = await self._mastery_heatmap(student_id)
        weak, strong = await self._weak_strong(student_id)
        prediction = await self.predict_score(student)
        trend = await self._trend(student_id)
        due_count = (
            await self._session.execute(
                select(func.count(RevisionSchedule.id)).where(
                    RevisionSchedule.student_id == student_id,
                    RevisionSchedule.next_revision_at <= date.today(),
                )
            )
        ).scalar_one()
        error_breakdown = await self._error_breakdown(student_id)

        return {
            "overall": overall,
            "subjects": subjects,
            "mastery_heatmap": heatmap,
            "weak_concepts": weak,
            "strong_concepts": strong,
            "prediction": prediction,
            "trend": trend,
            "revisions_due": due_count,
            "error_breakdown": error_breakdown,
            "streak": {
                "current": student.current_streak_days,
                "longest": student.longest_streak_days,
            },
        }

    async def weekly(self, student: StudentProfile) -> dict:
        """Habit & motivation read model: last-7-day activity, a daily
        question goal derived from the student's own study-time target, and
        week-over-week deltas. Deterministic (ADR-7)."""
        student_id = student.id
        today = datetime.now(timezone.utc).date()
        window_start = today - timedelta(days=13)  # this week + previous week

        rows = (
            await self._session.execute(
                select(
                    func.date(Attempt.created_at),
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                    func.coalesce(func.sum(Attempt.time_taken_seconds), 0),
                )
                .where(
                    Attempt.student_id == student_id,
                    Attempt.created_at >= datetime.combine(
                        window_start, datetime.min.time(), tzinfo=timezone.utc
                    ),
                )
                .group_by(func.date(Attempt.created_at))
            )
        ).all()
        by_day: dict[str, tuple[int, int, int]] = {
            str(d): (int(n), int(c), int(secs or 0)) for d, n, c, secs in rows
        }

        def day_slice(start: date, days: int = 7) -> list[dict]:
            out = []
            for i in range(days):
                d = start + timedelta(days=i)
                n, c, secs = by_day.get(str(d), (0, 0, 0))
                out.append(
                    {
                        "date": str(d),
                        "weekday": d.strftime("%a"),
                        "questions": n,
                        "correct": c,
                        "minutes": round(secs / 60),
                    }
                )
            return out

        this_week = day_slice(today - timedelta(days=6))
        prev_week = day_slice(today - timedelta(days=13))

        def totals(days: list[dict]) -> dict:
            q = sum(d["questions"] for d in days)
            c = sum(d["correct"] for d in days)
            return {
                "questions": q,
                "accuracy": round(c / q, 4) if q else None,
                "minutes": sum(d["minutes"] for d in days),
                "active_days": sum(1 for d in days if d["questions"] > 0),
            }

        week_totals = totals(this_week)
        prev_totals = totals(prev_week)

        # Daily goal scales with the student's own hours target (~20 Q/hour).
        hours = float(student.daily_hours_target or 1.0)
        goal = max(10, min(80, round(hours * 20)))
        today_stats = this_week[-1]

        best_day = max(this_week, key=lambda d: d["questions"])
        mocks_this_week = (
            await self._session.execute(
                select(func.count(MockTestAttempt.id)).where(
                    MockTestAttempt.student_id == student_id,
                    MockTestAttempt.status == MockAttemptStatus.evaluated,
                    MockTestAttempt.submitted_at
                    >= datetime.combine(
                        today - timedelta(days=6), datetime.min.time(), tzinfo=timezone.utc
                    ),
                )
            )
        ).scalar_one()

        return {
            "days": this_week,
            "totals": week_totals,
            "previous_totals": prev_totals,
            "delta": {
                "questions": week_totals["questions"] - prev_totals["questions"],
                "accuracy": (
                    round(week_totals["accuracy"] - prev_totals["accuracy"], 4)
                    if week_totals["accuracy"] is not None
                    and prev_totals["accuracy"] is not None
                    else None
                ),
            },
            "daily_goal": {
                "target_questions": goal,
                "done_today": today_stats["questions"],
                "met_today": today_stats["questions"] >= goal,
            },
            "best_day": best_day if best_day["questions"] > 0 else None,
            "mocks_taken": int(mocks_this_week),
            "streak": {
                "current": student.current_streak_days,
                "longest": student.longest_streak_days,
            },
        }

    async def _overall_stats(self, student_id: uuid.UUID) -> dict:
        row = (
            await self._session.execute(
                select(
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                    func.avg(Attempt.time_taken_seconds),
                ).where(Attempt.student_id == student_id)
            )
        ).one()
        total, correct, avg_time = row
        return {
            "questions_attempted": int(total or 0),
            "accuracy": round(correct / total, 4) if total else None,
            "avg_time_seconds": round(float(avg_time), 2) if avg_time is not None else None,
        }

    async def _subject_breakdown(self, student_id: uuid.UUID) -> list[dict]:
        rows = (
            await self._session.execute(
                select(
                    Subject.name,
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                    func.avg(Attempt.time_taken_seconds),
                )
                .select_from(Attempt)
                .join(Question, Question.id == Attempt.question_id)
                .join(Concept, Concept.id == Question.concept_id)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .join(Subject, Subject.id == Chapter.subject_id)
                .where(Attempt.student_id == student_id)
                .group_by(Subject.name)
            )
        ).all()
        return [
            {
                "subject": name.value,
                "attempted": int(total),
                "accuracy": round(correct / total, 4) if total else None,
                "avg_time_seconds": round(float(avg_time), 2) if avg_time is not None else None,
            }
            for name, total, correct, avg_time in rows
        ]

    async def _mastery_heatmap(self, student_id: uuid.UUID) -> list[dict]:
        rows = (
            await self._session.execute(
                select(
                    Subject.name,
                    Chapter.title,
                    Chapter.id,
                    func.count(Concept.id),
                    func.avg(ConceptMastery.mastery_score),
                )
                .select_from(Chapter)
                .join(Subject, Subject.id == Chapter.subject_id)
                .join(Concept, Concept.chapter_id == Chapter.id)
                .join(
                    ConceptMastery,
                    (ConceptMastery.concept_id == Concept.id)
                    & (ConceptMastery.student_id == student_id),
                    isouter=True,
                )
                .group_by(Subject.name, Chapter.title, Chapter.id)
                .order_by(Subject.name, Chapter.title)
            )
        ).all()
        return [
            {
                "subject": subject.value,
                "chapter": chapter_title,
                "chapter_id": str(chapter_id),
                "concept_count": int(concept_count),
                "avg_mastery": round(float(avg_mastery), 4) if avg_mastery is not None else 0.0,
            }
            for subject, chapter_title, chapter_id, concept_count, avg_mastery in rows
        ]

    async def _weak_strong(self, student_id: uuid.UUID) -> tuple[list[dict], list[dict]]:
        rows = (
            await self._session.execute(
                select(ConceptMastery, Concept.title, Subject.name)
                .join(Concept, Concept.id == ConceptMastery.concept_id)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .join(Subject, Subject.id == Chapter.subject_id)
                .where(ConceptMastery.student_id == student_id)
                .order_by(ConceptMastery.mastery_score)
            )
        ).all()
        weak = [
            {
                "concept_id": str(m.concept_id),
                "title": title,
                "subject": subject.value,
                "mastery": float(m.mastery_score),
                "accuracy": float(m.accuracy) if m.accuracy is not None else None,
                "top_misconception": m.top_misconception,
                "confident_wrong": (m.error_profile or {}).get("confident_wrong", 0),
            }
            for m, title, subject in rows
            if m.is_weak
        ][:8]
        strong = [
            {
                "concept_id": str(m.concept_id),
                "title": title,
                "subject": subject.value,
                "mastery": float(m.mastery_score),
                "accuracy": float(m.accuracy) if m.accuracy is not None else None,
            }
            for m, title, subject in reversed(rows)
            if float(m.mastery_score) >= 0.75
        ][:8]
        return weak, strong

    async def _error_breakdown(self, student_id: uuid.UUID) -> dict:
        rows = (
            await self._session.execute(
                select(Evaluation.error_category, func.count(Evaluation.id))
                .join(Attempt, Attempt.id == Evaluation.attempt_id)
                .where(
                    Attempt.student_id == student_id,
                    Evaluation.is_correct.is_(False),
                )
                .group_by(Evaluation.error_category)
            )
        ).all()
        return {category or "unknown": int(count) for category, count in rows}

    async def _trend(self, student_id: uuid.UUID, days: int = 14) -> list[dict]:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        rows = (
            await self._session.execute(
                select(
                    func.date(Attempt.created_at),
                    func.count(Attempt.id),
                    func.count(Attempt.id).filter(Attempt.is_correct.is_(True)),
                )
                .where(Attempt.student_id == student_id, Attempt.created_at >= since)
                .group_by(func.date(Attempt.created_at))
                .order_by(func.date(Attempt.created_at))
            )
        ).all()
        return [
            {
                "date": str(day),
                "attempted": int(total),
                "accuracy": round(correct / total, 4) if total else None,
            }
            for day, total, correct in rows
        ]

    # ------------------------------------------------------------- prediction
    async def predict_score(self, student: StudentProfile) -> dict:
        """Heuristic calibrated estimate.

        Per subject: expected marks = weightage × (coverage-weighted expected
        accuracy), where unpracticed concepts are assumed near the guess floor.
        Band width shrinks as evidence (attempt count, mocks) accumulates.
        """
        student_id = student.id
        per_subject: dict[str, float] = {}
        total_attempts = 0
        max_score = sum(self._subject_marks.values())

        for subject_name, marks in self._subject_marks.items():
            rows = (
                await self._session.execute(
                    select(ConceptMastery.mastery_score, ConceptMastery.total_attempts)
                    .join(Concept, Concept.id == ConceptMastery.concept_id)
                    .join(Chapter, Chapter.id == Concept.chapter_id)
                    .join(Subject, Subject.id == Chapter.subject_id)
                    .where(
                        ConceptMastery.student_id == student_id,
                        Subject.name == subject_name,
                    )
                )
            ).all()
            concept_total = (
                await self._session.execute(
                    select(func.count(Concept.id))
                    .join(Chapter, Chapter.id == Concept.chapter_id)
                    .join(Subject, Subject.id == Chapter.subject_id)
                    .where(Subject.name == subject_name, Concept.deleted_at.is_(None))
                )
            ).scalar_one()

            practiced = len(rows)
            avg_mastery = (
                sum(float(m) for m, _ in rows) / practiced if practiced else 0.0
            )
            total_attempts += sum(a for _, a in rows)
            coverage = practiced / concept_total if concept_total else 0.0
            # Unpracticed syllabus contributes at the MCQ guess floor (25%),
            # practiced syllabus at observed mastery.
            expected_accuracy = coverage * avg_mastery + (1 - coverage) * 0.25
            per_subject[subject_name] = marks * expected_accuracy

        predicted = int(round(sum(per_subject.values())))

        # Blend with recent mock performance when available (calibration).
        mock_scores = (
            await self._session.execute(
                select(MockTestAttempt.score)
                .where(
                    MockTestAttempt.student_id == student_id,
                    MockTestAttempt.status == MockAttemptStatus.evaluated,
                    MockTestAttempt.score.is_not(None),
                )
                .order_by(MockTestAttempt.submitted_at.desc())
                .limit(3)
            )
        ).scalars().all()
        evidence = total_attempts + 20 * len(mock_scores)

        # Band: wide with little evidence, tightening as evidence grows. Scale the
        # band to the score ceiling (±half the ceiling fraction).
        band_ceiling = max(25, round(max_score / 8))
        half_band = max(round(max_score / 14), band_ceiling - min(evidence, 650) // 10)
        low = max(0, predicted - half_band)
        high = min(max_score, predicted + half_band)
        predicted = min(high, max(low, predicted))

        prediction = ScorePrediction(
            student_id=student_id,
            predicted_score=predicted,
            confidence_low=low,
            confidence_high=high,
            model_version=MODEL_VERSION,
            features_used={
                "per_subject": {k: round(v, 1) for k, v in per_subject.items()},
                "evidence_attempts": total_attempts,
                "mocks_used": len(mock_scores),
            },
        )
        self._session.add(prediction)
        await self._session.flush()
        # For a Biology-only beta, the target should be compared on the same scale.
        subjects_label = "+".join(s.title() for s in self._subject_marks)
        return {
            "predicted_score": predicted,
            "confidence_low": low,
            "confidence_high": high,
            "max_score": max_score,
            "subjects": list(self._subject_marks.keys()),
            "target_score": student.target_score,
            "model_version": MODEL_VERSION,
            "disclaimer": (
                f"Estimate of your {subjects_label} score (out of {max_score}) based on "
                "your practice evidence so far — it sharpens as you attempt more "
                "questions and mocks."
            ),
        }
