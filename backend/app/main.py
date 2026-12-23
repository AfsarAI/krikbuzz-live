"""FastAPI application factory for Krikbuzz Live."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.health.router import router as health_router

logger = logging.getLogger(__name__)


def _create_lifespan(settings: Settings, db_manager: DatabaseManager):
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.db = db_manager
        logger.info(
            "Starting %s v%s (environment=%s)",
            settings.app_name,
            __version__,
            settings.environment,
        )
        db_check = await db_manager.check_health()
        if db_check.ok:
            logger.info(
                "Database connection verified (latency_ms=%s, alembic_revision=%s)",
                db_check.latency_ms,
                db_check.alembic_revision or "none",
            )
        else:
            logger.warning(
                "Database not reachable at startup; /api/health/ready will report 503 "
                "until PostgreSQL becomes available."
            )
        try:
            yield
        finally:
            await db_manager.dispose()
            logger.info("Shutdown complete; database pool disposed.")

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the modular FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    db_manager = DatabaseManager(resolved_settings)

    docs_url = "/docs" if resolved_settings.enable_docs else None
    redoc_url = "/redoc" if resolved_settings.enable_docs else None
    openapi_url = "/openapi.json" if resolved_settings.enable_docs else None

    application = FastAPI(
        title=resolved_settings.app_name,
        version=__version__,
        description=(
            "Modular backend foundation for Krikbuzz Live — a real-time cricket match centre "
            "with deterministic scoring, gap-free WebSocket replay, fan engagement, and AI."
        ),
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=_create_lifespan(resolved_settings, db_manager),
    )

    # Pre-populate state for direct ASGI invocations where lifespan may be bypassed in tests.
    application.state.settings = resolved_settings
    application.state.db = db_manager

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials="*" not in resolved_settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def attach_request_context(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            response.headers["X-Request-ID"] = req_id
            logger.info(
                "%s %s -> %s (%.2f ms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(application)

    # Domain routers — register future vertical slices here:
    # application.include_router(auth_router)          # /api/auth/*
    # application.include_router(matches_router)       # /api/matches/*
    # application.include_router(simulator_router)     # /api/matches/:id/simulate
    # application.include_router(realtime_router)      # WS /ws
    # application.include_router(predictions_router)   # /api/matches/:id/predictions, /leaderboard
    # application.include_router(chat_router)          # /api/matches/:id/chat
    # application.include_router(ai_router)            # /api/matches/:id/ask
    # application.include_router(notifications_router) # /api/push/*
    application.include_router(health_router)

    return application


app = create_app()
