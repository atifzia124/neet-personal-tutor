"""Background worker entrypoint (same image as the API — Phase 2 ADR-9).

Consumes the Redis-backed event/job queue and runs async domain-event handlers
(progress/revision/analytics updates), plus scheduled jobs (partition creation,
revision reschedules) and the ingestion pipeline. Handlers are registered by
modules in later phases; this is the runnable skeleton.
"""

from __future__ import annotations

import asyncio

from app.core.config import get_settings
from app.core.container import Container
from app.core.logging import configure_logging, get_logger

_log = get_logger(__name__)


async def run() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)
    container = Container(settings)
    await container.startup()
    _log.info("worker_startup", env=settings.app_env)
    try:
        # Placeholder: block forever until shut down. Replaced by a real queue
        # consumer (Redis) in later phases.
        await asyncio.Event().wait()
    finally:
        await container.shutdown()


if __name__ == "__main__":
    asyncio.run(run())
