"""Reusable FastAPI dependencies for accessing shared infrastructure."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import DatabaseManager


def get_app_settings(request: Request) -> Settings:
    """Return the Settings instance attached to the FastAPI app state."""
    return request.app.state.settings


def get_db_manager(request: Request) -> DatabaseManager:
    """Return the DatabaseManager attached to the FastAPI app state."""
    return request.app.state.db


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a per-request async SQLAlchemy session from the app pool."""
    db: DatabaseManager = request.app.state.db
    async for session in db.session():
        yield session
