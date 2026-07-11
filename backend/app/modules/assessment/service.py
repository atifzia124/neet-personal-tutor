"""Assessment use-cases: adaptive question selection and the deterministic
Evaluation Agent (correctness + misconception + guess detection — PRD §7.5/7.6).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Attempt,
    Chapter,
    Concept,
    ConceptMastery,
    Difficulty,
    Evaluation,
    Misconception,
    PracticeSession,
    Question,
    QuestionOption,
    QuestionStatus,
    SessionStatus,
)
from app.shared.learning_model import LearningModelService

# Mastery bands -> target difficulty (adaptive ladder).
_DIFFICULTY_LADDER = [
    (0.35, Difficulty.easy),
    (0.60, Difficulty.medium),
    (0.80, Difficulty.hard),
    (1.01, Difficulty.neet_level),
]

GUESS_TIME_FRACTION = 0.30  # answered in <30% of expected time -> guess suspect


def _now() -> datetime:
    return datetime.now(timezone.utc)


def target_difficulty(mastery: float) -> Difficulty:
    for threshold, diff in _DIFFICULTY_LADDER:
        if mastery < threshold:
            return diff
    return Difficulty.neet_level


class AssessmentService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._model = LearningModelService(session)

    # ------------------------------------------------------ question selection
    async def next_question(
        self, practice: PracticeSession, student_id: uuid.UUID
    ) -> Question | None:
        """Adaptive pick: focus concepts from the session scope (or weakest
        overall), difficulty from current mastery, avoiding repeats."""
        concept_ids = await self._candidate_concepts(practice, student_id)
        if not concept_ids:
            return None

        attempted_subq = (
            select(Attempt.question_id)
            .where(Attempt.practice_session_id == practice.id)
        )

        for concept_id in concept_ids:
            mastery = (
                await self._session.execute(
                    select(ConceptMastery.mastery_score).where(
                        ConceptMastery.student_id == student_id,
                        ConceptMastery.concept_id == concept_id,
                    )
                )
            ).scalar_one_or_none()
            difficulty = target_difficulty(float(mastery) if mastery is not None else 0.0)

            # Try target difficulty first, then relax.
            for diff_filter in ([difficulty], None):
                stmt = (
                    select(Question)
                    .where(
                        Question.concept_id == concept_id,
                        Question.status == QuestionStatus.approved,
                        Question.deleted_at.is_(None),
                        Question.id.not_in(attempted_subq),
                    )
                    .options(selectinload(Question.options))
                    .order_by(func.random())
                    .limit(1)
                )
                if diff_filter is not None:
                    stmt = stmt.where(Question.difficulty.in_(diff_filter))
                question = (await self._session.execute(stmt)).scalar_one_or_none()
                if question is not None:
                    question.times_served += 1
                    return question
        return None

    async def _candidate_concepts(
        self, practice: PracticeSession, student_id: uuid.UUID
    ) -> list[uuid.UUID]:
        if practice.concept_id is not None:
            return [practice.concept_id]
        stmt = select(Concept.id).where(Concept.deleted_at.is_(None))
        if practice.chapter_id is not None:
            stmt = stmt.where(Concept.chapter_id == practice.chapter_id)
        elif practice.subject_id is not None:
            stmt = stmt.join(Chapter, Chapter.id == Concept.chapter_id).where(
                Chapter.subject_id == practice.subject_id
            )
        ids = list((await self._session.execute(stmt)).scalars().all())
        if not ids:
            return []

        # Adaptive mode: order by mastery ascending (weakest first), unseen first.
        mastery_rows = (
            await self._session.execute(
                select(ConceptMastery.concept_id, ConceptMastery.mastery_score).where(
                    ConceptMastery.student_id == student_id,
                    ConceptMastery.concept_id.in_(ids),
                )
            )
        ).all()
        mastery_map = {cid: float(score) for cid, score in mastery_rows}
        ids.sort(key=lambda cid: mastery_map.get(cid, 0.0))
        return ids

    # --------------------------------------------------------------- evaluate
    async def evaluate_attempt(
        self,
        *,
        student_id: uuid.UUID,
        question_id: uuid.UUID,
        practice_session_id: uuid.UUID | None = None,
        mock_attempt_id: uuid.UUID | None = None,
        selected_option_id: uuid.UUID | None,
        time_taken_seconds: int | None,
        self_confidence: int | None = None,
        update_model: bool = True,
    ) -> tuple[Attempt, Evaluation, Question, QuestionOption | None]:
        """The deterministic Evaluation Agent (Phase 2 §5.2, ADR-7)."""
        question = (
            await self._session.execute(
                select(Question)
                .where(Question.id == question_id)
                .options(selectinload(Question.options))
            )
        ).scalar_one_or_none()
        if question is None:
            raise NotFoundError("Question not found", code="question_not_found")

        selected: QuestionOption | None = None
        if selected_option_id is not None:
            selected = await self._session.get(QuestionOption, selected_option_id)
            if selected is None or selected.question_id != question.id:
                raise DomainRuleError(
                    "Selected option does not belong to this question",
                    code="invalid_option",
                )

        is_correct = bool(selected is not None and selected.is_correct)
        expected = question.estimated_seconds or 60
        too_fast = (
            time_taken_seconds is not None
            and time_taken_seconds < max(3, int(expected * GUESS_TIME_FRACTION))
        )
        low_confidence = self_confidence is not None and self_confidence <= 2

        # --- diagnosis (why, not just right/wrong — PRD principle 3) ---
        misconception_id: uuid.UUID | None = None
        if is_correct:
            # Right answer, but too fast and/or self-reported low confidence
            # -> mastery credit is reduced by the learning model.
            is_likely_guess = bool(too_fast or (low_confidence and time_taken_seconds is None))
            error_category = None
        else:
            if selected is not None and selected.misconception_id is not None:
                error_category = "misconception"
                misconception_id = selected.misconception_id
                is_likely_guess = False
            elif too_fast:
                error_category = "guess"
                is_likely_guess = True
            elif selected is None:
                error_category = "skipped"
                is_likely_guess = False
            else:
                error_category = "knowledge_gap"
                is_likely_guess = False

        feedback = self._compose_feedback(question, selected, is_correct, error_category)

        attempt = Attempt(
            student_id=student_id,
            question_id=question.id,
            practice_session_id=practice_session_id,
            mock_attempt_id=mock_attempt_id,
            selected_option_id=selected_option_id,
            is_correct=is_correct,
            time_taken_seconds=time_taken_seconds,
            self_confidence=self_confidence,
        )
        self._session.add(attempt)
        await self._session.flush()

        evaluation = Evaluation(
            attempt_id=attempt.id,
            is_correct=is_correct,
            misconception_id=misconception_id,
            error_category=error_category,
            is_likely_guess=is_likely_guess,
            confidence_estimate=0.9 if not is_likely_guess else 0.6,
            feedback_text=feedback,
        )
        self._session.add(evaluation)

        if is_correct:
            question.times_correct += 1

        if update_model:
            await self._model.record_attempt(
                student_id=student_id,
                concept_id=question.concept_id,
                is_correct=is_correct,
                difficulty=question.difficulty.value,
                time_taken_seconds=time_taken_seconds,
                is_likely_guess=is_likely_guess,
                error_category=error_category,
                misconception_name=await self.misconception_name(misconception_id),
                self_confidence=self_confidence,
            )
            await self._model.touch_streak(student_id)

        await self._session.flush()
        return attempt, evaluation, question, selected

    def _compose_feedback(
        self,
        question: Question,
        selected: QuestionOption | None,
        is_correct: bool,
        error_category: str | None,
    ) -> str:
        parts: list[str] = []
        if is_correct:
            parts.append("Correct!")
        elif error_category == "misconception":
            parts.append(
                "Not quite — this mistake usually signals a specific misconception."
            )
            if selected is not None and selected.rationale:
                parts.append(f"Why your choice is wrong: {selected.rationale}")
        elif error_category == "guess":
            parts.append(
                "That looked like a rushed guess — slow down and reason it out."
            )
        elif error_category == "skipped":
            parts.append("You skipped this one.")
        else:
            parts.append("Incorrect — let's close this gap.")
            if selected is not None and selected.rationale:
                parts.append(f"Why your choice is wrong: {selected.rationale}")
        parts.append(f"Explanation: {question.correct_explanation}")
        if question.common_mistakes and not is_correct:
            parts.append(f"Common mistakes here: {question.common_mistakes}")
        return " ".join(parts)

    # ------------------------------------------------------------------ misc
    async def misconception_name(self, misconception_id: uuid.UUID | None) -> str | None:
        if misconception_id is None:
            return None
        m = await self._session.get(Misconception, misconception_id)
        return m.name if m else None

    async def complete_session(self, practice: PracticeSession) -> PracticeSession:
        practice.status = SessionStatus.completed
        practice.completed_at = _now()
        await self._session.flush()
        return practice
