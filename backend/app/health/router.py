"""Health and readiness HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app import __version__
from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.dependencies import get_app_settings, get_db_manager
from app.health.schemas import (
    DatabaseCheck,
    LivenessResponse,
    ModuleCheck,
    ReadinessChecks,
    ReadinessResponse,
)

router = APIRouter(prefix="/api", tags=["health"])


@router.get(
    "/health",
    response_model=LivenessResponse,
    summary="Liveness probe",
    description=(
        'Official contract endpoint. Returns exact JSON `{"status":"ok"}` '
        "when the API process is alive."
    ),
)
async def get_health() -> LivenessResponse:
    return LivenessResponse(status="ok")


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    description=(
        "Executes a real PostgreSQL `SELECT 1` check and returns HTTP 200 when ready "
        "or HTTP 503 when database connectivity fails."
    ),
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "Database connectivity check failed.",
        }
    },
)
async def get_readiness(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: DatabaseManager = Depends(get_db_manager),
) -> ReadinessResponse:
    db_result = await db.check_health()
    sim_status, sim_detail = request.app.state.simulator.get_health_status()

    overall_status = "ok" if db_result.ok else "degraded"
    if not db_result.ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status=overall_status,
        service="krikbuzz-live-api",
        version=__version__,
        environment=settings.environment,
        checks=ReadinessChecks(
            database=DatabaseCheck(
                status="ok" if db_result.ok else "error",
                latency_ms=db_result.latency_ms,
                alembic_revision=db_result.alembic_revision,
                error=db_result.error,
            ),
            simulator=ModuleCheck(status=sim_status, detail=sim_detail),
        ),
    )
