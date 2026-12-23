"""Shared pytest fixtures for backend unit, contract, and integration tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Isolated settings fixture pointing to an unreachable port for unit/contract tests."""
    return Settings(
        _env_file=None,
        environment="test",
        log_level="WARNING",
        cors_origins=["http://localhost:5173"],
        database_url="postgresql+asyncpg://krikbuzz:krikbuzz@127.0.0.1:59999/krikbuzz_unreached",
        db_connect_timeout_seconds=1,
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Async HTTPX client mounted directly on the FastAPI app."""
    app = create_app(test_settings)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client
    finally:
        await app.state.db.dispose()
