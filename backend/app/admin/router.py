"""Minimal administrator-only status route proving end-to-end server RBAC."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import require_admin
from app.auth.models import User
from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.dependencies import get_app_settings, get_db_manager

router = APIRouter(prefix="/api/admin", tags=["admin"])


class AdminStatusResponse(BaseModel):
    """Server-verified admin session and real database readiness snapshot."""

    status: Literal["ok", "degraded"]
    user_id: uuid.UUID
    email: str
    role: Literal["admin"]
    environment: str
    database_status: Literal["ok", "error"]
    alembic_revision: str | None
    simulator_status: Literal["not_configured"]


@router.get(
    "/status",
    response_model=AdminStatusResponse,
    summary="Verify admin access and operational status",
    description=(
        "Protected by server-side `require_admin` dependency (fresh DB role check). "
        "Returns HTTP 401 when unauthenticated and HTTP 403 for fan accounts."
    ),
)
async def get_admin_status(
    admin_user: User = Depends(require_admin),
    settings: Settings = Depends(get_app_settings),
    db: DatabaseManager = Depends(get_db_manager),
) -> AdminStatusResponse:
    db_health = await db.check_health()
    return AdminStatusResponse(
        status="ok" if db_health.ok else "degraded",
        user_id=admin_user.id,
        email=admin_user.email,
        role="admin",
        environment=settings.environment,
        database_status="ok" if db_health.ok else "error",
        alembic_revision=db_health.alembic_revision,
        simulator_status="not_configured",
    )
