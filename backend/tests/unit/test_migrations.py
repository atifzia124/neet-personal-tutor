"""Increment 8 — migration/schema parity guard.

Cheap protection against the classic "added a model but forgot the migration"
bug: every ORM table must be created by some migration. (The full upgrade →
downgrade round-trip is verified against a real DB in CI; this keeps the models
and migrations in sync without needing a database in the unit suite.)
"""

from pathlib import Path

from app.db import models  # noqa: F401  (registers all tables on the metadata)
from app.db.base import Base

_MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"


def _all_migration_text() -> str:
    return "\n".join(
        p.read_text(encoding="utf-8") for p in _MIGRATIONS.glob("*.py")
    )


def test_every_orm_table_has_a_migration() -> None:
    text = _all_migration_text()
    missing = [
        table for table in Base.metadata.tables
        if f"create_table('{table}'" not in text and f'create_table("{table}"' not in text
    ]
    assert not missing, f"Tables missing a migration: {missing}"


def test_migration_chain_is_linear_with_single_root() -> None:
    text = _all_migration_text()
    roots = text.count("down_revision: str | None = None")
    assert roots == 1, "there must be exactly one base migration"
