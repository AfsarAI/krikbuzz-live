"""Unit tests for typed configuration parsing and production security guards."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_cors_origins_parses_comma_separated_string() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173, https://krikbuzz.pages.dev/ ",
    )
    assert settings.cors_origins == ["http://localhost:5173", "https://krikbuzz.pages.dev"]


def test_cors_origins_parses_json_array() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins='["http://localhost:5173", "https://app.example.com"]',
    )
    assert settings.cors_origins == ["http://localhost:5173", "https://app.example.com"]


def test_database_url_requires_asyncpg_driver() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        Settings(_env_file=None, database_url="sqlite:///./local.db")


def test_production_requires_strong_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET is required"):
        Settings(
            _env_file=None,
            environment="production",
            cors_origins=["https://krikbuzz.pages.dev"],
            jwt_secret="",
        )

    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(
            _env_file=None,
            environment="production",
            cors_origins=["https://krikbuzz.pages.dev"],
            jwt_secret="too-short-key",
        )


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="cannot contain '\\*'"):
        Settings(
            _env_file=None,
            environment="production",
            cors_origins=["*"],
            jwt_secret="a" * 40,
        )


def test_production_accepts_valid_configuration() -> None:
    settings = Settings(
        _env_file=None,
        environment="production",
        cors_origins=["https://krikbuzz.pages.dev"],
        jwt_secret="9f4c2b8d7e1a5063c8b2d4f6a9e1c3b5d7f9a2c4e6b8d0f2",
    )
    assert settings.is_production is True
