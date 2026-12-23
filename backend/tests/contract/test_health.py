"""Contract tests verifying exact official API requirements and middleware behavior."""

from __future__ import annotations

from httpx import AsyncClient


async def test_health_exact_contract(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert list(response.json().keys()) == ["status"]


async def test_health_sets_request_id_header(client: AsyncClient) -> None:
    response = await client.get("/api/health", headers={"X-Request-ID": "trace-123"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-123"


async def test_cors_allows_configured_origin(client: AsyncClient) -> None:
    response = await client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_readiness_returns_503_when_database_unreachable(client: AsyncClient) -> None:
    response = await client.get("/api/health/ready")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"]["status"] == "error"
    assert payload["checks"]["database"]["error"] == "Database connectivity check failed"
    assert payload["checks"]["simulator"]["status"] == "not_configured"
    # Ensure credentials / raw DSN are never leaked in error responses.
    assert "postgresql+asyncpg" not in response.text


async def test_openapi_docs_available(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/health" in paths
    assert "/api/health/ready" in paths
