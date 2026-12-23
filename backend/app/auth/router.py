"""Authentication HTTP routes matching the official API contract."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, rate_limit_login, rate_limit_signup
from app.auth.models import User
from app.auth.schemas import AuthResponse, LoginRequest, SignupRequest, UserPublic
from app.auth.service import authenticate_user, register_user
from app.core.config import Settings
from app.core.dependencies import (
    get_app_settings,
    get_db_session,
    get_jwt_secret,
    get_password_service,
)
from app.core.security import PasswordService, create_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a fan account",
    dependencies=[Depends(rate_limit_signup)],
)
async def signup(
    payload: SignupRequest,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    password_service: PasswordService = Depends(get_password_service),
    jwt_secret: str = Depends(get_jwt_secret),
) -> AuthResponse:
    user = await register_user(
        session,
        email=payload.email,
        password=payload.password,
        name=payload.name,
        password_service=password_service,
    )
    token = create_access_token(
        user_id=user.id,
        role=user.role,
        secret=jwt_secret,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    return AuthResponse(token=token, user=UserPublic.model_validate(user))


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Log in with email and password",
    dependencies=[Depends(rate_limit_login)],
)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    password_service: PasswordService = Depends(get_password_service),
    jwt_secret: str = Depends(get_jwt_secret),
) -> AuthResponse:
    user = await authenticate_user(
        session,
        email=payload.email,
        password=payload.password,
        password_service=password_service,
    )
    token = create_access_token(
        user_id=user.id,
        role=user.role,
        secret=jwt_secret,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    return AuthResponse(token=token, user=UserPublic.model_validate(user))


@router.get(
    "/me",
    response_model=UserPublic,
    summary="Get the currently authenticated user",
)
async def read_current_user(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(current_user)
