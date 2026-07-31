"""An institute's own question bank.

  POST   /institute/questions/review     read a paper back — nothing is saved
  POST   /institute/questions            save the rows the teacher approved
  GET    /institute/questions            the bank they have built
  DELETE /institute/questions/{id}       retire one

**The two-step is the point.** `review` parses and returns what it could not
work out; `POST` only accepts rows a human has looked at. A single-shot import
would silently commit a wrong answer key, and a wrong key is taught to the whole
batch as fact — the failure that destroys trust in one afternoon.

Uploads arrive as base64 in a JSON body rather than multipart, for the same
reason the roster import does: FastAPI raises at *import time* when a route
declares `UploadFile` without `python-multipart`, so one optional feature can
take the whole API down.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError, NotFoundError
from app.db.models import (
    Chapter,
    Concept,
    Difficulty,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    TeacherProfile,
)
from app.modules.institute.paper_parser import (
    ChapterRef,
    ParsedQuestion,
    parse_paper,
    tag_to_chapter,
)
from app.shared.deps import get_session
from app.shared.tenancy import get_current_teacher
from app.shared.timeutil import utcnow

router = APIRouter(tags=["institute-questions"])

# A paper is a paper. Anything larger is a bank export, which is a different
# feature with different review ergonomics — a teacher cannot eyeball 2,000 rows.
MAX_QUESTIONS = 300
MAX_ENCODED_CHARS = 4_000_000

_LABELS = ("A", "B", "C", "D", "E", "F")
_DIFFICULTY = {
    "easy": Difficulty.easy,
    "medium": Difficulty.medium,
    "hard": Difficulty.hard,
}


def _require_faculty(teacher: TeacherProfile) -> TeacherProfile:
    if not (teacher.is_faculty or teacher.is_owner):
        raise DomainRuleError(
            "Your account cannot add questions.", code="not_faculty"
        )
    return teacher


async def _chapter_refs(session: AsyncSession) -> list[ChapterRef]:
    """Every chapter, with its concept names as matching vocabulary.

    One query for chapters and one for concepts rather than a join, because the
    concept names are concatenated per chapter and a join would return the
    chapter title once per concept.
    """
    chapters = list(
        (
            await session.execute(
                select(Chapter).where(Chapter.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    keywords: dict[UUID, list[str]] = {}
    for chapter_id, title in (
        await session.execute(
            select(Concept.chapter_id, Concept.title).where(Concept.deleted_at.is_(None))
        )
    ).all():
        keywords.setdefault(chapter_id, []).append(title)
    return [
        ChapterRef(
            id=str(c.id),
            title=c.title,
            number=c.chapter_number,
            keywords=" ".join(keywords.get(c.id, [])),
        )
        for c in chapters
    ]


# ------------------------------------------------------------------ schemas
class ReviewIn(BaseModel):
    """Either pasted text or an uploaded file. Exactly one."""

    text: str | None = Field(default=None, max_length=1_000_000)
    file_base64: str | None = None
    filename: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one_source(self) -> ReviewIn:
        if bool(self.text and self.text.strip()) == bool(self.file_base64):
            raise ValueError("Provide either pasted text or a file, not both.")
        return self


class ReviewedQuestionOut(BaseModel):
    line: int
    stem: str
    options: list[str]
    answer_index: int | None
    answer_label: str | None
    explanation: str | None
    difficulty: str
    chapter_id: UUID | None
    chapter_title: str | None
    tag_confidence: str
    problems: list[str]
    needs_review: bool
    blocking: bool


class ReviewOut(BaseModel):
    """What the upload screen shows before anything is saved."""

    questions: list[ReviewedQuestionOut]
    found: int
    needs_review: int
    blocking: int
    missing_columns: list[str]
    notes: list[str]


def _reviewed_out(q: ParsedQuestion) -> ReviewedQuestionOut:
    return ReviewedQuestionOut(
        line=q.line,
        stem=q.stem,
        options=q.options,
        answer_index=q.answer_index,
        answer_label=q.answer_label,
        explanation=q.explanation,
        difficulty=q.difficulty,
        chapter_id=UUID(q.chapter_id) if q.chapter_id else None,
        chapter_title=q.chapter_title,
        tag_confidence=q.tag_confidence,
        problems=q.problems,
        needs_review=q.needs_review,
        blocking=q.blocking,
    )


@router.post("/institute/questions/review", response_model=ReviewOut)
async def review_paper(
    body: ReviewIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ReviewOut:
    """Read a paper back to the teacher. **Nothing is written.**

    The answer key is shown so it can be spot-checked, and every question that
    could not be tagged to a chapter is counted — an untagged question can be
    scored but never diagnosed, and the entire analytics layer has nothing to
    group by without it.
    """
    _require_faculty(teacher)

    if body.file_base64:
        if len(body.file_base64) > MAX_ENCODED_CHARS:
            raise DomainRuleError("That file is too large.", code="file_too_large")
        try:
            raw = base64.b64decode(body.file_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise DomainRuleError(
                "That upload could not be read.", code="file_unreadable"
            ) from exc
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Indian school spreadsheets exported from older Excel are commonly
            # cp1252, and failing the whole upload over one smart quote is not
            # a defensible reason to lose a customer's afternoon.
            text = raw.decode("cp1252", errors="replace")
    else:
        text = body.text or ""

    result = parse_paper(text)
    notes = list(result.skipped)

    if result.missing_columns:
        return ReviewOut(
            questions=[],
            found=0,
            needs_review=0,
            blocking=0,
            missing_columns=result.missing_columns,
            notes=notes,
        )

    if len(result.questions) > MAX_QUESTIONS:
        notes.append(
            f"Only the first {MAX_QUESTIONS} questions were read. "
            "Split a longer bank into separate uploads so it can be reviewed."
        )
        result.questions = result.questions[:MAX_QUESTIONS]

    refs = await _chapter_refs(session)
    for q in result.questions:
        tag_to_chapter(q, refs)

    return ReviewOut(
        questions=[_reviewed_out(q) for q in result.questions],
        found=len(result.questions),
        needs_review=result.needs_review_count,
        blocking=result.blocking_count,
        missing_columns=[],
        notes=notes,
    )


class QuestionIn(BaseModel):
    """One question the teacher has approved."""

    stem: str = Field(min_length=3, max_length=4000)
    options: list[str] = Field(min_length=2, max_length=6)
    answer_index: int = Field(ge=0, le=5)
    explanation: str | None = Field(default=None, max_length=4000)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    chapter_id: UUID

    @model_validator(mode="after")
    def _answer_is_an_option(self) -> QuestionIn:
        """The one invariant that cannot be waived.

        Everything else on this screen is advisory — a teacher may publish a
        question we could not tag confidently, and that is their call. A key
        pointing at an option that does not exist is not a judgement call, it
        is a paper that cannot be marked.
        """
        if self.answer_index >= len(self.options):
            raise ValueError("The marked answer is not one of the options.")
        if len({o.strip().casefold() for o in self.options}) != len(self.options):
            raise ValueError("Two options are identical.")
        return self


class ImportIn(BaseModel):
    questions: list[QuestionIn] = Field(min_length=1, max_length=MAX_QUESTIONS)


class BankQuestionOut(BaseModel):
    id: UUID
    stem: str
    options: list[str]
    answer_label: str
    difficulty: str
    chapter_id: UUID | None
    chapter_title: str | None
    times_served: int
    times_correct: int
    accuracy: float | None
    created_at: datetime


class ImportOut(BaseModel):
    created: int
    question_ids: list[UUID]


@router.post("/institute/questions", response_model=ImportOut, status_code=201)
async def import_questions(
    body: ImportIn,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> ImportOut:
    """Save reviewed questions into the institute's own bank.

    They are stored in the platform's question table with this institute as the
    owner, hanging off a concept in the chapter they were tagged to. That is
    what makes them behave like every other question downstream: the same
    scoring, the same report, the same weak-chapter analytics, no special case.
    They are drawn **only** for this institute.
    """
    _require_faculty(teacher)

    # One concept per chapter is enough — the chapter is what every analytic
    # groups by, and inventing a concept per question would pollute a model the
    # platform's own content depends on.
    wanted = {q.chapter_id for q in body.questions}
    concepts = dict(
        (
            await session.execute(
                select(Concept.chapter_id, func.min(Concept.id))
                .where(Concept.chapter_id.in_(wanted), Concept.deleted_at.is_(None))
                .group_by(Concept.chapter_id)
            )
        ).all()
    )
    missing = wanted - set(concepts)
    if missing:
        raise DomainRuleError(
            "Some questions are tagged to a chapter that has no concepts yet.",
            code="chapter_not_ready",
        )

    created: list[UUID] = []
    for item in body.questions:
        question = Question(
            organisation_id=teacher.organisation_id,
            concept_id=concepts[item.chapter_id],
            q_type=QuestionType.mcq_single,
            origin=QuestionOrigin.curated,
            # Approved on save, not on upload. The review screen *is* the
            # approval step — a second workflow state nobody would ever clear
            # is how a bank fills up with questions that cannot be used.
            status=QuestionStatus.approved,
            difficulty=_DIFFICULTY.get(item.difficulty, Difficulty.medium),
            stem=item.stem,
            correct_explanation=item.explanation or "",
            generation_meta={"source": "institute_upload"},
        )
        session.add(question)
        await session.flush()
        for i, text in enumerate(item.options):
            session.add(
                QuestionOption(
                    question_id=question.id,
                    label=_LABELS[i],
                    text=text,
                    is_correct=(i == item.answer_index),
                    display_order=i + 1,
                )
            )
        created.append(question.id)

    await session.commit()
    return ImportOut(created=len(created), question_ids=created)


@router.get("/institute/questions", response_model=list[BankQuestionOut])
async def list_questions(
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> list[BankQuestionOut]:
    """The institute's own bank, newest first.

    Scoped by the teacher's organisation and never by an id from the request,
    so there is no shape of URL that returns another institute's questions.
    """
    rows = list(
        (
            await session.execute(
                select(Question)
                .where(
                    Question.organisation_id == teacher.organisation_id,
                    Question.deleted_at.is_(None),
                )
                .order_by(Question.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return []

    options: dict[UUID, list[QuestionOption]] = {}
    for option in (
        (
            await session.execute(
                select(QuestionOption)
                .where(QuestionOption.question_id.in_([r.id for r in rows]))
                .order_by(QuestionOption.display_order)
            )
        )
        .scalars()
        .all()
    ):
        options.setdefault(option.question_id, []).append(option)

    chapters = {
        concept_id: (chapter_id, title)
        for concept_id, chapter_id, title in (
            await session.execute(
                select(Concept.id, Chapter.id, Chapter.title)
                .join(Chapter, Chapter.id == Concept.chapter_id)
                .where(Concept.id.in_([r.concept_id for r in rows]))
            )
        ).all()
    }

    out: list[BankQuestionOut] = []
    for r in rows:
        opts = options.get(r.id, [])
        correct = next((o for o in opts if o.is_correct), None)
        chapter = chapters.get(r.concept_id)
        out.append(
            BankQuestionOut(
                id=r.id,
                stem=r.stem,
                options=[o.text for o in opts],
                answer_label=correct.label if correct else "?",
                difficulty=r.difficulty.value,
                chapter_id=chapter[0] if chapter else None,
                chapter_title=chapter[1] if chapter else None,
                times_served=r.times_served,
                times_correct=r.times_correct,
                # Withheld below ten servings. An accuracy computed from three
                # answers reads as fact and is not one.
                accuracy=(
                    round(r.times_correct / r.times_served, 3)
                    if r.times_served >= 10
                    else None
                ),
                created_at=r.created_at,
            )
        )
    return out


@router.delete("/institute/questions/{question_id}", status_code=204)
async def retire_question(
    question_id: UUID,
    teacher: TeacherProfile = Depends(get_current_teacher),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Soft-delete one of the institute's own questions.

    Soft, because a hard delete would tear a hole in the results of every paper
    it has already appeared in. A retired question is simply never drawn again.
    """
    _require_faculty(teacher)
    row = await session.get(Question, question_id)
    # NotFound rather than Forbidden, always: a 403 confirms the question
    # exists, which is itself a leak across institutes.
    if (
        row is None
        or row.organisation_id != teacher.organisation_id
        or row.deleted_at is not None
    ):
        raise NotFoundError("Question not found", code="question_not_found")
    row.deleted_at = utcnow()
    await session.commit()
