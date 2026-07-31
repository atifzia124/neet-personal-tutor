"""FastAPI application factory and wiring (interface edge — Phase 2 §4.1).

Responsibilities kept here and nowhere else:
  - build the DI container on startup, dispose on shutdown (lifespan)
  - install middleware (correlation id, CORS)
  - register the structured-error -> HTTP mapping
  - mount module routers under the versioned API prefix
  - expose liveness/readiness health checks
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.container import Container
from app.core.errors import AppError
from app.core.logging import configure_logging, correlation_id_ctx, get_logger

_log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    configure_logging(level=settings.log_level, json_output=settings.log_json)
    container = Container(settings)
    await container.startup()
    app.state.container = container
    _log.info("app_startup", env=settings.app_env, name=settings.app_name)
    try:
        yield
    finally:
        await container.shutdown()
        _log.info("app_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        version="0.1.0",
        docs_url="/docs",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings

    # ---- Middleware ----
    @app.middleware("http")
    async def correlation_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        cid = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
        token = correlation_id_ctx.set(cid)
        try:
            response = await call_next(request)
        finally:
            correlation_id_ctx.reset(token)
        response.headers["X-Correlation-ID"] = cid
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ---- Exception handling: domain/app errors -> consistent problem responses ----
    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        if exc.http_status >= 500:
            _log.error("app_error", code=exc.code, category=exc.category.value, message=exc.message)
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        _log.error("unhandled_error", error=str(exc), error_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "category": "internal",
                               "message": "An unexpected error occurred", "details": {}}},
        )

    # ---- Health checks ----
    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness: process is up."""
        return {"status": "ok"}

    @app.get("/ready", tags=["ops"])
    async def ready(request: Request) -> dict[str, str]:
        """Readiness: dependencies reachable (extended per-store in later phases)."""
        _ = request.app.state.container  # container built => wiring succeeded
        return {"status": "ready"}

    # ---- Module routers ----
    _register_routers(app, settings)
    return app


def _register_routers(app: FastAPI, settings: Settings) -> None:
    from app.modules.admin.ops_router import router as admin_ops_router
    from app.modules.admin.router import router as admin_router
    from app.modules.admin.scheduled_test_router import router as admin_scheduled_router
    from app.modules.analytics.router import router as analytics_router
    from app.modules.assessment.cbt_router import router as cbt_router
    from app.modules.assessment.notebook_router import router as notebook_router
    from app.modules.assessment.router import router as assessment_router
    from app.modules.auth.router import router as auth_router
    from app.modules.content.interface.router import router as content_router
    from app.modules.feedback.router import admin_router as feedback_admin_router
    from app.modules.feedback.router import router as feedback_router
    from app.modules.institute.console_router import router as institute_console_router
    from app.modules.institute.content_router import router as institute_content_router
    from app.modules.institute.notice_router import router as institute_notice_router
    from app.modules.institute.question_router import router as institute_question_router
    from app.modules.institute.router import router as institute_router
    from app.modules.learning.router import router as tutor_router
    from app.modules.notification.router import router as notification_router
    from app.modules.parent.router import router as parent_router
    from app.modules.planner.router import router as planner_router
    from app.modules.progress.router import router as progress_router
    from app.modules.reader.router import router as reader_router
    from app.modules.revision.router import router as revision_router
    from app.modules.student.insight_router import router as student_insight_router
    from app.modules.student.router import router as student_router

    for router in (
        auth_router,
        student_router,
        student_insight_router,
        content_router,
        tutor_router,
        assessment_router,
        cbt_router,
        notebook_router,
        revision_router,
        planner_router,
        reader_router,
        progress_router,
        analytics_router,
        notification_router,
        feedback_router,
        feedback_admin_router,
        parent_router,
        admin_router,
        admin_ops_router,
        admin_scheduled_router,
        institute_router,
        institute_content_router,
        institute_question_router,
        institute_console_router,
        institute_notice_router,
    ):
        app.include_router(router, prefix=settings.api_v1_prefix)


app = create_app()
