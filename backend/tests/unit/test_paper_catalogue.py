"""Paper composition — the arithmetic a student's score depends on.

A generated paper makes two silent promises: it contains the number of
questions it advertised, and it samples the syllabus the way NEET does. Both
are arithmetic, both are invisible when wrong, and both change what a score
means. A 90-question paper that quietly contains 88, or one that gives Ecology
the same airtime as The Living World, produces a number the student will
compare against a real NEET score — and the comparison will be wrong.
"""

from __future__ import annotations

import uuid

from app.modules.assessment.paper_catalogue import allocate


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i + 1) for i in range(n)]


def test_the_parts_sum_to_exactly_the_whole() -> None:
    """Plain rounding loses or gains a question or two. Largest-remainder does
    not, which is why the allocation isn't just `round(total * share)`."""
    ids = _ids(32)
    weights = {cid: (i % 5) * 4 + 4 for i, cid in enumerate(ids)}
    caps = dict.fromkeys(ids, 300)
    for total in (45, 90, 180, 7, 13):
        alloc = allocate(weights, total, caps)
        assert sum(alloc.values()) == total, f"{total} questions requested"


def test_a_heavier_chapter_gets_more_questions() -> None:
    """The point of a full-length mock is rehearsing the real distribution. An
    even split would tell a student their weakest 20-mark chapter matters as
    much as a 4-mark one."""
    a, b = _ids(2)
    alloc = allocate({a: 20, b: 4}, 60, {a: 300, b: 300})
    assert alloc[a] > alloc[b]
    # 20:4 is 5:1, so roughly 50 against 10.
    assert 45 <= alloc[a] <= 55


def test_a_chapter_that_runs_out_hands_its_share_to_the_others() -> None:
    """A thin chapter must not shrink the paper — the student asked for 90."""
    a, b = _ids(2)
    alloc = allocate({a: 20, b: 20}, 90, {a: 10, b: 300})
    assert alloc[a] == 10
    assert sum(alloc.values()) == 90


def test_no_chapter_is_ever_asked_for_more_than_it_has() -> None:
    """Exceeding a cap is what turns into "insufficient_questions" at build
    time — after the student pressed Start."""
    ids = _ids(6)
    weights = dict.fromkeys(ids, 10)
    caps = {cid: 3 for cid in ids}
    alloc = allocate(weights, 90, caps)
    assert all(alloc[cid] <= caps[cid] for cid in alloc)
    # Everything is capped, so the paper is as big as it can honestly be.
    assert sum(alloc.values()) == 18


def test_chapters_with_no_questions_are_left_out_entirely() -> None:
    a, b = _ids(2)
    alloc = allocate({a: 20, b: 20}, 40, {a: 300, b: 0})
    assert b not in alloc
    assert alloc[a] == 40


def test_asking_for_nothing_returns_nothing() -> None:
    a = _ids(1)[0]
    assert allocate({a: 20}, 0, {a: 300}) == {}
    assert allocate({}, 90, {}) == {}
