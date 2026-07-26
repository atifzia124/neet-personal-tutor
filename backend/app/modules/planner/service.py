"""The Study Planner Agent — deterministic constraint-based planning (ADR-7).

Inputs: exam countdown, daily available minutes, due revisions, weak concepts,
uncovered syllabus, mock cadence. Output: an ordered daily plan with a recorded
rationale (explainability), regenerated whenever performance shifts.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chapter,
    Concept,
    ConceptMastery,
    Notification,
    PlanItemStatus,
    PlanItemType,
    PlanStatus,
    RevisionSchedule,
    StudentProfile,
    StudyPlan,
    StudyPlanItem,
)

_REVISION_MINUTES = 10
_PRACTICE_MINUTES = 25
_MOCK_DAY_INTERVAL = 7  # weekly mock cadence


class PlannerService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_generate_today(self, student: StudentProfile) -> StudyPlan:
        today = date.today()
        existing = (
            await self._session.execute(
                select(StudyPlan).where(
                    StudyPlan.student_id == student.id,
                    StudyPlan.plan_date == today,
                    StudyPlan.status == PlanStatus.active,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        return await self.generate(student, today)

    async def regenerate_today(self, student: StudentProfile) -> StudyPlan:
        today = date.today()
        old_plans = (
            await self._session.execute(
                select(StudyPlan).where(
                    StudyPlan.student_id == student.id,
                    StudyPlan.plan_date == today,
                    StudyPlan.status == PlanStatus.active,
                )
            )
        ).scalars().all()
        for plan in old_plans:
            plan.status = PlanStatus.superseded
        await self._session.flush()
        return await self.generate(student, today)

    async def generate(self, student: StudentProfile, plan_date: date) -> StudyPlan:
        budget = int(float(student.daily_hours_target or 2) * 60)
        items: list[dict] = []
        rationale: dict = {"budget_minutes": budget, "inputs": {}}

        # 1. Due revisions first (retention beats new learning near the exam).
        due = (
            await self._session.execute(
                select(RevisionSchedule, Concept)
                .join(Concept, Concept.id == RevisionSchedule.concept_id)
                .where(
                    RevisionSchedule.student_id == student.id,
                    RevisionSchedule.next_revision_at <= plan_date,
                )
                .order_by(RevisionSchedule.next_revision_at)
                .limit(6)
            )
        ).all()
        rationale["inputs"]["due_revisions"] = len(due)
        for _, concept in due:
            items.append(
                {
                    "type": PlanItemType.revision,
                    "concept_id": concept.id,
                    "title": f"Revise: {concept.title}",
                    "minutes": _REVISION_MINUTES,
                }
            )

        # 2. Weak-concept practice (ruthless prioritization — persona Rahul).
        weak = (
            await self._session.execute(
                select(ConceptMastery, Concept)
                .join(Concept, Concept.id == ConceptMastery.concept_id)
                .where(
                    ConceptMastery.student_id == student.id,
                    ConceptMastery.is_weak.is_(True),
                )
                .order_by(ConceptMastery.mastery_score)
                .limit(3)
            )
        ).all()
        rationale["inputs"]["weak_concepts"] = [c.title for _, c in weak]
        for _, concept in weak:
            items.append(
                {
                    "type": PlanItemType.practice,
                    "concept_id": concept.id,
                    "title": f"Targeted practice: {concept.title} (weak area)",
                    "minutes": _PRACTICE_MINUTES,
                }
            )

        # 3. New learning: next unstarted concepts in syllabus order.
        started_subq = select(ConceptMastery.concept_id).where(
            ConceptMastery.student_id == student.id
        )
        new_concepts = (
            await self._session.execute(
                select(Concept, Chapter)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .where(Concept.deleted_at.is_(None), Concept.id.not_in(started_subq))
                .order_by(Chapter.display_order, Concept.display_order)
                .limit(4)
            )
        ).all()
        for concept, _chapter in new_concepts:
            items.append(
                {
                    "type": PlanItemType.learn_concept,
                    "concept_id": concept.id,
                    "title": f"Learn: {concept.title}",
                    "minutes": concept.estimated_learn_minutes or 30,
                }
            )

        # 4. Weekly mock slot.
        days_to_exam = (student.exam_date - plan_date).days if student.exam_date else None
        rationale["inputs"]["days_to_exam"] = days_to_exam
        if plan_date.weekday() == 6 or (days_to_exam is not None and days_to_exam <= 30):
            if plan_date.weekday() == 6 or plan_date.day % _MOCK_DAY_INTERVAL == 0:
                items.append(
                    {
                        "type": PlanItemType.mock_test,
                        "concept_id": None,
                        "title": "Take a mock test (NEET pattern)",
                        "minutes": 60,
                    }
                )

        # 5. Fallback: if the student has covered the syllabus and nothing is
        # due, keep them progressing by reinforcing their lowest-mastery
        # concepts and offering a mock — a plan is never empty.
        if not items:
            reinforce = (
                await self._session.execute(
                    select(ConceptMastery, Concept)
                    .join(Concept, Concept.id == ConceptMastery.concept_id)
                    .where(ConceptMastery.student_id == student.id)
                    .order_by(ConceptMastery.mastery_score)
                    .limit(3)
                )
            ).all()
            for _, concept in reinforce:
                items.append(
                    {
                        "type": PlanItemType.practice,
                        "concept_id": concept.id,
                        "title": f"Reinforce: {concept.title}",
                        "minutes": _PRACTICE_MINUTES,
                    }
                )
            items.append(
                {
                    "type": PlanItemType.mock_test,
                    "concept_id": None,
                    "title": "Take a mock test to gauge your standing",
                    "minutes": 60,
                }
            )

        # Fit to the daily time budget, preserving priority order.
        chosen: list[dict] = []
        used = 0
        for item in items:
            if used + item["minutes"] <= budget or not chosen:
                chosen.append(item)
                used += item["minutes"]
        rationale["planned_minutes"] = used

        plan = StudyPlan(student_id=student.id, plan_date=plan_date, rationale=rationale)
        self._session.add(plan)
        await self._session.flush()
        for order, item in enumerate(chosen):
            self._session.add(
                StudyPlanItem(
                    study_plan_id=plan.id,
                    item_type=item["type"],
                    concept_id=item["concept_id"],
                    title=item["title"],
                    estimated_minutes=item["minutes"],
                    display_order=order,
                )
            )
        self._session.add(
            Notification(
                user_id=student.user_id,
                type="plan_ready",
                title="Your study plan for today is ready",
                body=f"{len(chosen)} items, ~{used} minutes. Open the planner to start.",
            )
        )
        await self._session.flush()
        return plan

    async def load_items(self, plan: StudyPlan) -> list[StudyPlanItem]:
        return list(
            (
                await self._session.execute(
                    select(StudyPlanItem)
                    .where(StudyPlanItem.study_plan_id == plan.id)
                    .order_by(StudyPlanItem.display_order)
                )
            ).scalars().all()
        )

    async def next_best_action(self, student: StudentProfile) -> dict:
        """The single highest-value next action (panel B6).

        A passive tutor that waits to be opened loses ~85% of students
        (Khanmigo's own data). This collapses today's plan into ONE proactive
        "do this now" instruction the dashboard/notification can lead with, so the
        product tells the student what to do instead of asking them to decide.
        """
        plan = await self.get_or_generate_today(student)
        items = await self.load_items(plan)

        # First not-yet-done item in priority order = the next best action. The
        # plan is already ordered due-revisions -> weak practice -> new learning,
        # so "the first thing you haven't finished" is the right next move.
        open_statuses = {PlanItemStatus.pending, PlanItemStatus.in_progress}
        next_item = next((i for i in items if i.status in open_statuses), None)
        if next_item is None:
            next_item = items[0] if items else None

        total = len(items)
        done = sum(1 for i in items if i.status == PlanItemStatus.completed)
        if next_item is None:
            return {
                "has_action": False,
                "headline": "You're all caught up for today.",
                "detail": "Start a quick free-recall or a mock to stay sharp.",
                "item_type": None,
                "item_id": None,
                "concept_id": None,
                "minutes": 0,
                "progress": {"done": done, "total": total},
            }

        verb = {
            "revision": "Revise now",
            "practice": "Practice now",
            "learn_concept": "Learn now",
            "mock_test": "Take a mock",
        }.get(next_item.item_type.value, "Start now")
        return {
            "has_action": True,
            "headline": next_item.title or verb,
            "detail": f"{verb} - about {next_item.estimated_minutes or 15} min. "
            "One focused block moves your weakest area the most.",
            "item_type": next_item.item_type.value,
            "item_id": str(next_item.id),
            "concept_id": str(next_item.concept_id) if next_item.concept_id else None,
            "minutes": next_item.estimated_minutes or 15,
            "progress": {"done": done, "total": total},
        }

