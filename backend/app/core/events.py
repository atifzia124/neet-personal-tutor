"""In-process domain event bus (Phase 2 §1.3, §4.2).

Producers publish typed events; subscribers react. In production the async
handlers are dispatched to a Redis-backed worker queue so they never block the
request path; the in-process bus here is the synchronous seam that both the API
and the worker share. This keeps modules decoupled — Assessment emits
`AttemptCompleted` without importing Progress, Revision, or Analytics.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TypeVar

from app.core.logging import get_logger

_log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """Base class for all domain events."""

    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


E = TypeVar("E", bound=DomainEvent)
Handler = Callable[[DomainEvent], Awaitable[None]]


class EventBus:
    """Minimal async pub/sub. Handler failures are logged, never swallowed silently,
    and never break the publisher (at-least-once semantics are added by the Redis
    queue in later phases)."""

    def __init__(self) -> None:
        self._handlers: dict[type[DomainEvent], list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Callable[[E], Awaitable[None]]) -> None:
        self._handlers[event_type].append(handler)  # type: ignore[arg-type]

    async def publish(self, event: DomainEvent) -> None:
        handlers = self._handlers.get(type(event), [])
        if not handlers:
            return
        results = await asyncio.gather(
            *(h(event) for h in handlers), return_exceptions=True
        )
        for handler, result in zip(handlers, results, strict=True):
            if isinstance(result, Exception):
                _log.error(
                    "event_handler_failed",
                    event=type(event).__name__,
                    handler=getattr(handler, "__name__", repr(handler)),
                    error=str(result),
                )
