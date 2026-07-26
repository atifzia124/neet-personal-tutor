"""Behavioural diagnosis of a CBT attempt.

Every simulator on the market shows a score. This module answers *why* — the
part that a competitor cannot clone without having recorded the events in the
first place.

What it measures, and why each one is specific to computer-based testing:

* **Answer-change ledger.** Changing an OMR bubble is physically annoying, so
  paper students rarely do it. Changing a CBT answer is one click, so revisit
  rates jump — and for most students the revisits are net negative. Invisible to
  the student, perfectly visible in the event stream.
* **Time-to-abandon.** On paper you survey the whole booklet and skip cheaply.
  In CBT you cannot see ahead, so the skip decision must be fast and blind.
  Students who take four minutes to give up bleed the clock.
* **Dead time.** Seconds spent on questions that were never answered are pure
  loss, and CBT makes them easy to accumulate unnoticed.
* **Fatigue decay.** Three hours of screen reading degrades accuracy differently
  from three hours of paper. The last-block collapse is real and trainable.
* **Palette discipline.** Five states and no pencil. Students who never define
  what "Marked for Review" means to them finish with forty marked questions and
  eight minutes.
* **Thrash.** Visiting a question repeatedly without ever answering it is a
  distinct, coachable failure mode that paper never surfaced.

The derivation is deterministic and LLM-free by design (roadmap guardrail:
prediction and scheduling stay explainable). The pure functions below take
primitives so they are unit-testable without a database.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AttemptAnswerState,
    AttemptEvent,
    AttemptEventType,
    CbtReport,
    ExamPattern,
    MockTestAttempt,
    Question,
    QuestionOption,
)

# A question visited but never answered, held for longer than this, is a slow
# abandon: the decision to skip should be cheap and fast in CBT.
SLOW_ABANDON_SECONDS = 90
# Repeated visits with no answer ever committed = thrashing.
THRASH_VISITS = 3
# Accuracy drop (percentage points) from the best block to the last block that
# counts as screen-fatigue decay rather than noise.
FATIGUE_DROP_PP = 15.0
# Fatigue analysis window.
BLOCK_MINUTES = 30


@dataclass(slots=True)
class QuestionTrace:
    """Everything the report needs about one question, as primitives."""

    question_id: str
    display_order: int
    section_key: str | None
    visits: int
    total_ms: int
    # Committed answers in chronological order; None entries are "cleared".
    commits: list[str | None] = field(default_factory=list)
    correct_option_id: str | None = None
    final_option_id: str | None = None
    was_marked: bool = False
    revisited_after_marking: bool = False
    # Elapsed ms (from exam start) at which the final answer was committed.
    decided_at_ms: int | None = None


def _is_correct(option_id: str | None, correct_option_id: str | None) -> bool:
    return option_id is not None and option_id == correct_option_id


def derive_change_ledger(
    traces: list[QuestionTrace], *, marks_correct: int, marks_incorrect: int
) -> dict[str, int]:
    """Classify every answer change, and price the net effect in marks.

    The transition counts give texture; `marks_delta_from_changes` is the number
    that lands: what the student's second-guessing actually cost or earned,
    comparing their first committed answer against what they finally submitted.
    """
    total = r2w = w2r = w2w = 0
    marks_delta = 0

    for trace in traces:
        commits = [c for c in trace.commits]
        if len(commits) < 2:
            continue
        for previous, nxt in zip(commits, commits[1:], strict=False):
            if previous == nxt:
                continue
            total += 1
            was_right = _is_correct(previous, trace.correct_option_id)
            now_right = _is_correct(nxt, trace.correct_option_id)
            if was_right and not now_right:
                r2w += 1
            elif not was_right and now_right:
                w2r += 1
            else:
                w2w += 1

        first, last = commits[0], commits[-1]
        if first != last:
            marks_delta += _marks_for(last, trace, marks_correct, marks_incorrect) - _marks_for(
                first, trace, marks_correct, marks_incorrect
            )

    return {
        "changes_total": total,
        "changed_right_to_wrong": r2w,
        "changed_wrong_to_right": w2r,
        "changed_wrong_to_wrong": w2w,
        "marks_delta_from_changes": marks_delta,
    }


def _marks_for(
    option_id: str | None, trace: QuestionTrace, marks_correct: int, marks_incorrect: int
) -> int:
    if option_id is None:
        return 0
    return marks_correct if _is_correct(option_id, trace.correct_option_id) else marks_incorrect


def derive_pacing(traces: list[QuestionTrace]) -> dict[str, Any]:
    seen = [t for t in traces if t.visits > 0]
    answered = [t for t in seen if t.final_option_id is not None]
    abandoned = [t for t in seen if t.final_option_id is None]

    total_ms = sum(t.total_ms for t in seen)
    dead_ms = sum(t.total_ms for t in abandoned)
    slowest = sorted(seen, key=lambda t: t.total_ms, reverse=True)[:5]

    return {
        "avg_seconds_per_question": round(total_ms / 1000 / len(seen), 2) if seen else None,
        "seconds_on_unanswered": int(dead_ms / 1000),
        "avg_seconds_to_abandon": (
            round(dead_ms / 1000 / len(abandoned), 2) if abandoned else None
        ),
        "answered_count": len(answered),
        "seen_count": len(seen),
        "total_seconds": int(total_ms / 1000),
        "slowest_questions": [
            {
                "display_order": t.display_order,
                "seconds": int(t.total_ms / 1000),
                "answered": t.final_option_id is not None,
                "correct": _is_correct(t.final_option_id, t.correct_option_id),
            }
            for t in slowest
            if t.total_ms > 0
        ],
    }


def derive_palette_discipline(traces: list[QuestionTrace]) -> dict[str, int]:
    marked = [t for t in traces if t.was_marked]
    return {
        "marked_total": len(marked),
        "marked_revisited": sum(1 for t in marked if t.revisited_after_marking),
        "marked_left_unanswered": sum(1 for t in marked if t.final_option_id is None),
        "thrashed_questions": sum(
            1 for t in traces if t.visits >= THRASH_VISITS and t.final_option_id is None
        ),
    }


def derive_fatigue_blocks(
    traces: list[QuestionTrace], duration_minutes: int
) -> list[dict[str, Any]]:
    """Accuracy and volume per 30-minute block of the exam.

    A question is credited to the block in which its final answer was committed,
    which is the moment the student actually decided it.
    """
    block_count = max(1, -(-duration_minutes // BLOCK_MINUTES))
    blocks: list[dict[str, Any]] = [
        {
            "block": i + 1,
            "from_minute": i * BLOCK_MINUTES,
            "to_minute": min((i + 1) * BLOCK_MINUTES, duration_minutes),
            "answered": 0,
            "correct": 0,
            "accuracy_pct": None,
        }
        for i in range(block_count)
    ]
    for trace in traces:
        if trace.final_option_id is None or trace.decided_at_ms is None:
            continue
        idx = min(int(trace.decided_at_ms / 1000 / 60 // BLOCK_MINUTES), block_count - 1)
        blocks[idx]["answered"] += 1
        if _is_correct(trace.final_option_id, trace.correct_option_id):
            blocks[idx]["correct"] += 1
    for block in blocks:
        if block["answered"]:
            block["accuracy_pct"] = round(100 * block["correct"] / block["answered"], 1)
    return blocks


def derive_section_pacing(traces: list[QuestionTrace]) -> list[dict[str, Any]]:
    by_section: dict[str, dict[str, Any]] = {}
    for trace in traces:
        key = trace.section_key or "all"
        bucket = by_section.setdefault(
            key,
            {"section": key, "questions": 0, "answered": 0, "correct": 0, "seconds": 0},
        )
        bucket["questions"] += 1
        bucket["seconds"] += int(trace.total_ms / 1000)
        if trace.final_option_id is not None:
            bucket["answered"] += 1
            if _is_correct(trace.final_option_id, trace.correct_option_id):
                bucket["correct"] += 1
    out = []
    for bucket in by_section.values():
        bucket["accuracy_pct"] = (
            round(100 * bucket["correct"] / bucket["answered"], 1) if bucket["answered"] else None
        )
        bucket["avg_seconds"] = (
            round(bucket["seconds"] / bucket["questions"], 1) if bucket["questions"] else None
        )
        out.append(bucket)
    return sorted(out, key=lambda b: b["section"])


def build_findings(metrics: dict[str, Any]) -> list[dict[str, str]]:
    """Turn measurements into coachable defects.

    A chart the student cannot act on is decoration. Each finding names the
    behaviour, prices it, and points at the drill that fixes it. Tone matters
    here: this is the report a 17-year-old reads after a bad mock, so it is
    direct about cost and never contemptuous — and genuine strengths are named,
    not just failures.
    """
    findings: list[dict[str, str]] = []

    r2w = metrics.get("changed_right_to_wrong", 0)
    w2r = metrics.get("changed_wrong_to_right", 0)
    total_changes = metrics.get("changes_total", 0)
    delta = metrics.get("marks_delta_from_changes", 0)

    if total_changes >= 3 and delta < 0:
        findings.append(
            {
                "code": "over_revision",
                "severity": "high",
                "title": "Second-guessing is costing you marks",
                "detail": (
                    f"You changed {total_changes} answer{'s' if total_changes != 1 else ''}. "
                    f"{r2w} went from right to wrong and {w2r} from wrong to right — a net "
                    f"{abs(delta)} marks lost. On paper you'd have changed almost none of these; "
                    "one click makes it too easy. Trust your first read unless you find a "
                    "concrete reason to switch."
                ),
                "drill": "commit",
            }
        )
    elif total_changes >= 3 and delta > 0:
        findings.append(
            {
                "code": "productive_revision",
                "severity": "good",
                "title": "Your revisits are earning marks",
                "detail": (
                    f"You changed {total_changes} answers for a net +{delta} marks. Your second "
                    "look is genuinely better than your first — unusual, and worth protecting. "
                    "Keep budgeting time for a review pass."
                ),
                "drill": "pacing",
            }
        )

    abandon = metrics.get("avg_seconds_to_abandon")
    if abandon is not None and abandon > SLOW_ABANDON_SECONDS:
        findings.append(
            {
                "code": "slow_abandon",
                "severity": "high",
                "title": "You take too long to skip",
                "detail": (
                    f"On questions you never answered, you spent {abandon:.0f} seconds each "
                    "before moving on. In CBT you can't scan ahead, so the skip decision has to "
                    "be made blind and fast — aim to decide within 20 seconds."
                ),
                "drill": "fast_skip",
            }
        )

    dead = metrics.get("seconds_on_unanswered", 0)
    total_seconds = metrics.get("total_seconds", 0) or 0
    if dead > 300 and total_seconds and dead / total_seconds > 0.15:
        findings.append(
            {
                "code": "dead_time",
                "severity": "medium",
                "title": f"{dead // 60} minutes went to questions you never answered",
                "detail": (
                    "That time earned nothing. It is the single cheapest source of extra marks "
                    "available to you — the questions were there, the time was spent elsewhere."
                ),
                "drill": "fast_skip",
            }
        )

    blocks = [b for b in metrics.get("fatigue_blocks", []) if b.get("accuracy_pct") is not None]
    if len(blocks) >= 2:
        best = max(b["accuracy_pct"] for b in blocks)
        last = blocks[-1]["accuracy_pct"]
        if best - last >= FATIGUE_DROP_PP:
            findings.append(
                {
                    "code": "fatigue_decay",
                    "severity": "medium",
                    "title": "Your accuracy fell away at the end",
                    "detail": (
                        f"You peaked at {best:.0f}% accuracy and finished at {last:.0f}%. "
                        "Three hours of screen reading is not the same load as three hours of "
                        "paper — screen stamina is trainable, and it is worth training before "
                        "you train more content."
                    ),
                    "drill": "stamina",
                }
            )

    orphans = metrics.get("marked_left_unanswered", 0)
    marked_total = metrics.get("marked_total", 0)
    if orphans >= 5:
        findings.append(
            {
                "code": "marked_orphans",
                "severity": "medium",
                "title": f"{orphans} questions were marked for review and never answered",
                "detail": (
                    f"You marked {marked_total} in total and came back to too few of them. "
                    "Marking is only useful if you reserve time for the review pass and know "
                    "what marking means to you — 'I can solve this' or 'I'm guessing'."
                ),
                "drill": "palette_discipline",
            }
        )

    thrash = metrics.get("thrashed_questions", 0)
    if thrash >= 4:
        findings.append(
            {
                "code": "thrash",
                "severity": "medium",
                "title": f"You revisited {thrash} questions repeatedly without ever answering",
                "detail": (
                    "Circling back to the same unanswered questions burns clock and confidence. "
                    "Decide once: attempt it, or let it go and don't return."
                ),
                "drill": "three_pass",
            }
        )

    focus = metrics.get("focus_losses", 0)
    if focus >= 3:
        findings.append(
            {
                "code": "focus_loss",
                "severity": "low",
                "title": f"You left the exam window {focus} times",
                "detail": (
                    "In the hall there is nowhere to go. Practising with the tab switched away "
                    "trains a habit that costs you on the day — run mocks full-screen, phone "
                    "in another room."
                ),
                "drill": "stamina",
            }
        )

    sections = metrics.get("section_pacing", [])
    starved = [
        s
        for s in sections
        if s.get("questions")
        and s.get("answered") is not None
        and s["questions"] >= 5
        and s["answered"] / s["questions"] < 0.6
    ]
    if starved:
        names = ", ".join(str(s["section"]).title() for s in starved)
        findings.append(
            {
                "code": "section_starved",
                "severity": "high",
                "title": f"You ran out of time in {names}",
                "detail": (
                    "Under 60% of that section was attempted. Unattempted questions cost more "
                    "than wrong ones — set a per-section clock and move on when it rings, even "
                    "mid-question."
                ),
                "drill": "pacing",
            }
        )

    if not findings:
        findings.append(
            {
                "code": "clean_run",
                "severity": "good",
                "title": "No behavioural leaks in this attempt",
                "detail": (
                    "Pacing, skip decisions, revisits and stamina all held up. Your marks here "
                    "are a content question, not an exam-technique one — which is the better "
                    "problem to have."
                ),
                "drill": "none",
            }
        )
    return findings


class CbtReportBuilder:
    """Reads the event stream and saved state, and persists the diagnosis."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def build(self, attempt: MockTestAttempt) -> CbtReport:
        existing = (
            await self._session.execute(
                select(CbtReport).where(CbtReport.mock_attempt_id == attempt.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        pattern = (
            await self._session.get(ExamPattern, attempt.exam_pattern_id)
            if attempt.exam_pattern_id
            else None
        )
        marks_correct = pattern.marks_correct if pattern else 4
        marks_incorrect = pattern.marks_incorrect if pattern else -1
        duration = pattern.duration_minutes if pattern else 180

        traces, event_totals = await self._traces(attempt)

        metrics: dict[str, Any] = {}
        metrics.update(
            derive_change_ledger(
                traces, marks_correct=marks_correct, marks_incorrect=marks_incorrect
            )
        )
        metrics.update(derive_pacing(traces))
        metrics.update(derive_palette_discipline(traces))
        metrics["fatigue_blocks"] = derive_fatigue_blocks(traces, duration)
        metrics["section_pacing"] = derive_section_pacing(traces)
        metrics.update(event_totals)

        report = CbtReport(
            mock_attempt_id=attempt.id,
            student_id=attempt.student_id,
            changes_total=metrics["changes_total"],
            changed_right_to_wrong=metrics["changed_right_to_wrong"],
            changed_wrong_to_right=metrics["changed_wrong_to_right"],
            changed_wrong_to_wrong=metrics["changed_wrong_to_wrong"],
            marks_delta_from_changes=metrics["marks_delta_from_changes"],
            avg_seconds_per_question=metrics["avg_seconds_per_question"],
            seconds_on_unanswered=metrics["seconds_on_unanswered"],
            avg_seconds_to_abandon=metrics["avg_seconds_to_abandon"],
            slowest_questions=metrics["slowest_questions"],
            marked_total=metrics["marked_total"],
            marked_revisited=metrics["marked_revisited"],
            marked_left_unanswered=metrics["marked_left_unanswered"],
            thrashed_questions=metrics["thrashed_questions"],
            fatigue_blocks=metrics["fatigue_blocks"],
            section_pacing=metrics["section_pacing"],
            focus_losses=metrics["focus_losses"],
            palette_jumps=metrics["palette_jumps"],
            findings=build_findings(metrics),
        )
        self._session.add(report)
        await self._session.flush()
        return report

    async def _traces(
        self, attempt: MockTestAttempt
    ) -> tuple[list[QuestionTrace], dict[str, int]]:
        states = (
            (
                await self._session.execute(
                    select(AttemptAnswerState)
                    .where(AttemptAnswerState.mock_attempt_id == attempt.id)
                    .order_by(AttemptAnswerState.display_order)
                )
            )
            .scalars()
            .all()
        )
        question_ids = [s.question_id for s in states]
        correct_by_question = await self._correct_options(question_ids)

        events = (
            (
                await self._session.execute(
                    select(AttemptEvent)
                    .where(AttemptEvent.mock_attempt_id == attempt.id)
                    .order_by(AttemptEvent.seq)
                )
            )
            .scalars()
            .all()
        )

        traces: dict[uuid.UUID, QuestionTrace] = {
            s.question_id: QuestionTrace(
                question_id=str(s.question_id),
                display_order=s.display_order,
                section_key=s.section_key,
                visits=s.visit_count,
                total_ms=s.total_ms,
                correct_option_id=correct_by_question.get(s.question_id),
                final_option_id=str(s.selected_option_id) if s.selected_option_id else None,
            )
            for s in states
        }

        focus_losses = palette_jumps = 0
        marked_seq: dict[uuid.UUID, int] = {}

        for event in events:
            if event.event_type is AttemptEventType.focus_lost:
                focus_losses += 1
                continue
            if event.event_type is AttemptEventType.palette_jump:
                palette_jumps += 1
                continue
            if event.question_id is None:
                continue
            trace = traces.get(event.question_id)
            if trace is None:
                continue

            if event.event_type in (
                AttemptEventType.answer_saved,
                AttemptEventType.answer_changed,
            ):
                option = str(event.to_option_id) if event.to_option_id else None
                if not trace.commits or trace.commits[-1] != option:
                    trace.commits.append(option)
                trace.decided_at_ms = event.client_elapsed_ms
            elif event.event_type is AttemptEventType.answer_cleared:
                if trace.commits and trace.commits[-1] is not None:
                    trace.commits.append(None)
                trace.decided_at_ms = event.client_elapsed_ms
            elif event.event_type is AttemptEventType.marked_for_review:
                trace.was_marked = True
                marked_seq.setdefault(event.question_id, event.seq)
            elif event.event_type is AttemptEventType.question_viewed:
                first_mark = marked_seq.get(event.question_id)
                if first_mark is not None and event.seq > first_mark:
                    trace.revisited_after_marking = True

        return list(traces.values()), {
            "focus_losses": focus_losses,
            "palette_jumps": palette_jumps,
        }

    async def _correct_options(
        self, question_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        if not question_ids:
            return {}
        rows = (
            await self._session.execute(
                select(QuestionOption.question_id, QuestionOption.id)
                .join(Question, Question.id == QuestionOption.question_id)
                .where(
                    QuestionOption.question_id.in_(question_ids),
                    QuestionOption.is_correct.is_(True),
                )
            )
        ).all()
        return {qid: str(oid) for qid, oid in rows}
