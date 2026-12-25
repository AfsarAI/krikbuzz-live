"""Business logic for user registration, authentication, and retrieval."""

from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.exceptions import AppError
from app.core.security import PasswordService


async def get_user_by_email(session: AsyncSession, normalized_email: str) -> User | None:
    stmt = select(User).where(User.email == normalized_email)
    return await session.scalar(stmt)


async def get_active_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    stmt = select(User).where(User.id == user_id, User.is_active.is_(True))
    return await session.scalar(stmt)


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    name: str,
    password_service: PasswordService,
) -> User:
    """Create a new public fan account.

    Role is unconditionally hardcoded to `'fan'`. Duplicate email detection is
    enforced both proactively and via PostgreSQL UNIQUE constraint (`IntegrityError`)
    to remain safe under concurrent signup requests.
    """
    existing = await get_user_by_email(session, email)
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email address already exists",
            status_code=status.HTTP_409_CONFLICT,
        )

    password_hash = await password_service.hash_password(password)
    user = User(
        email=email,
        name=name,
        password_hash=password_hash,
        role="fan",
        is_active=True,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        orig = exc.orig
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if sqlstate == "23505":
            raise AppError(
                code="EMAIL_ALREADY_EXISTS",
                message="An account with this email address already exists",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        raise

    await session.refresh(user)
    return user


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    password_service: PasswordService,
) -> User:
    """Verify email and password with constant-cost dummy check on unknown emails."""
    invalid_error = AppError(
        code="INVALID_CREDENTIALS",
        message="Invalid email or password",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": "Bearer"},
    )

    user = await get_user_by_email(session, email)
    if user is None:
        await password_service.verify_dummy(password)
        raise invalid_error

    is_valid, updated_hash = await password_service.verify_and_update(password, user.password_hash)
    if not is_valid:
        raise invalid_error

    if not user.is_active:
        raise AppError(
            code="ACCOUNT_DISABLED",
            message="This account has been disabled",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if updated_hash is not None:
        user.password_hash = updated_hash
        await session.commit()
        await session.refresh(user)

    return user
