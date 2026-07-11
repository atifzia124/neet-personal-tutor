"""The versioned Prompt value object.

Immutable and hashable so a prompt version can be recorded on every AI call and
compared across eval runs. `version` is a human-readable, monotonic string —
convention: ``YYYY-MM-DD.N`` (date of change + Nth change that day).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Prompt:
    id: str
    version: str
    system: str
    model: str = "gpt-4o-mini"
    temperature: float = 0.2
    notes: str = ""

    @property
    def ref(self) -> str:
        """Stable identifier stored alongside every response: 'tutor@2025-07-08.1'."""
        return f"{self.id}@{self.version}"
