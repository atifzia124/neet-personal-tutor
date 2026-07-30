"""One place for the naive-vs-aware datetime problem.

SQLite hands back naive datetimes; PostgreSQL hands back aware ones. Comparing
the two raises `TypeError`, and the comparisons in this codebase are mostly
inside exam-window checks — so the failure lands on a student pressing Start,
on Postgres, having passed every SQLite test.

This existed as a private `_aware` in three modules before it lived here. Three
copies of a subtle fix is how a fourth call site gets written without it.
"""

from __future__ import annotations

from datetime import datetime, timezone


def as_utc(value: datetime) -> datetime:
    """Attach UTC to a naive datetime; leave an aware one alone."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def as_utc_or_none(value: datetime | None) -> datetime | None:
    return None if value is None else as_utc(value)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
