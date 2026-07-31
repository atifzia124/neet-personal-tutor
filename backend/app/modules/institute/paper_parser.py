"""Reading a teacher's own question paper.

An institute that has been writing its own papers for eleven years will not
adopt a tool that says "use our questions instead". So this module exists to
take theirs — and the hard part is not parsing, it is **being honest about what
it could not work out**.

Three failures matter, in this order:

1. **A wrong answer key is taught to the whole batch as fact.** It is the
   failure that destroys trust in one afternoon, and unlike a crash nobody
   notices it until a student argues. So the key is always read back for a
   spot-check, and a row whose key does not resolve is flagged rather than
   guessed.
2. **An untagged question can be scored but never diagnosed.** Every analytic in
   the product — weak chapters, marks at risk, a student's weak areas — groups
   by chapter. A paper that scores 90 and diagnoses nothing looks like it
   worked. So tagging is attempted, given a confidence, and low confidence is
   surfaced rather than silently accepted.
3. **A question with two identical options, or none marked correct, is a
   scoring bug waiting to happen.** Cheap to detect, so detected.

Nothing here writes to the database. It turns text into a reviewed list, and
the review is the product.

Format: CSV or TSV, with a header row. Column names are matched loosely because
a teacher's spreadsheet says "Question", "Q", "question text" or "Stem"
depending on who made it, and refusing the file over a header is how a pilot
dies on the first afternoon.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

# ------------------------------------------------------------------ columns
# Each canonical field, and the header spellings seen in the wild. Matching is
# case-insensitive and ignores spaces, underscores and punctuation.
_ALIASES: dict[str, tuple[str, ...]] = {
    "stem": ("question", "questions", "q", "questiontext", "stem", "problem"),
    "a": ("a", "optiona", "option1", "opt1", "choicea", "1"),
    "b": ("b", "optionb", "option2", "opt2", "choiceb", "2"),
    "c": ("c", "optionc", "option3", "opt3", "choicec", "3"),
    "d": ("d", "optiond", "option4", "opt4", "choiced", "4"),
    "answer": ("answer", "correct", "correctanswer", "key", "answerkey", "ans"),
    "explanation": ("explanation", "solution", "reason", "rationale", "why"),
    "chapter": ("chapter", "topic", "unit", "lesson"),
    "difficulty": ("difficulty", "level", "hardness"),
}

_LABELS = ("A", "B", "C", "D")
_DIFFICULTIES = {"easy": "easy", "medium": "medium", "moderate": "medium", "hard": "hard"}


def _normalise(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.strip().lower())


def _map_columns(headers: list[str]) -> dict[str, int]:
    """Header name → column index, for the columns we recognise."""
    found: dict[str, int] = {}
    for i, raw in enumerate(headers):
        key = _normalise(raw)
        for canonical, spellings in _ALIASES.items():
            if canonical in found:
                continue
            if key in spellings:
                found[canonical] = i
                break
    return found


def _sniff(text: str) -> str:
    """Tab or comma. Counted over the header only — a comma inside a question
    stem is far more common than a tab, so counting the whole file would call a
    tab-separated file comma-separated."""
    first = text.splitlines()[0] if text.splitlines() else ""
    return "\t" if first.count("\t") > first.count(",") else ","


# -------------------------------------------------------------------- result
@dataclass
class ParsedQuestion:
    """One row, as read, with everything we could not settle attached to it."""

    line: int
    stem: str
    options: list[str]
    answer_index: int | None
    explanation: str | None = None
    chapter_hint: str | None = None
    difficulty: str = "medium"

    # Resolved by the caller against the real syllabus, not here.
    chapter_id: str | None = None
    chapter_title: str | None = None
    tag_confidence: str = "none"  # "high" | "low" | "none"

    problems: list[str] = field(default_factory=list)

    @property
    def answer_label(self) -> str | None:
        if self.answer_index is None or self.answer_index >= len(_LABELS):
            return None
        return _LABELS[self.answer_index]

    @property
    def needs_review(self) -> bool:
        """Anything a human must look at before this paper can be published."""
        return bool(self.problems) or self.tag_confidence != "high"

    @property
    def blocking(self) -> bool:
        """Cannot be published at all, however much the teacher insists."""
        return any(p in _BLOCKING for p in self.problems)


# Problems that make a question unscoreable, as opposed to merely suspect.
NO_ANSWER = "No answer is marked."
ANSWER_NOT_AN_OPTION = "The answer does not match any option."
TOO_FEW_OPTIONS = "Fewer than two options."
EMPTY_STEM = "The question text is empty."
DUPLICATE_OPTIONS = "Two options are identical."
UNTAGGED = "Could not be matched to a chapter."

_BLOCKING = {NO_ANSWER, ANSWER_NOT_AN_OPTION, TOO_FEW_OPTIONS, EMPTY_STEM}


@dataclass
class ParseResult:
    questions: list[ParsedQuestion]
    skipped: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)

    @property
    def needs_review_count(self) -> int:
        return sum(1 for q in self.questions if q.needs_review)

    @property
    def blocking_count(self) -> int:
        return sum(1 for q in self.questions if q.blocking)


def _resolve_answer(raw: str, options: list[str]) -> int | None:
    """Read the key, whatever shape the teacher wrote it in.

    Accepts a label ("B", "b", "(b)", "Option B"), a 1-based number ("2"), or
    the answer text itself repeated. Returns None rather than guessing — a
    guessed key is the failure this whole module exists to prevent.
    """
    value = (raw or "").strip()
    if not value:
        return None

    letter = re.sub(r"[^a-dA-D]", "", value)
    if len(letter) == 1:
        idx = _LABELS.index(letter.upper())
        return idx if idx < len(options) else None

    digits = re.sub(r"[^0-9]", "", value)
    if digits and 1 <= int(digits) <= len(options):
        return int(digits) - 1

    lowered = value.casefold()
    for i, option in enumerate(options):
        if option.strip().casefold() == lowered:
            return i
    return None


def parse_paper(text: str) -> ParseResult:
    """Turn a pasted or uploaded sheet into reviewable questions."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return ParseResult(questions=[], missing_columns=["question"])

    reader = csv.reader(io.StringIO(text), delimiter=_sniff(text))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        return ParseResult(questions=[], missing_columns=["question"])

    columns = _map_columns(rows[0])
    required = ("stem", "a", "b")
    missing = [c for c in required if c not in columns]
    if missing:
        return ParseResult(questions=[], missing_columns=missing)

    def cell(row: list[str], key: str) -> str:
        i = columns.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    questions: list[ParsedQuestion] = []
    skipped: list[str] = []

    for line, row in enumerate(rows[1:], start=2):
        stem = cell(row, "stem")
        options = [cell(row, k) for k in ("a", "b", "c", "d")]
        options = [o for o in options if o]

        # A wholly empty row is a spreadsheet artefact, not a question. Say so
        # once rather than producing a flagged blank the teacher has to delete.
        if not stem and not options:
            continue

        answer_index = _resolve_answer(cell(row, "answer"), options)
        raw_difficulty = _normalise(cell(row, "difficulty"))

        q = ParsedQuestion(
            line=line,
            stem=stem,
            options=options,
            answer_index=answer_index,
            explanation=cell(row, "explanation") or None,
            chapter_hint=cell(row, "chapter") or None,
            difficulty=_DIFFICULTIES.get(raw_difficulty, "medium"),
        )

        if not stem:
            q.problems.append(EMPTY_STEM)
        if len(options) < 2:
            q.problems.append(TOO_FEW_OPTIONS)
        if answer_index is None:
            # Distinguish "nothing written" from "written but unmatchable",
            # because they need different things from the teacher.
            q.problems.append(NO_ANSWER if not cell(row, "answer") else ANSWER_NOT_AN_OPTION)
        seen = [o.strip().casefold() for o in options]
        if len(set(seen)) != len(seen):
            q.problems.append(DUPLICATE_OPTIONS)

        questions.append(q)

    if not questions:
        skipped.append("No question rows were found below the header.")
    return ParseResult(questions=questions, skipped=skipped)


