"""Composition root / dependency-injection container.

Wires concrete infrastructure implementations to the ports (interfaces) declared
by the domain layer. This is the ONLY place that knows about both abstractions
and their implementations — everything else depends on abstractions (SOLID DIP).
Constructed once at startup and attached to the FastAPI app state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings
from app.core.database import Database
from app.core.email import ConsoleEmailSender, EmailSender, SmtpEmailSender
from app.core.events import EventBus
from app.core.rate_limit import InMemoryRateLimiter, RateLimiter

if TYPE_CHECKING:
    from app.modules.ai.provider import AIProvider


class Container:
    """Application-wide singletons and factories.

    Kept intentionally lightweight (no third-party DI framework): the surface is
    small, explicit, and fully type-checked. Per-request, scoped dependencies
    (like a DB session) are provided by FastAPI's dependency system, not here.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database = Database(settings)
        self.event_bus = EventBus()
        self.ai: AIProvider = self._build_ai_provider(settings)
        self.email: EmailSender = self._build_email_sender(settings)
        # In-memory limiter is fine for a single-instance beta; swap to
        # RedisRateLimiter(redis) when running multiple API replicas.
        self.rate_limiter: RateLimiter = InMemoryRateLimiter()

    @staticmethod
    def _build_email_sender(settings: Settings) -> EmailSender:
        if settings.smtp_host and settings.smtp_user:
            return SmtpEmailSender(
                settings.smtp_host,
                settings.smtp_port,
                settings.smtp_user,
                settings.smtp_password,
                settings.email_from,
            )
        return ConsoleEmailSender()

    @staticmethod
    def _build_ai_provider(settings: Settings) -> AIProvider:
        # Composition root is the one place allowed to know concrete providers.
        from app.core.logging import get_logger

        log = get_logger(__name__)
        if settings.ai_provider == "openai":
            if settings.llm_api_key not in ("", "change-me"):
                from app.modules.ai.openai_provider import OpenAIProvider

                log.info(
                    "ai_provider_selected", provider="openai", base_url=settings.litellm_base_url
                )
                return OpenAIProvider(settings.litellm_base_url, settings.llm_api_key)
            # Requested a real LLM but no key yet — fall back to mock so the app
            # still runs, and make the reason obvious in the logs.
            log.warning(
                "ai_provider_fallback_to_mock",
                reason="AI_PROVIDER=openai but LLM_API_KEY is unset/placeholder — "
                "set a real key to enable the live tutor + question generation.",
            )
        from app.modules.ai.mock_provider import MockAIProvider

        return MockAIProvider()

    async def startup(self) -> None:
        """Register cross-module event subscriptions and warm connections.

        As modules come online in later phases they register their handlers here,
        e.g. progress/revision/analytics subscribing to AttemptCompleted.
        """

    async def shutdown(self) -> None:
        await self.database.dispose()
