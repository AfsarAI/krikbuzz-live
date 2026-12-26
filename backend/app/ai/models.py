"""SQLAlchemy 2.0 ORM models for M6 AI commentary cache, G2 summaries, and usage logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

SummarySource = Literal["llm", "template_fallback"]
AITaskType = Literal["commentary", "ask", "moderation", "summary"]
AIUsageStatus = Literal[
    "ok",
    "timeout",
    "rate_limited",
    "error",
    "fallback",
    "cache_hit",
    "blocked",
]


class AICommentaryCache(Base):
    """Content-addressed cache of verified placeholder-templated commentary lines."""

    __tablename__ = "ai_commentary_cache"
    __table_args__ = (
        CheckConstraint("hit_count >= 0", name="hit_count_non_negative"),
        CheckConstraint(
            "char_length(btrim(commentary_text)) >= 1",
            name="commentary_text_non_empty",
        ),
    )

    cache_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    commentary_text: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[str] = mapped_column(String(100), nullable=False)
    hit_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class InningsSummary(Base):
    """Idempotent G2 recap containing up to 3 grounded highlights per completed innings."""

    __tablename__ = "innings_summaries"
    __table_args__ = (
        UniqueConstraint("innings_id", name="uq_innings_summaries_innings_id"),
        CheckConstraint("cycle_number >= 1", name="cycle_positive"),
        CheckConstraint("innings_number IN (1, 2)", name="innings_number_valid"),
        CheckConstraint(
            "source IN ('llm', 'template_fallback')",
            name="source_valid",
        ),
        Index(
            "ix_innings_summaries_match_cycle",
            "match_id",
            "cycle_number",
            "innings_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    innings_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="CASCADE"),
        nullable=False,
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    innings_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    highlights: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AIUsageLog(Base):
    """Lightweight audit and rate-budget log across LLM providers (zero prompt PII)."""

    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('commentary', 'ask', 'moderation', 'summary')",
            name="task_type_valid",
        ),
        CheckConstraint(
            "status IN ('ok', 'timeout', 'rate_limited', 'error', "
            "'fallback', 'cache_hit', 'blocked')",
            name="status_valid",
        ),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        Index(
            "ix_ai_usage_logs_provider_model_created",
            "provider",
            "model",
            text("created_at DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_type: Mapped[str] = mapped_column(String(24), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    latency_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
