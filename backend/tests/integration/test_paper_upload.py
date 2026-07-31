"""A teacher bringing their own paper.

Two things are being defended here, and they are not the same kind of thing.

**The answer key.** A wrong key is taught to a whole batch as fact and nobody
notices until a student argues. So the parser must never invent one: every shape
a teacher might write it in is read, and anything unreadable is *flagged*, not
guessed. The tests below are mostly about the guessing that must not happen.

**The isolation.** An institute's questions appearing in another institute's
paper, or in a self-serve student's practice queue, is the worst thing this
feature could do — it is the customer's intellectual property leaking to their
competitor. That property lives in one filter in `paper_builder`, so it is
tested adversarially rather than incidentally.
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import (
    BioBranch,
    Chapter,
    Concept,
    Difficulty,
    NcertClass,
    NeetSubject,
    Organisation,
    Question,
    QuestionOption,
    QuestionOrigin,
    QuestionStatus,
    QuestionType,
    Subject,
)
from app.modules.institute.paper_parser import (
    ANSWER_NOT_AN_OPTION,
    DUPLICATE_OPTIONS,
    NO_ANSWER,
    ChapterRef,
    parse_paper,
    tag_to_chapter,
)
from app.shared.paper_builder import (
    ChapterDraw,
    available_by_chapter,
    build_paper,
    draw_questions,
)


@pytest_asyncio.fixture
async def session():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    async with factory() as s:
        yield s
    await engine.dispose()


# ------------------------------------------------------------------- parsing
def test_the_answer_key_is_read_in_every_shape_a_teacher_writes_it() -> None:
    """Letter, bracketed letter, 1-based number, or the answer text repeated.

    All four appear in real spreadsheets. Refusing three of them means the
    teacher retypes the key column, which is exactly the moment they decide the
    tool is more work than the Word document they already have.
    """
    result = parse_paper(
        "Question,A,B,C,D,Answer\n"
        "Letter,Alpha,Beta,Gamma,Delta,B\n"
        "Bracketed,Alpha,Beta,Gamma,Delta,(c)\n"
        "Numbered,Alpha,Beta,Gamma,Delta,4\n"
        "Spelled out,Alpha,Beta,Gamma,Delta,Alpha\n"
    )
    assert [q.answer_label for q in result.questions] == ["B", "C", "D", "A"]
    assert result.blocking_count == 0


def test_an_unreadable_key_is_flagged_and_never_guessed() -> None:
    """The whole feature exists to prevent a wrong key reaching a batch.

    "Both A and B" is a real thing teachers write, and there is no honest way to
    resolve it to one option — so it must arrive on the review screen as work
    for a human rather than being rounded down to A.
    """
    result = parse_paper(
        "Question,A,B,C,D,Answer\n"
        "Ambiguous,Alpha,Beta,Gamma,Delta,Both A and B\n"
        "Missing,Alpha,Beta,Gamma,Delta,\n"
    )
    assert result.questions[0].answer_index is None
    assert ANSWER_NOT_AN_OPTION in result.questions[0].problems
    assert NO_ANSWER in result.questions[1].problems
    # Both block publication — an unscoreable question is not a judgement call.
    assert result.blocking_count == 2


def test_headers_are_matched_loosely() -> None:
    """Every school's spreadsheet names these columns differently. Rejecting a
    file over a header is how a pilot dies on the first afternoon."""
    result = parse_paper(
        "Q\tOption 1\tOption 2\tOption 3\tOption 4\tCorrect Answer\n"
        "Tab separated\tAlpha\tBeta\tGamma\tDelta\t2\n"
    )
    assert result.questions[0].stem == "Tab separated"
    assert result.questions[0].answer_label == "B"


def test_a_comma_inside_a_question_does_not_split_the_row() -> None:
    """Biology stems are full of commas. Sniffing the delimiter over the whole
    file would call a tab-separated file comma-separated."""
    result = parse_paper(
        "Question\tA\tB\tAnswer\n"
        "Which of the following, in plants, transports water?\tXylem\tPhloem\tA\n"
    )
    assert len(result.questions) == 1
    assert "in plants" in result.questions[0].stem
    assert result.questions[0].answer_label == "A"


def test_identical_options_are_caught() -> None:
    """Two identical options make one of them unmarkable. It is a copy-paste
    slip, it is cheap to detect, and it is invisible on a printed paper."""
    result = parse_paper(
        "Question,A,B,C,D,Answer\nOops,Same,Same,Other,Another,C\n"
    )
    assert DUPLICATE_OPTIONS in result.questions[0].problems


def test_blank_spreadsheet_rows_are_not_questions() -> None:
    """Trailing empty rows are a spreadsheet artefact. Turning them into flagged
    blanks gives the teacher a cleanup task the tool invented."""
    result = parse_paper(
        "Question,A,B,Answer\nReal,Alpha,Beta,A\n,,,\n,,,\n"
    )
    assert len(result.questions) == 1


def test_a_file_with_no_recognisable_columns_says_which_are_missing() -> None:
    result = parse_paper("Name,Roll,Marks\nPriya,12,88\n")
    assert result.questions == []
    assert "stem" in result.missing_columns


# ------------------------------------------------------------------- tagging
def _refs() -> list[ChapterRef]:
    return [
        ChapterRef("c1", "Cell: The Unit of Life", 8, "Mitochondria Ribosome Plasma membrane"),
        ChapterRef("c2", "Molecular Basis of Inheritance", 5, "DNA replication Transcription"),
    ]


def test_a_chapter_the_teacher_named_wins_outright() -> None:
    """They know their paper better than any matcher does."""
    result = parse_paper(
        "Question,A,B,Answer,Chapter\n"
        "Anything at all,Alpha,Beta,A,Molecular Basis of Inheritance\n"
    )
    q = result.questions[0]
    tag_to_chapter(q, _refs())
    assert q.chapter_title == "Molecular Basis of Inheritance"
    assert q.tag_confidence == "high"


def test_a_guess_from_the_text_is_never_called_confident() -> None:
    """A wrong tag produces a weak-chapter list that quietly points a whole
    batch at the wrong revision. The guess is offered; the certainty is not."""
    result = parse_paper(
        "Question,A,B,Answer\nWhich organelle is the powerhouse?,Mitochondria,Ribosome,A\n"
    )
    q = result.questions[0]
    tag_to_chapter(q, _refs())
    assert q.chapter_title == "Cell: The Unit of Life"
    assert q.tag_confidence == "low"
    assert q.needs_review is True


def test_a_named_chapter_that_matches_nothing_does_not_become_confident() -> None:
    """Worse than no name: the teacher believes it is tagged. It must still
    land in front of them."""
    result = parse_paper(
        "Question,A,B,Answer,Chapter\n"
        "Some question about DNA replication,Alpha,Beta,A,Chapter Fourteen B\n"
    )
    q = result.questions[0]
    tag_to_chapter(q, _refs())
    assert q.tag_confidence != "high"


def test_nothing_recognisable_is_left_untagged_rather_than_forced() -> None:
    result = parse_paper("Question,A,B,Answer\nQuadratic equations,Alpha,Beta,A\n")
    q = result.questions[0]
    tag_to_chapter(q, _refs())
    assert q.chapter_id is None
    assert q.tag_confidence == "none"


# ----------------------------------------------------------------- isolation
async def _syllabus(session: AsyncSession) -> Chapter:
    subject = Subject(name=NeetSubject.biology, branch=BioBranch.botany, display_order=1)
    session.add(subject)
    await session.flush()
    chapter = Chapter(
        subject_id=subject.id,
        title="Cell: The Unit of Life",
        slug="cell-the-unit-of-life",
        ncert_class=NcertClass.class_11,
        chapter_number=8,
        display_order=1,
    )
    session.add(chapter)
    await session.flush()
    concept = Concept(chapter_id=chapter.id, title="Mitochondria", slug="mitochondria")
    session.add(concept)
    await session.flush()
    return chapter


async def _question(
    session: AsyncSession, concept_id: uuid.UUID, org_id: uuid.UUID | None, stem: str
) -> Question:
    q = Question(
        organisation_id=org_id,
        concept_id=concept_id,
        q_type=QuestionType.mcq_single,
        origin=QuestionOrigin.curated,
        status=QuestionStatus.approved,
        difficulty=Difficulty.medium,
        stem=stem,
        correct_explanation="",
    )
    session.add(q)
    await session.flush()
    for i, label in enumerate(("A", "B")):
        session.add(
            QuestionOption(
                question_id=q.id,
                label=label,
                text=f"{label} option",
                is_correct=(i == 0),
                display_order=i + 1,
            )
        )
    await session.flush()
    return q


@pytest.mark.asyncio
async def test_an_institutes_questions_never_reach_the_platform_pool(
    session: AsyncSession,
) -> None:
    """The customer's intellectual property must not leak to their competitor,
    nor to a self-serve student who pays nobody.

    This is the single most important assertion in the feature. A student
    drawing a self-serve paper passes no organisation, and must see only the
    platform's own questions.
    """
    chapter = await _syllabus(session)
    concept_id = (await session.execute(__import__("sqlalchemy").select(Concept.id))).scalar_one()

    org_a = Organisation(name="A", slug="a", is_active=True)
    org_b = Organisation(name="B", slug="b", is_active=True)
    session.add_all([org_a, org_b])
    await session.flush()

    await _question(session, concept_id, None, "platform question")
    await _question(session, concept_id, org_a.id, "A's private question")
    await _question(session, concept_id, org_b.id, "B's private question")

    platform = await draw_questions(
        session, [ChapterDraw(chapter.id, 3)], salt="s", allow_shortfall=True
    )
    assert [q.stem for q in platform] == ["platform question"]

    seen_by_a = await draw_questions(
        session,
        [ChapterDraw(chapter.id, 3)],
        salt="s",
        allow_shortfall=True,
        organisation_id=org_a.id,
    )
    stems = {q.stem for q in seen_by_a}
    assert "A's private question" in stems
    assert "platform question" in stems
    assert "B's private question" not in stems


@pytest.mark.asyncio
async def test_availability_counts_what_the_caller_can_actually_draw(
    session: AsyncSession,
) -> None:
    """The count is shown *before* a paper is offered, so a teacher never
    discovers the shortfall at publish time. It has to use the same filter as
    the draw or it is worse than no number at all."""
    chapter = await _syllabus(session)
    concept_id = (await session.execute(__import__("sqlalchemy").select(Concept.id))).scalar_one()
    org = Organisation(name="A", slug="a", is_active=True)
    session.add(org)
    await session.flush()

    await _question(session, concept_id, None, "platform")
    await _question(session, concept_id, org.id, "theirs")

    assert (await available_by_chapter(session))[chapter.id] == 1
    assert (await available_by_chapter(session, org.id))[chapter.id] == 2


@pytest.mark.asyncio
async def test_a_teachers_own_paper_keeps_the_order_they_wrote_it_in(
    session: AsyncSession,
) -> None:
    """A teacher who put the easy opener first did it on purpose. The bank draw
    earns the right to reorder because it composed the paper; this did not."""
    await _syllabus(session)
    concept_id = (await session.execute(__import__("sqlalchemy").select(Concept.id))).scalar_one()
    org = Organisation(name="A", slug="a", is_active=True)
    session.add(org)
    await session.flush()

    ids = [
        (await _question(session, concept_id, org.id, f"question {i}")).id for i in range(5)
    ]
    reversed_ids = list(reversed(ids))

    mock = await build_paper(
        session,
        title="Their paper",
        draws=[],
        question_ids=reversed_ids,
        salt="anything",
        organisation_id=org.id,
    )
    from app.db.models import MockTestQuestion

    rows = (
        (
            await session.execute(
                __import__("sqlalchemy")
                .select(MockTestQuestion)
                .where(MockTestQuestion.mock_test_id == mock.id)
                .order_by(MockTestQuestion.display_order)
            )
        )
        .scalars()
        .all()
    )
    assert [r.question_id for r in rows] == reversed_ids


@pytest.mark.asyncio
async def test_one_institute_cannot_build_a_paper_from_anothers_questions(
    session: AsyncSession,
) -> None:
    """Even with the ids in hand. Guessing a uuid is unlikely; a support engineer
    pasting the wrong list is not."""
    await _syllabus(session)
    concept_id = (await session.execute(__import__("sqlalchemy").select(Concept.id))).scalar_one()
    org_a = Organisation(name="A", slug="a", is_active=True)
    org_b = Organisation(name="B", slug="b", is_active=True)
    session.add_all([org_a, org_b])
    await session.flush()

    theirs = await _question(session, concept_id, org_b.id, "B's question")
    mine = await _question(session, concept_id, org_a.id, "A's question")

    from app.shared.paper_builder import fetch_questions_in_order

    got = await fetch_questions_in_order(
        session, [mine.id, theirs.id], organisation_id=org_a.id
    )
    assert [q.id for q in got] == [mine.id]
