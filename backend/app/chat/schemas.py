"""Pydantic schemas for M5 fan chat endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.chat.models import ModerationStatus

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ChatMessageCreateRequest(BaseModel):
    """Official `POST /api/matches/:id/chat` request payload."""

    model_config = ConfigDict(extra="ignore")

    text: str = Field(..., min_length=1, max_length=500)

    @field_validator("text", mode="before")
    @classmethod
    def validate_and_trim_text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Chat message must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Chat message cannot be blank")
        if _CONTROL_CHARS_RE.search(cleaned):
            raise ValueError("Chat message contains invalid control characters")
        if len(cleaned) > 500:
            raise ValueError("Chat message must be at most 500 characters")
        return cleaned


class ChatMessageResponse(BaseModel):
    """Public fan chat message representation (zero email or private user fields)."""

    id: uuid.UUID
    match_id: str
    user_id: uuid.UUID | None
    name: str
    text: str
    moderation_status: ModerationStatus
    created_at: datetime


class ChatMessageCreateResponse(BaseModel):
    """`POST /api/matches/:id/chat` response envelope."""

    message: ChatMessageResponse


class ChatHistoryResponse(BaseModel):
    """`GET /api/matches/:id/chat` response envelope (chronological ascending page)."""

    messages: list[ChatMessageResponse]
    next_cursor: str | None = None
    has_more: bool = False
