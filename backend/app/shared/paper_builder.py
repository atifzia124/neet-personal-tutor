"""Drawing an exam paper from the question bank.

One implementation, two very different callers, and the difference between them
is the `salt`:

* **A scheduled test** salts on the test's own id, so every student sits the
  identical paper and the scores are comparable. Rebuilding after a typo gives
  back the paper the admin reviewed rather than a new one.
* **A self-serve paper** salts on the attempt moment, so a student who retakes a
  unit test gets different questions. Re-serving the same 45 questions would
  turn the second sitting into a memory test.

Both are deterministic given their salt — nothing here calls `random`, so a
paper can always be explained and reproduced.

The other job this file does is *refusing* to build. A paper quietly short of
the questions it promised is the kind of error nobody notices until the results
look strange, so a shortfall raises rather than returning a thin paper. Callers
that would rather shrink than fail pass `allow_shortfall=True` and are told what
they actually got.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainRuleError
from app.db.models import (
    Chapter,
    Concept,
    Difficulty,
    MockTest,
    MockTestQuestion,
    MockType,
    Question,
    QuestionStatus,
)

# NEET's own shape: four marks for a correct answer, one off for a wrong one.
MARKS_CORRECT = 4
MARKS_INCORRECT = -1

# The real paper allows one minute per question. Every generated paper inherits
# that pace, because pacing is most of what a mock is for — a 45-question test
# with 90 minutes on the clock trains a rhythm that will cost marks in May.
SECONDS_PER_QUESTION = 60


@dataclass(frozen=True)
class ChapterDraw:
    chapter_id: uuid.UUID
    count: int


def _key(salt: str, question_id: uuid.UUID) -> str:
    return hashlib.sha1(f"{salt}:{question_id}".encode()).hexdigest()


async def available_by_chapter(
    session: AsyncSession, organisation_id: uuid.UUID | None = None
) -> dict[uuid.UUID, int]:
    """Servable questions per chapter — the same filter the draw applies.

    Exposed so callers can show honest availability *before* offering a paper,
    rather than discovering the shortfall at build time.
    """
    rows = await session.execute(
        select(Concept.chapter_id, func.count(Question.id))
        .join(Question, Question.concept_id == Concept.id)
        .where(
            Concept.deleted_at.is_(None),
            Question.status == QuestionStatus.approved,
            Question.deleted_at.is_(None),
            Question.organisation_id.is_(None)
            if organisation_id is None
            else or_(
                Question.organisation_id.is_(None),
                Question.organisation_id == organisation_id,
            ),
        )
        .group_by(Concept.chapter_id)
    )
    return {cid: int(n) for cid, n in rows.all()}


async def _pool(
    session: AsyncSession,
    chapter_id: uuid.UUID,
    organisation_id: uuid.UUID | None = None,
) -> list[Question]:
    """The questions a draw may take from, for this caller.

    `organisation_id=None` is the platform pool and sees only platform
    questions. An institute sees the platform pool **plus its own** — never
    another institute's. That is the whole isolation property of the bank, and
    it lives here rather than at each call site so no future caller can forget
    it.
    """
    owner = (
        Question.organisation_id.is_(None)
        if organisation_id is None
        else or_(
            Question.organisation_id.is_(None),
            Question.organisation_id == organisation_id,
        )
    )
    return list(
        (
            await session.execute(
                select(Question)
                .join(Concept, Concept.id == Question.concept_id)
                .where(
                    Concept.chapter_id == chapter_id,
                    Concept.deleted_at.is_(None),
                    Question.status == QuestionStatus.approved,
                    Question.deleted_at.is_(None),
                    owner,
                )
                .order_by(Question.id)
            )
        )
        .scalars()
        .all()
    )


def _spread_by_difficulty(pool: list[Question], count: int, salt: str) -> list[Question]:
    """Take `count` questions, keeping the paper's difficulty mix sane.

    Drawing purely by hash from a bank that is mostly medium gives a paper that
    is mostly medium, which flatters the student and teaches nothing about the
    top end. NEET itself runs roughly a quarter easy, half medium, a quarter
    hard, so the draw aims for that and falls back to whatever exists when a
    chapter has no hard questions tagged.
    """
    target = {Difficulty.easy: 0.25, Difficulty.medium: 0.5, Difficulty.hard: 0.25}
    buckets: dict[Difficulty, list[Question]] = {d: [] for d in target}
    spare: list[Question] = []
    for q in pool:
        if q.difficulty in buckets:
            buckets[q.difficulty].append(q)
        else:
            spare.append(q)

    picked: list[Question] = []
    for difficulty, share in target.items():
        want = round(count * share)
        ordered = sorted(buckets[difficulty], key=lambda q: _key(salt, q.id))
        picked.extend(ordered[:want])

    if len(picked) < count:
        chosen = {q.id for q in picked}
        rest = sorted(
            (q for q in [*pool, *spare] if q.id not in chosen),
            key=lambda q: _key(salt, q.id),
        )
        picked.extend(rest[: count - len(picked)])
    return picked[:count]


async def draw_questions(
    session: AsyncSession,
    draws: list[ChapterDraw],
    *,
    salt: str,
    allow_shortfall: bool = False,
    organisation_id: uuid.UUID | None = None,
) -> list[Question]:
    picked: list[Question] = []
    shortfalls: list[str] = []
    for draw in draws:
        if draw.count <= 0:
            continue
        pool = await _pool(session, draw.chapter_id, organisation_id)
        if len(pool) < draw.count:
            if not allow_shortfall:
                title = await session.scalar(
                    select(Chapter.title).where(Chapter.id == draw.chapter_id)
                )
                shortfalls.append(
                    f"{title or draw.chapter_id}: asked {draw.count}, has {len(pool)}"
                )
                continue
            picked.extend(
                _spread_by_difficulty(pool, len(pool), f"{salt}:{draw.chapter_id}")
            )
            continue
        picked.extend(_spread_by_difficulty(pool, draw.count, f"{salt}:{draw.chapter_id}"))

    if shortfalls:
        raise DomainRuleError(
            "Not enough approved questions to build this paper — " + "; ".join(shortfalls),
            code="insufficient_questions",
        )
    if not picked:
        raise DomainRuleError(
            "No questions available for this selection.", code="empty_paper"
        )
    return picked


async def fetch_questions_in_order(
    session: AsyncSession,
    question_ids: list[uuid.UUID],
    *,
    organisation_id: uuid.UUID | None = None,
) -> list[Question]:
    """The teacher's own questions, in the order the teacher gave them.

    Deliberately *not* shuffled and *not* difficulty-spread. A teacher who wrote
    a paper put the easy opener first on purpose; reordering it would be the
    tool overruling the person who knows their class. The bank draw earns the
    right to reorder because it composed the paper — this did not.

    Ids that do not resolve are dropped rather than raising, and the caller
    compares lengths. A single retired question should not make a whole paper
    un-publishable at 6am on exam day.
    """
    if not question_ids:
        return []
    owner = (
        Question.organisation_id.is_(None)
        if organisation_id is None
        else or_(
            Question.organisation_id.is_(None),
            Question.organisation_id == organisation_id,
        )
    )
    found = {
        q.id: q
        for q in (
            await session.execute(
                select(Question).where(
                    Question.id.in_(question_ids),
                    Question.deleted_at.is_(None),
                    owner,
                )
            )
        )
        .scalars()
        .all()
    }
    return [found[qid] for qid in question_ids if qid in found]


async def build_paper(
    session: AsyncSession,
    *,
    title: str,
    draws: list[ChapterDraw],
    salt: str,
    duration_minutes: int | None = None,
    mock_type: MockType = MockType.custom,
    marks_correct: int = MARKS_CORRECT,
    marks_incorrect: int = MARKS_INCORRECT,
    allow_shortfall: bool = False,
    organisation_id: uuid.UUID | None = None,
    question_ids: list[uuid.UUID] | None = None,
) -> MockTest:
    """Draw the questions and persist them as a `MockTest` ready to be started.

    Three shapes of paper come through here and the ordering rule differs:

    * **drawn** — chapters only. Interleaved, because a 90-question paper that
      runs 20 of Ecology then 20 of Genetics does not rehearse the skill the
      real paper tests.
    * **the teacher's own** — `question_ids` only. Left exactly as given.
    * **mixed** — the teacher's questions first, in their order, then the drawn
      ones interleaved behind. A teacher who contributed 20 questions expects to
      recognise the opening of the paper.
    """
    own = await fetch_questions_in_order(
        session, question_ids or [], organisation_id=organisation_id
    )
    drawn: list[Question] = []
    if draws:
        drawn = await draw_questions(
            session,
            draws,
            salt=salt,
            allow_shortfall=allow_shortfall,
            organisation_id=organisation_id,
        )
        drawn = _interleave(drawn, salt)
    elif not own:
        raise DomainRuleError(
            "No questions available for this selection.", code="empty_paper"
        )
    questions = [*own, *drawn]

    minutes = duration_minutes or max(
        1, round(len(questions) * SECONDS_PER_QUESTION / 60)
    )
    mock = MockTest(
        title=title,
        mock_type=mock_type,
        total_questions=len(questions),
        duration_minutes=minutes,
        total_marks=len(questions) * marks_correct,
        negative_marking=abs(marks_incorrect),
    )
    session.add(mock)
    await session.flush()

    for order, question in enumerate(questions, start=1):
        session.add(
            MockTestQuestion(
                mock_test_id=mock.id,
                question_id=question.id,
                display_order=order,
                marks=marks_correct,
            )
        )
    await session.flush()
    return mock


def _interleave(questions: list[Question], salt: str) -> list[Question]:
    """Round-robin across concepts, so consecutive questions rarely share one."""
    by_concept: dict[uuid.UUID, list[Question]] = {}
    for q in sorted(questions, key=lambda q: _key(salt, q.id)):
        by_concept.setdefault(q.concept_id, []).append(q)

    out: list[Question] = []
    lists = list(by_concept.values())
    for i in range(max((len(v) for v in lists), default=0)):
        for group in lists:
            if i < len(group):
                out.append(group[i])
    return out
