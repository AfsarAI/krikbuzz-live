"""SQLAlchemy ORM models for fan over predictions and atomic over settlements."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

PredictionStatus = Literal["pending", "scored", "void"]
SettlementReason = Literal["over_completed", "innings_completed"]


class Prediction(Base):
    """One fan's run-bucket prediction for a specific `(match, cycle, innings, over)`."""

    __tablename__ = "predictions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["match_id", "cycle_number", "innings_number"],
            ["innings.match_id", "innings.cycle_number", "innings.innings_number"],
            name="fk_predictions_innings_context",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            "over_number",
            "user_id",
            name="uq_predictions_user_over",
        ),
        CheckConstraint("cycle_number >= 1", name="cycle_positive"),
        CheckConstraint("innings_number IN (1, 2)", name="innings_number_valid"),
        CheckConstraint("over_number >= 1", name="over_number_positive"),
        CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="bucket_valid"),
        CheckConstraint("status IN ('pending', 'scored', 'void')", name="status_valid"),
        CheckConstraint(
            "(status = 'pending' AND actual_runs IS NULL AND points_awarded IS NULL "
            "AND scored_at IS NULL) "
            "OR (status = 'scored' AND actual_runs IS NOT NULL AND actual_runs >= 0 "
            "AND points_awarded IN (0, 3, 10) AND scored_at IS NOT NULL) "
            "OR (status = 'void' AND actual_runs IS NULL AND points_awarded IS NULL "
            "AND scored_at IS NOT NULL)",
            name="state_consistent",
        ),
        Index(
            "ix_predictions_settlement_lookup",
            "match_id",
            "status",
            "cycle_number",
            "innings_number",
            "over_number",
        ),
        Index(
            "ix_predictions_leaderboard_scored",
            "match_id",
            "user_id",
            "points_awarded",
            postgresql_where=text("status = 'scored'"),
        ),
        Index(
            "ix_predictions_user_history",
            "match_id",
            "user_id",
            text("created_at DESC"),
        ),
        Index(
            "ix_predictions_leaderboard_cycle",
            "match_id",
            "cycle_number",
            "user_id",
            postgresql_where=text("status = 'scored'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    innings_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    over_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    bucket: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    actual_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    points_awarded: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<Prediction match={self.match_id!r} cycle={self.cycle_number} "
            f"innings={self.innings_number} over={self.over_number} "
            f"bucket={self.bucket!r} status={self.status!r}>"
        )


class OverSettlement(Base):
    """Durable idempotency and audit marker created exactly once per settled over.

    `trigger_seq` intentionally has no FK to `deliveries` so future delivery
    retention pruning never breaks or cascades historical settlement records.
    """

    __tablename__ = "over_settlements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["match_id", "cycle_number", "innings_number"],
            ["innings.match_id", "innings.cycle_number", "innings.innings_number"],
            name="fk_over_settlements_innings_context",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            "over_number",
            name="uq_over_settlements_context",
        ),
        UniqueConstraint(
            "innings_id",
            "over_number",
            name="uq_over_settlements_innings_over",
        ),
        CheckConstraint("cycle_number >= 1", name="cycle_positive"),
        CheckConstraint("innings_number IN (1, 2)", name="innings_number_valid"),
        CheckConstraint("over_number >= 1", name="over_number_positive"),
        CheckConstraint("actual_runs >= 0", name="actual_runs_non_negative"),
        CheckConstraint("winning_bucket IN ('0-5', '6-10', '11+')", name="winning_bucket_valid"),
        CheckConstraint("deliveries_count >= 1", name="deliveries_count_positive"),
        CheckConstraint("legal_balls BETWEEN 0 AND 6", name="legal_balls_range"),
        CheckConstraint(
            "settlement_reason IN ('over_completed', 'innings_completed')",
            name="settlement_reason_valid",
        ),
        CheckConstraint("trigger_seq >= 1", name="trigger_seq_positive"),
        CheckConstraint("predictions_scored >= 0", name="predictions_scored_non_negative"),
        Index("ix_over_settlements_match_settled", "match_id", text("settled_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    innings_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="CASCADE"),
        nullable=False,
    )
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    innings_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    over_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    actual_runs: Mapped[int] = mapped_column(Integer, nullable=False)
    winning_bucket: Mapped[str] = mapped_column(String(8), nullable=False)
    deliveries_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    legal_balls: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    settlement_reason: Mapped[str] = mapped_column(String(24), nullable=False)
    trigger_seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    predictions_scored: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    settled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"<OverSettlement match={self.match_id!r} cycle={self.cycle_number} "
            f"innings={self.innings_number} over={self.over_number} "
            f"runs={self.actual_runs} bucket={self.winning_bucket!r}>"
        )
