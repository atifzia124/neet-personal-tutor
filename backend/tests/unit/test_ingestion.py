"""Increment 2 — deterministic NCERT chunking."""

from app.modules.ai.ingestion import _checksum, chunk_text


def test_headings_become_their_own_chunks() -> None:
    text = "Cell Theory\n\nAll living organisms are composed of cells and products of cells."
    chunks = chunk_text(text)
    types = [t for t, _ in chunks]
    assert "heading" in types
    heading = next(txt for t, txt in chunks if t == "heading")
    assert heading == "Cell Theory"


def test_paragraphs_are_captured() -> None:
    text = "Intro paragraph one about cells. " * 5 + "\n\n" + "Second paragraph about nucleus. " * 5
    chunks = chunk_text(text)
    assert len(chunks) >= 1
    assert any("nucleus" in txt for _, txt in chunks)


def test_oversized_paragraph_is_split() -> None:
    big = "word " * 1000
    chunks = chunk_text(big)
    # No single chunk should blow far past the max token target.
    assert all(len(txt.split()) <= 430 for _, txt in chunks)
    assert len(chunks) >= 2


def test_checksum_is_stable_and_whitespace_insensitive_at_edges() -> None:
    assert _checksum("  hello world  ") == _checksum("hello world")
    assert _checksum("a") != _checksum("b")
