"""The CBT exam engine.

Three properties separate a simulator from a mock screen, and all three live
here rather than in the browser:

1. **The clock is the server's.** `deadline_at` is stamped once at start. The
   client countdown is decoration; every sync returns the authoritative
   remaining seconds and an expired attempt auto-submits regardless of what the
   client believes.
2. **The answers are the server's.** `AttemptAnswerState` is written on every
   sync and is the *only* thing read at grading time. The submit payload carries
   no answers. A refresh, a crash or a closed laptop therefore loses nothing,
   and a tampered client gains nothing.
3. **Nothing is thrown away.** Every interaction is appended to `AttemptEvent`,
   which is what makes the post-exam behavioural report possible at all.

Scoring is driven by the versioned `ExamPattern`, so a change to NEET's marking
scheme is a config row rather than a deploy.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ConflictError, DomainRuleError, NotFoundError
from app.db.models import (
    DEFAULT_NAVIGATION,
    Attempt,
    AttemptAnswerState,
    AttemptEvent,
    AttemptEventType,
    Chapter,
    Concept,
    ExamPattern,
    MockAttemptStatus,
    MockTest,
    MockTestAttempt,
    PaletteState,
    Question,
    QuestionOption,
    ScheduledTest,
    Subject,
)
from app.modules.assessment.service import AssessmentService
from app.shared.scheduled_tests import clamp_deadline
from app.shared.timeutil import as_utc_or_none, utcnow

# A single question's dwell time is clamped before it is trusted: a browser tab
# left open overnight must not report an eight-hour "time on question 12".
MAX_DWELL_MS = 60 * 60 * 1000

# Grace after the deadline during which a late sync is still accepted (network
# latency is not the student's fault). Answers saved beyond it are rejected.
LATE_SYNC_GRACE_SECONDS = 20


def navigation_for(pattern: ExamPattern | None) -> dict[str, Any]:
    """Pattern navigation rules, with defaults filled in for missing keys."""
    rules = dict(DEFAULT_NAVIGATION)
    if pattern is not None and pattern.navigation:
        rules.update(pattern.navigation)
    return rules


@dataclass(slots=True)
class SyncAction:
    """One client-reported interaction, applied server-side."""

    event_type: str
    question_id: uuid.UUID | None = None
    option_id: uuid.UUID | None = None
    section_key: str | None = None
    client_elapsed_ms: int | None = None
    dwell_ms: int | None = None
    payload: dict[str, Any] | None = None


class CbtService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------- patterns
    async def list_patterns(self) -> list[ExamPattern]:
        return list(
            (
                await self._session.execute(
                    select(ExamPattern)
                    .where(ExamPattern.is_active.is_(True))
                    .order_by(ExamPattern.is_default.desc(), ExamPattern.code)
                )
            )
            .scalars()
            .all()
        )

    async def resolve_pattern(self, code: str | None) -> ExamPattern | None:
        stmt = select(ExamPattern).where(ExamPattern.is_active.is_(True))
        if code:
            stmt = stmt.where(ExamPattern.code == code)
        else:
            stmt = stmt.where(ExamPattern.is_default.is_(True))
        pattern = (
            await self._session.execute(stmt.order_by(ExamPattern.version.desc()).limit(1))
        ).scalar_one_or_none()
        if pattern is None and code:
            raise NotFoundError("Exam pattern not found", code="exam_pattern_not_found")
        return pattern

    # ---------------------------------------------------------------- start
    async def start(
        self,
        *,
        student_id: uuid.UUID,
        mock_id: uuid.UUID,
        pattern_code: str | None,
        client_meta: dict[str, Any] | None,
        scheduled_test: ScheduledTest | None = None,
    ) -> tuple[MockTestAttempt, MockTest, ExamPattern | None, list[Question]]:
        """Open an attempt: stamp the deadline, materialise per-question state,
        and record the opening event. One live attempt per student at a time —
        two concurrent exam clocks is never what the student meant.

        `scheduled_test`, when given, has already been checked as startable by
        `ScheduledTestService.assert_startable`; here it only constrains the
        deadline, so a sitting can never run past the window it belongs to."""
        existing = await self.active_attempt(student_id)
        if existing is not None:
            raise ConflictError(
                "You already have an exam in progress. Resume or submit it first.",
                code="exam_already_in_progress",
                details={"attempt_id": str(existing.id)},
            )

        mock = (
            await self._session.execute(
                select(MockTest)
                .where(MockTest.id == mock_id)
                .options(selectinload(MockTest.questions))
            )
        ).scalar_one_or_none()
        if mock is None:
            raise NotFoundError("Mock test not found", code="mock_not_found")

        pattern = await self.resolve_pattern(pattern_code)
        # **The paper decides how long it takes; the pattern decides the rules.**
        # A pattern's `duration_minutes` describes a full 180-question NEET
        # paper, so applying it to every mock gave a 20-question chapter test
        # three hours on the clock. Marking and navigation still come from the
        # pattern — those are properties of the exam format, not of one paper.
        duration = (
            scheduled_test.duration_minutes
            if scheduled_test is not None
            else mock.duration_minutes
        )

        started = utcnow()
        deadline = started + timedelta(minutes=duration)
        if scheduled_test is not None:
            deadline = clamp_deadline(scheduled_test, deadline)
        attempt = MockTestAttempt(
            mock_test_id=mock.id,
            student_id=student_id,
            exam_pattern_id=pattern.id if pattern else None,
            scheduled_test_id=scheduled_test.id if scheduled_test else None,
            deadline_at=deadline,
            last_seen_at=started,
            client_meta=client_meta,
        )
        self._session.add(attempt)
        await self._session.flush()

        questions = await self._ordered_questions(mock)
        sections = await self._assign_sections(questions, pattern)
        for order, question in enumerate(questions, start=1):
            self._session.add(
                AttemptAnswerState(
                    mock_attempt_id=attempt.id,
                    question_id=question.id,
                    display_order=order,
                    section_key=sections.get(question.id),
                    palette_state=PaletteState.not_visited,
                )
            )
        await self._append_event(
            attempt,
            student_id,
            AttemptEventType.attempt_started,
            payload={"pattern": pattern.code if pattern else None, "duration_minutes": duration},
        )
        await self._session.flush()
        return attempt, mock, pattern, questions

    async def active_attempt(self, student_id: uuid.UUID) -> MockTestAttempt | None:
        return (
            await self._session.execute(
                select(MockTestAttempt)
                .where(
                    MockTestAttempt.student_id == student_id,
                    MockTestAttempt.status == MockAttemptStatus.in_progress,
                )
                .order_by(MockTestAttempt.started_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def owned_attempt(
        self, attempt_id: uuid.UUID, student_id: uuid.UUID
    ) -> MockTestAttempt:
        attempt = await self._session.get(MockTestAttempt, attempt_id)
        if attempt is None or attempt.student_id != student_id:
            raise NotFoundError("Exam attempt not found", code="exam_attempt_not_found")
        return attempt

    # ----------------------------------------------------------------- clock
    def remaining_seconds(self, attempt: MockTestAttempt, now: datetime | None = None) -> int:
        """Authoritative time left. Never negative, never client-supplied."""
        deadline = as_utc_or_none(attempt.deadline_at)
        if deadline is None:
            return 0
        return max(0, int((deadline - (now or utcnow())).total_seconds()))

    def is_expired(self, attempt: MockTestAttempt, now: datetime | None = None) -> bool:
        return self.remaining_seconds(attempt, now) <= 0

    # ----------------------------------------------------------------- state
    async def answer_states(self, attempt_id: uuid.UUID) -> list[AttemptAnswerState]:
        return list(
            (
                await self._session.execute(
                    select(AttemptAnswerState)
                    .where(AttemptAnswerState.mock_attempt_id == attempt_id)
                    .order_by(AttemptAnswerState.display_order)
                )
            )
            .scalars()
            .all()
        )

    async def questions_for(self, attempt: MockTestAttempt) -> list[Question]:
        """Paper in palette order, reconstructed from saved state so a resumed
        attempt always sees the exact same paper in the exact same order."""
        rows = (
            await self._session.execute(
                select(AttemptAnswerState.question_id)
                .where(AttemptAnswerState.mock_attempt_id == attempt.id)
                .order_by(AttemptAnswerState.display_order)
            )
        ).scalars().all()
        if not rows:
            mock = (
                await self._session.execute(
                    select(MockTest)
                    .where(MockTest.id == attempt.mock_test_id)
                    .options(selectinload(MockTest.questions))
                )
            ).scalar_one()
            return await self._ordered_questions(mock)
        questions = (
            await self._session.execute(
                select(Question)
                .where(Question.id.in_(list(rows)))
                .options(selectinload(Question.options))
            )
        ).scalars().all()
        by_id = {q.id: q for q in questions}
        return [by_id[qid] for qid in rows if qid in by_id]

    # ------------------------------------------------------------------ sync
    async def sync(
        self,
        *,
        attempt: MockTestAttempt,
        student_id: uuid.UUID,
        actions: list[SyncAction],
    ) -> int:
        """Apply a batch of interactions and return authoritative seconds left.

        Batching is deliberate: a per-click round trip is unusable on the patchy
        connections our students actually have, and the whole point of the event
        stream is that it survives a bad network.
        """
        if attempt.status != MockAttemptStatus.in_progress:
            raise DomainRuleError("Exam already submitted", code="exam_closed")

        now = utcnow()
        deadline = as_utc_or_none(attempt.deadline_at)
        accept_writes = deadline is None or now <= deadline + timedelta(
            seconds=LATE_SYNC_GRACE_SECONDS
        )

        states = {s.question_id: s for s in await self.answer_states(attempt.id)}
        for action in actions:
            try:
                event_type = AttemptEventType(action.event_type)
            except ValueError:
                continue  # unknown client event: record nothing, fail nothing
            state = states.get(action.question_id) if action.question_id else None
            if accept_writes and state is not None:
                await self._apply(state, event_type, action)
            await self._append_event(
                attempt,
                student_id,
                event_type,
                question_id=action.question_id,
                from_option_id=action.payload.get("from_option_id")
                if action.payload
                else None,
                to_option_id=action.option_id,
                section_key=action.section_key,
                client_elapsed_ms=action.client_elapsed_ms,
                dwell_ms=_clamp_dwell(action.dwell_ms),
            )

        attempt.last_seen_at = now
        await self._session.flush()
        return self.remaining_seconds(attempt, now)

    async def _apply(
        self, state: AttemptAnswerState, event_type: AttemptEventType, action: SyncAction
    ) -> None:
        if event_type is AttemptEventType.question_viewed:
            state.visit_count += 1
            if state.palette_state is PaletteState.not_visited:
                state.palette_state = PaletteState.not_answered
        elif event_type is AttemptEventType.question_left:
            state.total_ms += _clamp_dwell(action.dwell_ms) or 0
        elif event_type in (AttemptEventType.answer_saved, AttemptEventType.answer_changed):
            option_id = await self._validated_option(state.question_id, action.option_id)
            if option_id is None:
                return
            if state.first_option_id is None:
                state.first_option_id = option_id
            elif state.selected_option_id != option_id:
                # Changing a committed answer is the single most consequential
                # CBT-specific behaviour; count every one of them.
                state.change_count += 1
            state.selected_option_id = option_id
            state.palette_state = (
                PaletteState.answered_marked
                if state.palette_state
                in (PaletteState.marked, PaletteState.answered_marked)
                else PaletteState.answered
            )
        elif event_type is AttemptEventType.answer_cleared:
            state.selected_option_id = None
            state.clear_count += 1
            state.palette_state = (
                PaletteState.marked
                if state.palette_state
                in (PaletteState.marked, PaletteState.answered_marked)
                else PaletteState.not_answered
            )
        elif event_type is AttemptEventType.marked_for_review:
            state.palette_state = (
                PaletteState.answered_marked
                if state.selected_option_id is not None
                else PaletteState.marked
            )
        elif event_type is AttemptEventType.unmarked:
            state.palette_state = (
                PaletteState.answered
                if state.selected_option_id is not None
                else PaletteState.not_answered
            )

    async def _validated_option(
        self, question_id: uuid.UUID, option_id: uuid.UUID | None
    ) -> uuid.UUID | None:
        if option_id is None:
            return None
        option = await self._session.get(QuestionOption, option_id)
        if option is None or option.question_id != question_id:
            return None
        return option.id

    # ---------------------------------------------------------------- submit
    async def submit(
        self,
        *,
        attempt: MockTestAttempt,
        student_id: uuid.UUID,
        reason: str = "manual",
    ) -> dict[str, Any]:
        """Grade from server-side state. Idempotent: a duplicate submit (double
        click, retried request, auto-submit racing the student) returns the same
        result instead of double-grading."""
        if attempt.status != MockAttemptStatus.in_progress:
            return await self.result(attempt)

        mock = (
            await self._session.execute(
                select(MockTest)
                .where(MockTest.id == attempt.mock_test_id)
                .options(selectinload(MockTest.questions))
            )
        ).scalar_one()
        pattern = (
            await self._session.get(ExamPattern, attempt.exam_pattern_id)
            if attempt.exam_pattern_id
            else None
        )
        marks_correct = pattern.marks_correct if pattern else 4
        marks_incorrect = pattern.marks_incorrect if pattern else -int(float(mock.negative_marking))

        await self._append_event(
            attempt,
            student_id,
            AttemptEventType.auto_submitted
            if reason != "manual"
            else AttemptEventType.submit_requested,
            payload={"reason": reason},
        )

        service = AssessmentService(self._session)
        states = await self.answer_states(attempt.id)
        subject_names = await self._subject_by_question(
            [s.question_id for s in states]
        )

        score = 0
        correct = incorrect = unattempted = 0
        per_subject: dict[str, dict[str, int]] = {}

        for state in states:
            subject = subject_names.get(state.question_id, "unknown")
            bucket = per_subject.setdefault(
                subject, {"correct": 0, "incorrect": 0, "unattempted": 0, "score": 0}
            )
            seconds = int(state.total_ms / 1000) if state.total_ms else None
            _, evaluation, _, _ = await service.evaluate_attempt(
                student_id=student_id,
                question_id=state.question_id,
                mock_attempt_id=attempt.id,
                selected_option_id=state.selected_option_id,
                time_taken_seconds=seconds,
            )
            if state.selected_option_id is None:
                unattempted += 1
                bucket["unattempted"] += 1
            elif evaluation.is_correct:
                correct += 1
                score += marks_correct
                bucket["correct"] += 1
                bucket["score"] += marks_correct
            else:
                incorrect += 1
                score += marks_incorrect
                bucket["incorrect"] += 1
                bucket["score"] += marks_incorrect

        attempted = correct + incorrect
        attempt.status = MockAttemptStatus.evaluated
        attempt.score = score
        attempt.accuracy_pct = round(100 * correct / attempted, 2) if attempted else 0.0
        attempt.time_used_seconds = self._elapsed_seconds(attempt)
        attempt.subject_breakdown = per_subject
        attempt.submitted_at = utcnow()
        await self._session.flush()

        return {
            "id": attempt.id,
            "score": score,
            # Marks available on THIS paper, not on the blueprint. A 64-question
            # Biology-beta mock delivered under the 180-question NEET pattern is
            # out of 256, and telling the student /720 would be a lie.
            "max_score": len(states) * marks_correct,
            "accuracy_pct": float(attempt.accuracy_pct),
            "correct": correct,
            "incorrect": incorrect,
            "unattempted": unattempted,
            "subject_breakdown": per_subject,
            "status": attempt.status.value,
            "auto_submitted": reason != "manual",
        }

    async def result(self, attempt: MockTestAttempt) -> dict[str, Any]:
        """Re-read a finished attempt's result without re-grading it."""
        mock = await self._session.get(MockTest, attempt.mock_test_id)
        breakdown = attempt.subject_breakdown or {}
        correct = sum(int(b.get("correct", 0)) for b in breakdown.values())
        incorrect = sum(int(b.get("incorrect", 0)) for b in breakdown.values())
        unattempted = sum(int(b.get("unattempted", 0)) for b in breakdown.values())
        pattern = (
            await self._session.get(ExamPattern, attempt.exam_pattern_id)
            if attempt.exam_pattern_id
            else None
        )
        marks_correct = pattern.marks_correct if pattern else 4
        paper_size = correct + incorrect + unattempted
        return {
            "id": attempt.id,
            "score": attempt.score or 0,
            "max_score": (
                paper_size * marks_correct if paper_size else (mock.total_marks if mock else 0)
            ),
            "accuracy_pct": float(attempt.accuracy_pct or 0),
            "correct": correct,
            "incorrect": incorrect,
            "unattempted": unattempted,
            "subject_breakdown": breakdown,
            "status": attempt.status.value,
            "auto_submitted": False,
        }

    async def expire_if_due(
        self, attempt: MockTestAttempt, student_id: uuid.UUID
    ) -> dict[str, Any] | None:
        """Auto-submit an attempt whose server deadline has passed.

        Called on every attempt-touching request, so an abandoned exam grades
        itself the moment the student comes back rather than sitting open
        forever with a frozen clock.
        """
        if attempt.status != MockAttemptStatus.in_progress or not self.is_expired(attempt):
            return None
        return await self.submit(attempt=attempt, student_id=student_id, reason="time_expired")

    # ----------------------------------------------------------------- utils
    def _elapsed_seconds(self, attempt: MockTestAttempt) -> int:
        started = as_utc_or_none(attempt.started_at) or utcnow()
        deadline = as_utc_or_none(attempt.deadline_at)
        elapsed = int((utcnow() - started).total_seconds())
        if deadline is not None:
            elapsed = min(elapsed, int((deadline - started).total_seconds()))
        return max(0, elapsed)

    async def _append_event(
        self,
        attempt: MockTestAttempt,
        student_id: uuid.UUID,
        event_type: AttemptEventType,
        *,
        question_id: uuid.UUID | None = None,
        from_option_id: uuid.UUID | None = None,
        to_option_id: uuid.UUID | None = None,
        section_key: str | None = None,
        client_elapsed_ms: int | None = None,
        dwell_ms: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        attempt.event_seq += 1
        self._session.add(
            AttemptEvent(
                mock_attempt_id=attempt.id,
                student_id=student_id,
                seq=attempt.event_seq,
                event_type=event_type,
                question_id=question_id,
                from_option_id=_as_uuid(from_option_id),
                to_option_id=to_option_id,
                section_key=section_key,
                client_elapsed_ms=client_elapsed_ms,
                dwell_ms=dwell_ms,
                payload=payload,
            )
        )

    async def _ordered_questions(self, mock: MockTest) -> list[Question]:
        question_ids = [mq.question_id for mq in mock.questions]
        if not question_ids:
            return []
        rows = (
            await self._session.execute(
                select(Question)
                .where(Question.id.in_(question_ids))
                .options(selectinload(Question.options))
            )
        ).scalars().all()
        by_id = {q.id: q for q in rows}
        return [by_id[qid] for qid in question_ids if qid in by_id]

    async def _assign_sections(
        self, questions: list[Question], pattern: ExamPattern | None
    ) -> dict[uuid.UUID, str | None]:
        """Map questions to the pattern's sections.

        Subject-tagged sections claim their own subject's questions; anything
        left over is sliced across the remaining sections in order. A mock built
        from one subject (the Biology beta) therefore still renders as a
        coherent sectioned paper rather than silently losing its sections.
        """
        if pattern is None or not pattern.sections:
            return {q.id: None for q in questions}

        subjects = await self._subject_by_question([q.id for q in questions])
        sections: list[dict[str, Any]] = list(pattern.sections)
        assigned: dict[uuid.UUID, str | None] = {}
        remaining: list[Question] = []

        capacity = {s["key"]: int(s.get("question_count") or 0) for s in sections}
        used: dict[str, int] = {s["key"]: 0 for s in sections}

        for question in questions:
            subject = subjects.get(question.id)
            match = next(
                (
                    s
                    for s in sections
                    if s.get("subject")
                    and s["subject"] == subject
                    and used[s["key"]] < (capacity[s["key"]] or len(questions))
                ),
                None,
            )
            if match is None:
                remaining.append(question)
                continue
            assigned[question.id] = match["key"]
            used[match["key"]] += 1

        if remaining:
            open_sections = [
                s for s in sections if used[s["key"]] < (capacity[s["key"]] or len(questions))
            ] or sections
            per_section = max(1, -(-len(remaining) // len(open_sections)))  # ceil
            for idx, question in enumerate(remaining):
                section = open_sections[min(idx // per_section, len(open_sections) - 1)]
                assigned[question.id] = section["key"]
                used[section["key"]] += 1
        return assigned

    async def _subject_by_question(
        self, question_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        if not question_ids:
            return {}
        rows = (
            await self._session.execute(
                select(Question.id, Subject.name)
                .join(Concept, Concept.id == Question.concept_id)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .join(Subject, Subject.id == Chapter.subject_id)
                .where(Question.id.in_(question_ids))
            )
        ).all()
        return {qid: getattr(name, "value", str(name)) for qid, name in rows}

    async def attempt_correctness(
        self, attempt_id: uuid.UUID
    ) -> dict[uuid.UUID, bool]:
        """Per-question correctness for a graded attempt, keyed by question."""
        rows = (
            await self._session.execute(
                select(Attempt.question_id, Attempt.is_correct).where(
                    Attempt.mock_attempt_id == attempt_id
                )
            )
        ).all()
        return {qid: bool(ok) for qid, ok in rows}

    async def event_count(self, attempt_id: uuid.UUID) -> int:
        return int(
            (
                await self._session.execute(
                    select(func.count(AttemptEvent.id)).where(
                        AttemptEvent.mock_attempt_id == attempt_id
                    )
                )
            ).scalar_one()
        )


def _clamp_dwell(ms: int | None) -> int | None:
    if ms is None:
        return None
    return max(0, min(int(ms), MAX_DWELL_MS))


def _as_uuid(value: Any) -> uuid.UUID | None:
    if value is None or isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError):
        return None
