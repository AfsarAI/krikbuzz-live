"""Unit tests for centralized error envelope and secret log redaction."""

from __future__ import annotations

import logging

from fastapi import status
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import JsonLogFormatter
from app.main import create_app


async def test_app_error_returns_standard_envelope(test_settings: Settings) -> None:
    app = create_app(test_settings)

    @app.get("/_test/app-error")
    async def raise_app_error() -> None:
        raise AppError(
            code="PREDICTION_LOCKED",
            message="Over has already started",
            status_code=status.HTTP_409_CONFLICT,
            details={"over": 2},
        )

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/_test/app-error")
    finally:
        await app.state.db.dispose()

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Over has already started",
        "error": {
            "code": "PREDICTION_LOCKED",
            "message": "Over has already started",
            "details": {"over": 2},
        },
    }


async def test_unknown_route_returns_standard_404_envelope(test_settings: Settings) -> None:
    app = create_app(test_settings)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/api/does-not-exist")
    finally:
        await app.state.db.dispose()

    assert response.status_code == 404
    body = response.json()
    assert body["detail"] == "Not Found"
    assert body["error"]["code"] == "NOT_FOUND"


def test_json_log_formatter_redacts_secrets() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "Authorization: Bearer abc.def.ghi token=supersecret "
            "dsn=postgresql+asyncpg://user:mypassword@db:5432/krikbuzz"
        ),
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)

    assert "abc.def.ghi" not in rendered
    assert "supersecret" not in rendered
    assert "mypassword" not in rendered
    assert "[REDACTED]" in rendered
