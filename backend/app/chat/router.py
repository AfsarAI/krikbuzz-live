"""HTTP routes for M5 real-time fan chat and two-layer moderation."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi import status as http_status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.chat.moderation import ModerationProvider
from app.chat.schemas import (
    ChatHistoryResponse,
    ChatMessageCreateRequest,
    ChatMessageCreateResponse,
)
from app.chat.service import (
    build_chat_message_response,
    ensure_match_exists,
    list_chat_messages,
    persist_chat_message,
)
from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_db_session, get_rate_limiter
from app.core.exceptions import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.realtime.broker import EventBroker
from app.realtime.events import build_chat_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/matches", tags=["chat"])


def get_chat_moderator(request: Request) -> ModerationProvider:
    return request.app.state.chat_moderator


def get_event_broker(request: Request) -> EventBroker:
    return request.app.state.broker


def rate_limit_chat_create(
    match_id: str = Path(..., min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    """Enforce official 5 messages / 10s sliding window per `(user_id, match_id)`.

    Runs before moderation so abusive spam still counts against the caller's quota
    and cannot drain LLM moderation credits.
    """
    if settings.rate_limit_enabled:
        limiter.check(
            f"chat:post:{current_user.id}:{match_id}",
            limit=settings.chat_rate_limit,
            window_seconds=settings.chat_rate_window_seconds,
        )


@router.post(
    "/{match_id}/chat",
    response_model=ChatMessageCreateResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Post a moderated fan chat message to a live match",
    dependencies=[Depends(rate_limit_chat_create)],
)
async def post_chat_message(
    payload: ChatMessageCreateRequest,
    request: Request,
    match_id: str = Path(..., min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
    moderator: ModerationProvider = Depends(get_chat_moderator),
    broker: EventBroker = Depends(get_event_broker),
) -> ChatMessageCreateResponse:
    """Strict order: validate -> rate limit -> match check -> moderate -> persist -> broadcast.

    Opens short-lived DB sessions so NO connection is held while awaiting LLM moderation.
    """
    db_manager = request.app.state.db
    async with db_manager.session_factory() as read_session:
        await ensure_match_exists(read_session, match_id)

    verdict = await moderator.classify(payload.text)
    if not verdict.allowed:
        logger.info(
            "chat_moderation_blocked",
            extra={
                "match_id": match_id,
                "category": verdict.category,
                "provider": verdict.provider,
            },
        )
        raise AppError(
            code="CHAT_MODERATION_BLOCKED",
            message=verdict.reason or "Message blocked by chat moderation",
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            details={"category": verdict.category, "provider": verdict.provider},
        )

    async with db_manager.session_factory() as write_session:
        saved = await persist_chat_message(
            write_session,
            match_id=match_id,
            user_id=current_user.id,
            display_name=current_user.name,
            text=payload.text,
            moderation_status=verdict.status,  # type: ignore[arg-type]
        )

    public_message = build_chat_message_response(saved)
    broker.publish(
        match_id,
        build_chat_event(
            message_id=public_message.id,
            match_id=public_message.match_id,
            user_id=public_message.user_id,
            name=public_message.name,
            text=public_message.text,
            moderation_status=public_message.moderation_status,
            created_at=public_message.created_at,
        ),
    )
    return ChatMessageCreateResponse(message=public_message)


@router.get(
    "/{match_id}/chat",
    response_model=ChatHistoryResponse,
    summary="List visible fan chat messages for a match with cursor pagination",
)
async def read_chat_messages(
    match_id: str = Path(..., min_length=1, max_length=64),
    before: str | None = Query(
        default=None,
        description="Opaque cursor for loading older messages.",
    ),
    limit: int = Query(default=50, ge=1, le=100, description="Maximum messages to return."),
    session: AsyncSession = Depends(get_db_session),
) -> ChatHistoryResponse:
    return await list_chat_messages(session, match_id=match_id, before=before, limit=limit)
