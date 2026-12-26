"""Application configuration loaded from environment variables."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Resolve repo root `.env` so running from either repo root or `backend/` finds it.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = Path(__file__).resolve().parents[2]

Environment = Literal["development", "test", "staging", "production"]

_INSECURE_SECRET_MARKERS = ("change_me", "changeme", "secret", "example", "placeholder")


class Settings(BaseSettings):
    """Typed environment settings for the Krikbuzz Live API."""

    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR / ".env", _REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Krikbuzz Live API"
    environment: Environment = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    enable_docs: bool = True

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    database_url: str = Field(
        default="postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz"
    )
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    db_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    db_echo: bool = False

    # Authentication & password hashing
    jwt_secret: str = ""
    jwt_access_token_expire_minutes: int = Field(default=1440, ge=5, le=10080)
    argon2_memory_cost_kib: int = Field(default=65536, ge=8192, le=262144)
    argon2_max_concurrency: int = Field(default=2, ge=1, le=16)

    # In-process auth rate limiting (forgiving enough for single-IP test suites)
    rate_limit_enabled: bool = True
    auth_signup_rate_limit: int = Field(default=10, ge=1, le=1000)
    auth_login_rate_limit: int = Field(default=15, ge=1, le=1000)
    auth_rate_window_seconds: int = Field(default=60, ge=1, le=3600)
    predictions_rate_limit: int = Field(default=20, ge=1, le=1000)
    predictions_rate_window_seconds: int = Field(default=60, ge=1, le=3600)
    chat_rate_limit: int = Field(default=5, ge=1, le=100)
    chat_rate_window_seconds: int = Field(default=10, ge=1, le=3600)

    # M5 chat moderation & M6 optional LLM provider keys (never hardcoded or logged)
    chat_moderation_provider: Literal["auto", "groq", "gemini", "none"] = "auto"
    chat_moderation_model: str = ""
    chat_moderation_timeout_seconds: float = Field(default=2.5, ge=0.2, le=15.0)
    chat_moderation_fail_closed: bool = False
    groq_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""

    # M6 AI commentary, Ask the Match, and G2 innings summaries
    ai_commentary_enabled: bool = True
    ai_provider_order: str = "groq,gemini,openrouter"
    ai_groq_model: str = "openai/gpt-oss-20b"
    ai_gemini_model: str = "gemini-2.5-flash-lite"
    ai_openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    ai_queue_size: int = Field(default=200, ge=16, le=2000)
    ai_commentary_timeout_seconds: float = Field(default=4.0, ge=0.5, le=15.0)
    ai_ask_timeout_seconds: float = Field(default=5.0, ge=0.5, le=15.0)
    ai_summary_timeout_seconds: float = Field(default=6.0, ge=0.5, le=20.0)
    ask_anon_rate_limit: int = Field(default=10, ge=1, le=200)
    ask_auth_rate_limit: int = Field(default=20, ge=1, le=500)
    ask_rate_window_seconds: int = Field(default=60, ge=1, le=3600)

    # Demo simulator & native WebSocket hub configuration
    demo_match_id: str = "demo"
    demo_simulator_enabled: bool = False
    demo_simulator_interval_ms: int = Field(default=3000, ge=500, le=10000)
    demo_overs_per_innings: int = Field(default=10, ge=1, le=50)
    ws_send_queue_size: int = Field(default=128, ge=16, le=2048)
    ws_replay_buffer_size: int = Field(default=512, ge=32, le=4096)
    ws_replay_chunk_size: int = Field(default=200, ge=10, le=500)
    ws_heartbeat_interval_seconds: float = Field(default=25.0, ge=1.0, le=120.0)
    ws_send_timeout_seconds: float = Field(default=5.0, ge=0.5, le=30.0)
    ws_max_connections_per_ip: int = Field(default=100, ge=1, le=1000)
    redis_url: str = ""

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origin strings")
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        raise ValueError("CORS_ORIGINS must be a comma-separated string or JSON list")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty")
        if not cleaned.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "DATABASE_URL must use the async PostgreSQL driver prefix 'postgresql+asyncpg://'"
            )
        return cleaned

    @model_validator(mode="after")
    def validate_production_guards(self) -> Settings:
        if self.environment in ("production", "staging"):
            lowered_origins = [origin.strip() for origin in self.cors_origins]
            if self.environment == "production" and "*" in lowered_origins:
                raise ValueError("CORS_ORIGINS cannot contain '*' in production")
            if self.jwt_secret:
                if len(self.jwt_secret) < 32:
                    raise ValueError(
                        f"JWT_SECRET must be at least 32 characters in {self.environment}"
                    )
                if any(marker in self.jwt_secret.lower() for marker in _INSECURE_SECRET_MARKERS):
                    raise ValueError(
                        f"JWT_SECRET must not contain placeholder text in {self.environment}"
                    )
            else:
                raise ValueError(f"JWT_SECRET is required in {self.environment}")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
