"""Password hashing (Argon2id via pwdlib) and HS256 JWT bearer token helpers."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import anyio
import jwt
from fastapi import status
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.exceptions import AppError

JWT_ALGORITHM = "HS256"
VALID_ROLES = frozenset({"fan", "admin"})


@dataclass(frozen=True, slots=True)
class TokenPayload:
    """Verified claims extracted from a signed access token."""

    user_id: uuid.UUID
    role: str
    issued_at: int
    expires_at: int
    jti: str


class PasswordService:
    """Async-safe Argon2id password hasher bounded by a concurrency semaphore.

    Running Argon2id inside a worker thread prevents blocking the asyncio event
    loop, while the semaphore prevents memory spikes under burst signups on
    small free-tier VMs.
    """

    def __init__(self, *, memory_cost_kib: int = 65536, max_concurrency: int = 2) -> None:
        self._hasher = PasswordHash((Argon2Hasher(memory_cost=memory_cost_kib),))
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._dummy_hash: str | None = None

    def _get_dummy_hash(self) -> str:
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash("dummy-timing-equalizer-password")
        return self._dummy_hash

    async def hash_password(self, password: str) -> str:
        async with self._semaphore:
            return await anyio.to_thread.run_sync(self._hasher.hash, password)

    async def verify_password(self, password: str, password_hash: str) -> bool:
        async with self._semaphore:
            return await anyio.to_thread.run_sync(self._hasher.verify, password, password_hash)

    async def verify_and_update(self, password: str, password_hash: str) -> tuple[bool, str | None]:
        async with self._semaphore:
            return await anyio.to_thread.run_sync(
                self._hasher.verify_and_update, password, password_hash
            )

    async def verify_dummy(self, password: str) -> None:
        """Execute a constant-cost verify when an email does not exist."""
        async with self._semaphore:
            dummy = await anyio.to_thread.run_sync(self._get_dummy_hash)
            await anyio.to_thread.run_sync(self._hasher.verify, password, dummy)


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    secret: str,
    expires_minutes: int,
) -> str:
    """Create a signed HS256 JWT access token with standard identity and expiry claims."""
    if role not in VALID_ROLES:
        raise ValueError(f"Unsupported role: {role}")
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=expires_minutes)
    claims = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, secret: str) -> TokenPayload:
    """Verify signature, pinned algorithm, required claims, and expiry of a JWT."""
    auth_headers = {"WWW-Authenticate": "Bearer"}
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "role", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            code="TOKEN_EXPIRED",
            message="Authentication token has expired",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=auth_headers,
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=auth_headers,
        ) from exc

    raw_sub = payload.get("sub")
    raw_role = payload.get("role")
    if not isinstance(raw_sub, str) or raw_role not in VALID_ROLES:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=auth_headers,
        )

    try:
        user_id = uuid.UUID(raw_sub)
    except ValueError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=auth_headers,
        ) from exc

    return TokenPayload(
        user_id=user_id,
        role=raw_role,
        issued_at=int(payload["iat"]),
        expires_at=int(payload["exp"]),
        jti=str(payload.get("jti", "")),
    )
