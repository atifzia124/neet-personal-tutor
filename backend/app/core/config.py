"""Typed application configuration (12-factor: all config from the environment).

A single frozen `Settings` object is the only place environment variables are
read. Everything else receives configuration via dependency injection, never by
reaching into `os.environ` directly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", frozen=True
    )

    # ---- Application ----
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "Aarambh"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = False

    # ---- Product scope (biology-beta) ----
    # Comma-separated NEET subjects the product exposes. Biology-only for the beta;
    # widen to "biology,physics,chemistry" post-PMF. Governs seeding + what students
    # can see/practice, without deleting the other subjects' code.
    enabled_subjects: str = "biology"

    # ---- Security ----
    jwt_secret_key: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    verify_token_expire_hours: int = 48
    reset_token_expire_minutes: int = 30
    # Dev/beta convenience: auto-activate accounts without an email round-trip.
    # MUST be False in production so email verification is enforced.
    auth_auto_verify: bool = True

    # ---- Institute content storage ----
    # Where uploaded study material lands. Local disk for now, behind
    # `app.shared.storage.Storage` so object storage is an adapter swap rather
    # than a rewrite. Keep this OUT of any static mount: files are streamed
    # through an authenticated route that checks the caller's institute first.
    content_storage_dir: str = "./var/content"

    # ---- Email ----
    email_from: str = "Aarambh <no-reply@aarambh.app>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    frontend_base_url: str = "http://localhost:3000"

    # ---- Rate limits (fixed window) ----
    login_rate_limit_per_min: int = 10
    register_rate_limit_per_hour: int = 20
    tutor_rate_limit_per_min: int = 20

    # ---- CORS ----
    cors_origins: str = "http://localhost:3000"

    # ---- Database ----
    # Full DSN override (e.g. sqlite+aiosqlite:///./aarambh.db). When unset, a
    # PostgreSQL DSN is assembled from the discrete parts below.
    database_url_override: str | None = None

    # ---- PostgreSQL ----
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "aarambh"
    postgres_password: str = "aarambh"
    postgres_db: str = "aarambh"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # ---- Redis ----
    redis_url: str = "redis://localhost:6379/0"

    # ---- External services ----
    qdrant_url: str = "http://localhost:6333"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "aarambh"
    litellm_base_url: str = "http://localhost:4000"
    llm_api_key: str = "change-me"

    # ---- AI ----
    # "mock" = deterministic grounded provider (no API key required);
    # "openai" = OpenAI-compatible endpoint via litellm_base_url + llm_api_key.
    ai_provider: Literal["mock", "openai"] = "mock"

    # ---- Freemium limits (per day, free tier) ----
    free_tutor_messages_per_day: int = 10
    free_practice_questions_per_day: int = 30

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy DSN: explicit override wins, else Postgres parts.

        Managed hosts (Railway/Render/Heroku) expose a `postgres://` or
        `postgresql://` URL; SQLAlchemy's async engine needs the `+asyncpg`
        driver, so normalise it here — the platform's DATABASE_URL works as-is.
        """
        if self.database_url_override:
            url = self.database_url_override
            if url.startswith("postgres://"):
                return "postgresql+asyncpg://" + url[len("postgres://"):]
            if url.startswith("postgresql://"):
                return "postgresql+asyncpg://" + url[len("postgresql://"):]
            return url
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def enabled_subjects_list(self) -> list[str]:
        return [s.strip().lower() for s in self.enabled_subjects.split(",") if s.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached singleton. Injected as a FastAPI dependency elsewhere."""
    return Settings()
