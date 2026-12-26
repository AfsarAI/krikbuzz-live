"""FastAPI application factory for Krikbuzz Live."""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.admin.router import router as admin_router
from app.ai.provider import LLMOrchestrator
from app.ai.router import router as ai_router
from app.ai.worker import AIWorker
from app.auth.router import router as auth_router
from app.chat.moderation import TwoLayerChatModerator
from app.chat.router import router as chat_router
from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import PasswordService
from app.health.router import router as health_router
from app.matches.router import router as matches_router
from app.predictions.router import router as predictions_router
from app.realtime.broker import InMemoryBroker
from app.realtime.hub import WebSocketHub
from app.realtime.router import router as realtime_router
from app.simulator.router import router as simulator_router
from app.simulator.service import SimulatorManager

logger = logging.getLogger(__name__)


def _resolve_jwt_secret(settings: Settings) -> str:
    if settings.jwt_secret:
        return settings.jwt_secret
    # Production/staging reject blank secrets in Settings validation.
    # In dev/test, generate a CSPRNG secret per process rather than hardcoding a weak value.
    logger.warning(
        "JWT_SECRET is not set (environment=%s); generated an ephemeral random secret "
        "for this process. Set JWT_SECRET in .env to persist sessions across restarts.",
        settings.environment,
    )
    return secrets.token_hex(32)


def _create_lifespan(
    settings: Settings,
    db_manager: DatabaseManager,
    password_service: PasswordService,
    rate_limiter: SlidingWindowRateLimiter,
    jwt_secret: str,
    broker: InMemoryBroker,
    ws_hub: WebSocketHub,
    simulator: SimulatorManager,
    chat_moderator: TwoLayerChatModerator,
    llm_orchestrator: LLMOrchestrator,
    ai_worker: AIWorker,
):
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.db = db_manager
        app.state.password_service = password_service
        app.state.rate_limiter = rate_limiter
        app.state.jwt_secret = jwt_secret
        app.state.broker = broker
        app.state.ws_hub = ws_hub
        app.state.simulator = simulator
        app.state.chat_moderator = chat_moderator
        app.state.llm_orchestrator = llm_orchestrator
        app.state.ai_worker = ai_worker
        logger.info(
            "Starting %s v%s (environment=%s)",
            settings.app_name,
            __version__,
            settings.environment,
        )
        if settings.redis_url.strip() and isinstance(broker, InMemoryBroker):
            logger.warning(
                "REDIS_URL is configured, but InMemoryBroker is active (Redis Pub/Sub "
                "is not yet implemented). Run with a single worker (--workers 1) until "
                "the Redis broker is enabled."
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
        ai_worker.start()
        if settings.demo_simulator_enabled:
            simulator.start(settings.demo_match_id)
        try:
            yield
        finally:
            await simulator.shutdown()
            await ai_worker.shutdown()
            await db_manager.dispose()
            logger.info("Shutdown complete; simulator, AI worker, and database pool stopped.")

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the modular FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    db_manager = DatabaseManager(resolved_settings)
    password_service = PasswordService(
        memory_cost_kib=resolved_settings.argon2_memory_cost_kib,
        max_concurrency=resolved_settings.argon2_max_concurrency,
    )
    rate_limiter = SlidingWindowRateLimiter()
    jwt_secret = _resolve_jwt_secret(resolved_settings)
    broker = InMemoryBroker()
    ws_hub = WebSocketHub(
        db=db_manager,
        broker=broker,
        send_queue_size=resolved_settings.ws_send_queue_size,
        max_buffer_size=resolved_settings.ws_replay_buffer_size,
        replay_chunk_size=resolved_settings.ws_replay_chunk_size,
        heartbeat_interval_seconds=resolved_settings.ws_heartbeat_interval_seconds,
        send_timeout_seconds=resolved_settings.ws_send_timeout_seconds,
        max_connections_per_ip=resolved_settings.ws_max_connections_per_ip,
    )
    provider_order = tuple(
        item.strip() for item in resolved_settings.ai_provider_order.split(",") if item.strip()
    )
    llm_orchestrator = LLMOrchestrator(
        groq_api_key=resolved_settings.groq_api_key,
        gemini_api_key=resolved_settings.gemini_api_key,
        openrouter_api_key=resolved_settings.openrouter_api_key,
        groq_model=resolved_settings.ai_groq_model,
        gemini_model=resolved_settings.ai_gemini_model,
        openrouter_model=resolved_settings.ai_openrouter_model,
        provider_order=provider_order or ("groq", "gemini", "openrouter"),
    )
    ai_worker = AIWorker(
        db=db_manager,
        broker=broker,
        orchestrator=llm_orchestrator,
        max_queue_size=resolved_settings.ai_queue_size,
        commentary_timeout_seconds=resolved_settings.ai_commentary_timeout_seconds,
        summary_timeout_seconds=resolved_settings.ai_summary_timeout_seconds,
    )
    simulator = SimulatorManager(
        db=db_manager,
        broker=broker,
        managed_match_id=resolved_settings.demo_match_id,
        ai_worker=ai_worker,
        ai_commentary_enabled=resolved_settings.ai_commentary_enabled,
        has_viewers=lambda mid: ws_hub.active_connection_count(mid) > 0,
    )
    chat_moderator = TwoLayerChatModerator(
        provider=resolved_settings.chat_moderation_provider,
        groq_api_key=resolved_settings.groq_api_key,
        gemini_api_key=resolved_settings.gemini_api_key,
        model=resolved_settings.chat_moderation_model,
        timeout_seconds=resolved_settings.chat_moderation_timeout_seconds,
        fail_closed=resolved_settings.chat_moderation_fail_closed,
    )

    docs_url = "/docs" if resolved_settings.enable_docs else None
    redoc_url = "/redoc" if resolved_settings.enable_docs else None
    openapi_url = "/openapi.json" if resolved_settings.enable_docs else None

    application = FastAPI(
        title=resolved_settings.app_name,
        version=__version__,
        description=(
            "Modular backend for Krikbuzz Live — a real-time cricket match centre "
            "with authentication, RBAC, deterministic scoring, WebSocket replay, and AI."
        ),
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=_create_lifespan(
            resolved_settings,
            db_manager,
            password_service,
            rate_limiter,
            jwt_secret,
            broker,
            ws_hub,
            simulator,
            chat_moderator,
            llm_orchestrator,
            ai_worker,
        ),
    )

    # Pre-populate state for direct ASGI invocations where lifespan may be bypassed in tests.
    application.state.settings = resolved_settings
    application.state.db = db_manager
    application.state.password_service = password_service
    application.state.rate_limiter = rate_limiter
    application.state.jwt_secret = jwt_secret
    application.state.broker = broker
    application.state.ws_hub = ws_hub
    application.state.simulator = simulator
    application.state.chat_moderator = chat_moderator
    application.state.llm_orchestrator = llm_orchestrator
    application.state.ai_worker = ai_worker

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

    # Implemented routers
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(admin_router)
    application.include_router(matches_router)
    application.include_router(simulator_router)
    application.include_router(realtime_router)
    application.include_router(predictions_router)
    application.include_router(chat_router)
    application.include_router(ai_router)

    # Planned future vertical slices:
    # application.include_router(notifications_router) # /api/push/*

    return application


app = create_app()
