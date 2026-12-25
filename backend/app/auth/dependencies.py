"""Reusable FastAPI authentication and server-side RBAC dependencies."""

from __future__ import annotations

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.auth.service import get_active_user_by_id
from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_db_session,
    get_jwt_secret,
    get_rate_limiter,
)
from app.core.exceptions import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import decode_access_token

# auto_error=False ensures missing tokens always return deterministic HTTP 401.
_bearer_scheme = HTTPBearer(auto_error=False)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def rate_limit_signup(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    if settings.rate_limit_enabled:
        limiter.check(
            f"auth:signup:{_client_ip(request)}",
            limit=settings.auth_signup_rate_limit,
            window_seconds=settings.auth_rate_window_seconds,
        )


def rate_limit_login(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    if settings.rate_limit_enabled:
        limiter.check(
            f"auth:login:{_client_ip(request)}",
            limit=settings.auth_login_rate_limit,
            window_seconds=settings.auth_rate_window_seconds,
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    jwt_secret: str = Depends(get_jwt_secret),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """Authenticate Bearer JWT and reload the active user record from PostgreSQL."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Authentication token is required",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_payload = decode_access_token(credentials.credentials, jwt_secret)
    user = await get_active_user_by_id(session, token_payload.user_id)
    if user is None:
        raise AppError(
            code="INVALID_TOKEN",
            message="Authentication token is no longer valid",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    jwt_secret: str = Depends(get_jwt_secret),
    session: AsyncSession = Depends(get_db_session),
) -> User | None:
    """Return authenticated active user when a Bearer token is supplied, else None."""
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_payload = decode_access_token(credentials.credentials, jwt_secret)
    user = await get_active_user_by_id(session, token_payload.user_id)
    if user is None:
        raise AppError(
            code="INVALID_TOKEN",
            message="Authentication token is no longer valid",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Enforce server-side administrator role using the freshly loaded DB record."""
    if current_user.role != "admin":
        raise AppError(
            code="FORBIDDEN",
            message="Administrator privileges are required",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current_user
