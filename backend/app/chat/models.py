"""SQLAlchemy 2.0 ORM model for persisted match fan chat messages."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

ModerationStatus = Literal["approved", "rule_passed"]


class ChatMessage(Base):
    """Approved fan chat message scoped to a match.

    Rejected/abusive messages (HTTP 422) are never persisted or broadcast.
    `user_id` uses `ON DELETE SET NULL` so threads remain intact on account deletion,
    while API serialization masks deleted authors as `"Deleted Fan"`.
    """

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("char_length(text) BETWEEN 1 AND 500", name="text_length"),
        CheckConstraint(
            "char_length(btrim(display_name_snapshot)) >= 1",
            name="display_name_non_empty",
        ),
        CheckConstraint(
            "moderation_status IN ('approved', 'rule_passed')",
            name="moderation_status_valid",
        ),
        Index("ix_chat_messages_match_created_id", "match_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    display_name_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    moderation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="rule_passed",
    )
    is_visible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
