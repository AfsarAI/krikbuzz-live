"""Response schemas for health and readiness endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class LivenessResponse(BaseModel):
    """Exact official liveness contract mandated by PROBLEM_STATEMENT.md."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"


class DatabaseCheck(BaseModel):
    """Live PostgreSQL connectivity check details."""

    status: Literal["ok", "error"]
    latency_ms: float | None = None
    alembic_revision: str | None = None
    error: str | None = None


class ModuleCheck(BaseModel):
    """Status placeholder for future subsystems not active in the foundation slice."""

    status: Literal["ok", "not_configured", "error"]


class ReadinessChecks(BaseModel):
    """Individual checks aggregated by `/api/health/ready`."""

    database: DatabaseCheck
    simulator: ModuleCheck


class ReadinessResponse(BaseModel):
    """Readiness probe payload reflecting real dependency connectivity."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    checks: ReadinessChecks