# ------------------------------------------------------------------- tagging
# Words too common in biology writing to identify a chapter. Matching on these
# would tag every question to whichever chapter happens to say "cell" most.
_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "which", "are", "is",
    "was", "were", "has", "have", "not", "but", "its", "their", "they", "them",
    "what", "when", "where", "how", "why", "who", "does", "did", "can", "all",
    "following", "correct", "incorrect", "statement", "statements", "option",
    "options", "true", "false", "given", "above", "below", "among", "one",
    "two", "three", "four", "both", "none", "each", "such", "than", "then",
    "about", "into", "during", "between", "also", "may", "will", "would",
    "cell", "cells", "human", "plant", "plants", "animal", "animals", "body",
    "process", "type", "types", "part", "parts", "form", "forms", "called",
}

_WORD = re.compile(r"[a-z]{4,}")


def _terms(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.casefold()) if w not in _STOPWORDS}


@dataclass(frozen=True)
class ChapterRef:
    """A chapter as the matcher sees it.

    `keywords` is the chapter's concept names joined together. Matching on the
    title alone is far too weak — "Which organelle is the powerhouse of the
    cell?" shares no distinctive word with "Cell: The Unit of Life", so a
    title-only matcher leaves the most obvious question in the paper untagged.
    The concepts under a chapter are exactly the vocabulary its questions use.
    """

    id: str
    title: str
    number: int | None = None
    keywords: str = ""


def tag_to_chapter(question: ParsedQuestion, chapters: list[ChapterRef]) -> None:
    """Attach a chapter and say how sure we are, in place.

    Two routes:

    * **The teacher named it.** A `chapter` column that matches a title, or is
      a chapter number, wins outright and is high confidence — they know their
      paper better than any matcher.
    * **We guessed from the text.** Overlap between the question's distinctive
      words and the chapter's title and concept names. This is called *low*
      confidence even when it looks right, because the cost of a wrong tag is
      a weak-chapter list that quietly points a whole batch at the wrong
      revision.

    Nothing here fabricates a tag to make the numbers look complete. `none` is a
    real answer and the screen shows it as work for a human.
    """
    hint = (question.chapter_hint or "").strip()
    if hint:
        lowered = hint.casefold()
        for ch in chapters:
            if ch.title.casefold() == lowered or (
                ch.number is not None and hint.rstrip(".") == str(ch.number)
            ):
                question.chapter_id, question.chapter_title = ch.id, ch.title
                question.tag_confidence = "high"
                return
        # A named chapter that matches nothing is worse than no name: it means
        # the teacher believes it is tagged. Fall through to the guess, but the
        # confidence stays low so it lands in front of them.

    words = _terms(f"{question.stem} {' '.join(question.options)}")
    best: tuple[int, ChapterRef] | None = None
    for ch in chapters:
        score = len(words & _terms(f"{ch.title} {ch.keywords}"))
        if score and (best is None or score > best[0]):
            best = (score, ch)

    if best is None:
        question.tag_confidence = "none"
        question.problems.append(UNTAGGED)
        return
    question.chapter_id, question.chapter_title = best[1].id, best[1].title
    question.tag_confidence = "low"
