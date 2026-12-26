"""Integration tests verifying real PostgreSQL connectivity and Alembic readiness."""

from __future__ import annotations

import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.integration
async def test_readiness_with_live_postgres() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=os.getenv(
            "TEST_DATABASE_URL",
            "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
        ),
        db_connect_timeout_seconds=3,
    )
    app = create_app(settings)
    db_probe = await app.state.db.check_health()
    if not db_probe.ok:
        await app.state.db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/api/health/ready")
    finally:
        await app.state.db.dispose()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["database"]["status"] == "ok"
    assert isinstance(payload["checks"]["database"]["latency_ms"], float)
    assert payload["checks"]["database"]["alembic_revision"] == "20261226_0006"
    assert payload["checks"]["simulator"]["status"] == "not_configured"
