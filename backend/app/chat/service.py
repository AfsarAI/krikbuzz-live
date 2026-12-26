"""PostgreSQL persistence and cursor pagination for M5 match fan chat."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.models import ChatMessage, ModerationStatus
from app.chat.schemas import ChatHistoryResponse, ChatMessageResponse
from app.core.exceptions import AppError
from app.matches.models import Match


def encode_chat_cursor(created_at: datetime, message_id: uuid.UUID) -> str:
    """Encode `(created_at, id)` as an opaque base64url pagination cursor."""
    ts = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)
    payload = {"ts": ts.astimezone(UTC).isoformat(), "id": str(message_id)}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_chat_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    """Decode and strictly validate an opaque base64url chat cursor."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Cursor payload must be an object")
        ts = datetime.fromisoformat(str(payload["ts"]))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        msg_id = uuid.UUID(str(payload["id"]))
        return ts, msg_id
    except Exception as exc:
        raise AppError(
            code="INVALID_CURSOR",
            message="Chat pagination cursor is invalid",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc


def build_chat_message_response(row: ChatMessage) -> ChatMessageResponse:
    """Map ORM row to public API schema, masking deleted authors cleanly."""
    author_name = row.display_name_snapshot if row.user_id is not None else "Deleted Fan"
    return ChatMessageResponse(
        id=row.id,
        match_id=row.match_id,
        user_id=row.user_id,
        name=author_name,
        text=row.text,
        moderation_status=row.moderation_status,  # type: ignore[arg-type]
        created_at=row.created_at,
    )


async def ensure_match_exists(session: AsyncSession, match_id: str) -> None:
    """Raise `404 MATCH_NOT_FOUND` if `match_id` does not exist."""
    found = await session.scalar(select(exists().where(Match.id == match_id)))
    if not found:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )


async def persist_chat_message(
    session: AsyncSession,
    *,
    match_id: str,
    user_id: uuid.UUID,
    display_name: str,
    text: str,
    moderation_status: ModerationStatus,
) -> ChatMessage:
    """Persist and commit one approved chat message (never call for rejected content)."""
    await ensure_match_exists(session, match_id)
    message = ChatMessage(
        match_id=match_id,
        user_id=user_id,
        display_name_snapshot=display_name[:100],
        text=text,
        moderation_status=moderation_status,
        is_visible=True,
    )
    session.add(message)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    await session.refresh(message)
    return message


async def list_chat_messages(
    session: AsyncSession,
    *,
    match_id: str,
    before: str | None = None,
    limit: int = 50,
) -> ChatHistoryResponse:
    """Fetch visible chat messages ordered oldest-to-newest with `before` cursor pagination."""
    await ensure_match_exists(session, match_id)
    filters = [ChatMessage.match_id == match_id, ChatMessage.is_visible.is_(True)]
    if before is not None:
        cursor_ts, cursor_id = decode_chat_cursor(before)
        filters.append(
            or_(
                ChatMessage.created_at < cursor_ts,
                and_(ChatMessage.created_at == cursor_ts, ChatMessage.id < cursor_id),
            )
        )

    # Fetch limit + 1 newest-first to determine `has_more`, then reverse for chronological display.
    rows = list(
        await session.scalars(
            select(ChatMessage)
            .where(*filters)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(limit + 1)
        )
    )
    has_more = len(rows) > limit
    page_desc = rows[:limit]
    page_asc = list(reversed(page_desc))
    next_cursor = (
        encode_chat_cursor(page_asc[0].created_at, page_asc[0].id)
        if has_more and page_asc
        else None
    )
    return ChatHistoryResponse(
        messages=[build_chat_message_response(row) for row in page_asc],
        next_cursor=next_cursor,
        has_more=has_more,
    )
