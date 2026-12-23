"""Reusable FastAPI dependencies for accessing shared infrastructure."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import PasswordService


def get_app_settings(request: Request) -> Settings:
    """Return the Settings instance attached to the FastAPI app state."""
    return request.app.state.settings


def get_db_manager(request: Request) -> DatabaseManager:
    """Return the DatabaseManager attached to the FastAPI app state."""
    return request.app.state.db


def get_password_service(request: Request) -> PasswordService:
    """Return the app-scoped PasswordService (bounded Argon2id semaphore)."""
    return request.app.state.password_service


def get_jwt_secret(request: Request) -> str:
    """Return the resolved runtime JWT signing secret."""
    return request.app.state.jwt_secret


def get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Return the app-scoped sliding-window rate limiter."""
    return request.app.state.rate_limiter


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a per-request async SQLAlchemy session from the app pool."""
    db: DatabaseManager = request.app.state.db
    async for session in db.session():
        yield session
