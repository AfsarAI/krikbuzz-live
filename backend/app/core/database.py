"""Async SQLAlchemy 2.0 database engine, session management, and readiness probe."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import Settings

logger = logging.getLogger(__name__)

# Deterministic constraint names ensure clean, reversible Alembic migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Shared declarative base for all future ORM domain models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    """Reusable UTC created_at / updated_at columns for domain tables."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


@dataclass(frozen=True, slots=True)
class DatabaseHealthResult:
    """Structured outcome of a live database connectivity probe."""

    ok: bool
    latency_ms: float | None = None
    alembic_revision: str | None = None
    error: str | None = None


class DatabaseManager:
    """Owns the SQLAlchemy async engine and session factory lifecycle."""

    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args={"timeout": settings.db_connect_timeout_seconds},
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield a scoped async session, rolling back automatically on failure."""
        async with self.session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    async def check_health(self) -> DatabaseHealthResult:
        """Verify live PostgreSQL connectivity via SELECT 1 and inspect migration state."""
        started = time.perf_counter()
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                alembic_revision: str | None = None
                has_alembic = await conn.scalar(
                    text("SELECT to_regclass('public.alembic_version')")
                )
                if has_alembic is not None:
                    alembic_revision = await conn.scalar(
                        text("SELECT version_num FROM alembic_version LIMIT 1")
                    )
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            return DatabaseHealthResult(
                ok=True,
                latency_ms=latency_ms,
                alembic_revision=alembic_revision,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.warning("Database readiness check failed: %s", exc.__class__.__name__)
            return DatabaseHealthResult(
                ok=False,
                latency_ms=latency_ms,
                error="Database connectivity check failed",
            )

    async def dispose(self) -> None:
        """Close all pooled database connections cleanly."""
        await self.engine.dispose()
