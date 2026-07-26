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

# Bloom's taxonomy ordered low->high. NEET increasingly tests the upper tiers
# (apply/analyse), so as mastery rises we escalate COGNITIVELY, not just in raw
# difficulty - a student can grind 1,000 recall MCQs and still miss the analysis
# questions that decide rank. (panel A4)
_BLOOM_ORDER = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

# Mastery band -> the highest Bloom tier we prefer to serve. Below the band we
# consolidate lower-order understanding first; above it we push higher-order.
_BLOOM_LADDER = [
    (0.35, "understand"),   # still building: recall + comprehension
    (0.60, "apply"),        # working grasp: apply it
    (0.80, "analyze"),      # strong: analyse/discriminate
    (1.01, "evaluate"),     # mastered: evaluate/synthesise
]

GUESS_TIME_FRACTION = 0.30  # answered in <30% of expected time -> guess suspect


def _now() -> datetime:
    return datetime.now(timezone.utc)


def target_difficulty(mastery: float) -> Difficulty:
    for threshold, diff in _DIFFICULTY_LADDER:
        if mastery < threshold:
            return diff
    return Difficulty.neet_level


def target_bloom_ceiling(mastery: float) -> str:
    """Highest Bloom tier to prefer at this mastery level (panel A4)."""
    for threshold, tier in _BLOOM_LADDER:
        if mastery < threshold:
            return tier
    return "evaluate"


def _bloom_allowed(mastery: float) -> set[str]:
    """Bloom levels appropriate at this mastery (everything up to the ceiling)."""
    ceiling = target_bloom_ceiling(mastery)
    idx = _BLOOM_ORDER.index(ceiling)
    return set(_BLOOM_ORDER[: idx + 1])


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
            mastery_val = float(mastery) if mastery is not None else 0.0
            difficulty = target_difficulty(mastery_val)
            bloom_allowed = _bloom_allowed(mastery_val)

            # Progressive relaxation: first the ideal (target difficulty AND
            # cognitively-appropriate Bloom tier), then difficulty-only, then any
            # unseen question. Escalating Bloom with mastery is the point (A4).
            filters: list[tuple[list[Difficulty] | None, set[str] | None]] = [
                ([difficulty], bloom_allowed),
                ([difficulty], None),
                (None, None),
            ]
            for diff_filter, bloom_filter in filters:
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
                if bloom_filter is not None:
                    # Bloom tags are free-text; match case-insensitively and only
                    # constrain when questions actually carry a tag.
                    stmt = stmt.where(
                        func.lower(Question.bloom_level).in_(bloom_filter)
                    )
                question = (await self._session.execute(stmt)).scalar_one_or_none()
                if question is not None:
                    question.times_served += 1
                    return question
        return None

    # How many of the weakest concepts to rotate between within a session. Wide
    # enough to interleave, narrow enough to stay on the student's weak areas.
    _INTERLEAVE_WINDOW = 4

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

        # Interleaving (panel A3): blocked practice (all of one concept, then all
        # of the next) feels easier but retains worse than mixing concepts within
        # a session (Rohrer & Bjork). We rotate the weakest window by how many
        # questions the student has already attempted here, so consecutive
        # questions hop between weak concepts instead of draining one at a time.
        window = ids[: self._INTERLEAVE_WINDOW]
        rest = ids[self._INTERLEAVE_WINDOW :]
        if len(window) > 1:
            answered = practice.question_count
            offset = answered % len(window)
            window = window[offset:] + window[:offset]
        return window + rest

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

    # ------------------------------------------------------------- diagnostic
    async def diagnostic_questions(
        self, *, subject_id: uuid.UUID | None, limit: int
    ) -> list[Question]:
        """Pick a breadth-first placement set: one question from each of up to
        `limit` DISTINCT concepts, spread across chapters (panel B5).

        This seeds the student model on day one so the very first plan and score
        estimate aren't cold-started - the difference between a 'personalized'
        tutor that is, and one that only claims to be.
        """
        concept_stmt = select(Concept.id, Concept.chapter_id).where(
            Concept.deleted_at.is_(None)
        )
        if subject_id is not None:
            concept_stmt = concept_stmt.join(
                Chapter, Chapter.id == Concept.chapter_id
            ).where(Chapter.subject_id == subject_id)
        concept_stmt = concept_stmt.order_by(Chapter.display_order, Concept.display_order)
        rows = (await self._session.execute(concept_stmt)).all()
        if not rows:
            return []

        # Round-robin across chapters so the diagnostic samples breadth, not one
        # chapter in depth.
        by_chapter: dict[uuid.UUID, list[uuid.UUID]] = {}
        for concept_id, chapter_id in rows:
            by_chapter.setdefault(chapter_id, []).append(concept_id)
        ordered_concepts: list[uuid.UUID] = []
        idx = 0
        while len(ordered_concepts) < len(rows):
            for chapter_concepts in by_chapter.values():
                if idx < len(chapter_concepts):
                    ordered_concepts.append(chapter_concepts[idx])
            idx += 1

        questions: list[Question] = []
        seen_concepts: set[uuid.UUID] = set()
        for concept_id in ordered_concepts:
            if len(questions) >= limit or concept_id in seen_concepts:
                continue
            # Prefer medium difficulty for a fair placement signal.
            for diff_filter in ([Difficulty.medium], None):
                stmt = (
                    select(Question)
                    .where(
                        Question.concept_id == concept_id,
                        Question.status == QuestionStatus.approved,
                        Question.deleted_at.is_(None),
                    )
                    .options(selectinload(Question.options))
                    .order_by(func.random())
                    .limit(1)
                )
                if diff_filter is not None:
                    stmt = stmt.where(Question.difficulty.in_(diff_filter))
                q = (await self._session.execute(stmt)).scalar_one_or_none()
                if q is not None:
                    questions.append(q)
                    seen_concepts.add(concept_id)
                    break
        return questions
