"""Unit tests for Argon2id password hashing, HS256 JWT tokens, and rate limiting."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.exceptions import AppError
from app.core.logging import JsonLogFormatter
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    JWT_ALGORITHM,
    PasswordService,
    create_access_token,
    decode_access_token,
)

_TEST_SECRET = "unit-test-jwt-secret-key-with-sufficient-entropy-123456"


async def test_argon2id_hash_and_verify() -> None:
    svc = PasswordService(memory_cost_kib=16384, max_concurrency=2)
    raw = "StrongCricketPass!2026"
    hashed = await svc.hash_password(raw)

    assert hashed != raw
    assert hashed.startswith("$argon2id$")
    assert await svc.verify_password(raw, hashed) is True
    assert await svc.verify_password("WrongPassword!2026", hashed) is False


async def test_verify_dummy_does_not_raise() -> None:
    svc = PasswordService(memory_cost_kib=16384, max_concurrency=1)
    await svc.verify_dummy("SomeAttemptedPass")


def test_jwt_create_and_decode_round_trip() -> None:
    uid = uuid.uuid4()
    token = create_access_token(
        user_id=uid,
        role="fan",
        secret=_TEST_SECRET,
        expires_minutes=60,
    )
    payload = decode_access_token(token, _TEST_SECRET)

    assert payload.user_id == uid
    assert payload.role == "fan"
    assert payload.expires_at > payload.issued_at
    assert payload.jti


def test_jwt_rejects_expired_token() -> None:
    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "fan",
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(minutes=1)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        _TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    with pytest.raises(AppError) as exc_info:
        decode_access_token(expired, _TEST_SECRET)

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "TOKEN_EXPIRED"


def test_jwt_rejects_wrong_secret_and_malformed_and_alg_none() -> None:
    token = create_access_token(
        user_id=uuid.uuid4(),
        role="admin",
        secret=_TEST_SECRET,
        expires_minutes=30,
    )

    with pytest.raises(AppError) as wrong_secret:
        decode_access_token(token, "completely-different-secret-key-0987654321")
    assert wrong_secret.value.status_code == 401
    assert wrong_secret.value.code == "INVALID_TOKEN"

    with pytest.raises(AppError) as malformed:
        decode_access_token("not-a-jwt", _TEST_SECRET)
    assert malformed.value.status_code == 401

    unsigned = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "admin",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(hours=1)).timestamp()),
        },
        "",
        algorithm="none",
    )
    with pytest.raises(AppError) as alg_none:
        decode_access_token(unsigned, _TEST_SECRET)
    assert alg_none.value.status_code == 401


def test_jwt_rejects_invalid_role_or_sub() -> None:
    now = datetime.now(UTC)
    bad_role = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "superadmin",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        _TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AppError):
        decode_access_token(bad_role, _TEST_SECRET)

    bad_sub = jwt.encode(
        {
            "sub": "not-a-uuid",
            "role": "fan",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        _TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    with pytest.raises(AppError):
        decode_access_token(bad_sub, _TEST_SECRET)


def test_sliding_window_rate_limiter_enforces_limit_with_retry_after() -> None:
    limiter = SlidingWindowRateLimiter()
    limiter.check("login:1.2.3.4", limit=2, window_seconds=60)
    limiter.check("login:1.2.3.4", limit=2, window_seconds=60)

    with pytest.raises(AppError) as exc_info:
        limiter.check("login:1.2.3.4", limit=2, window_seconds=60)

    assert exc_info.value.status_code == 429
    assert exc_info.value.code == "RATE_LIMITED"
    assert exc_info.value.headers is not None
    assert int(exc_info.value.headers["Retry-After"]) >= 1

    # Different key stays unaffected.
    limiter.check("login:5.6.7.8", limit=2, window_seconds=60)


def test_sliding_window_rate_limiter_bounds_keys_and_respects_per_key_windows() -> None:
    limiter = SlidingWindowRateLimiter(max_keys=2)
    limiter.check("auth:1.1.1.1", limit=1, window_seconds=60)
    limiter.check("chat:2.2.2.2", limit=1, window_seconds=10)
    # Adding a third distinct key under saturation evicts the oldest key rather than growing past 2.
    limiter.check("chat:3.3.3.3", limit=1, window_seconds=10)
    assert len(limiter._hits) == 2
    assert "auth:1.1.1.1" not in limiter._hits
    # Active key with its own window remains rate-limited.
    with pytest.raises(AppError) as exc_info:
        limiter.check("chat:2.2.2.2", limit=1, window_seconds=10)
    assert exc_info.value.status_code == 429


def test_log_formatter_redacts_passwords_and_jwt_secret() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="auth",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            '{"password": "MyPassword!99", "password_hash": "$argon2id$xyz", '
            '"jwt_secret": "abc123"}'
        ),
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)
    assert "MyPassword!99" not in rendered
    assert "$argon2id$xyz" not in rendered
    assert "abc123" not in rendered
    assert "[REDACTED]" in rendered
