"""SQLAlchemy ORM models for matches, innings, and deliveries."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin

MatchStatus = Literal["scheduled", "live", "innings_break", "completed"]
InningsStatus = Literal["live", "completed"]
ExtrasType = Literal["none", "wide", "no_ball", "bye", "leg_bye", "penalty"]
WicketType = Literal[
    "bowled",
    "caught",
    "lbw",
    "run_out",
    "stumped",
    "hit_wicket",
    "obstructing_field",
    "retired_out",
]
CommentaryStatus = Literal["pending", "ready", "fallback", "failed"]
CommentarySource = Literal["llm", "cached_llm", "template_fallback"]


class Match(TimestampMixin, Base):
    """Match configuration, lifecycle state, and monotonic sequence authority.

    `current_seq` is locked with `SELECT ... FOR UPDATE` whenever a delivery
    is recorded so every match gets strictly increasing, gap-free `seq` values
    even under concurrent writers or future loop cycles (`current_cycle`).
    """

    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("char_length(btrim(id)) BETWEEN 1 AND 64", name="id_non_empty"),
        CheckConstraint("char_length(btrim(title)) BETWEEN 1 AND 160", name="title_non_empty"),
        CheckConstraint("char_length(btrim(team_a)) BETWEEN 1 AND 64", name="team_a_non_empty"),
        CheckConstraint("char_length(btrim(team_b)) BETWEEN 1 AND 64", name="team_b_non_empty"),
        CheckConstraint("lower(btrim(team_a)) <> lower(btrim(team_b))", name="teams_distinct"),
        CheckConstraint("overs_per_innings BETWEEN 1 AND 50", name="overs_range"),
        CheckConstraint(
            "status IN ('scheduled', 'live', 'innings_break', 'completed')",
            name="status_valid",
        ),
        CheckConstraint("current_cycle >= 1", name="cycle_positive"),
        CheckConstraint("current_innings_number IN (1, 2)", name="innings_number_valid"),
        CheckConstraint("current_seq >= 0", name="seq_non_negative"),
        CheckConstraint(
            "simulator_interval_ms BETWEEN 500 AND 10000",
            name="simulator_interval_range",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    team_a: Mapped[str] = mapped_column(String(64), nullable=False)
    team_b: Mapped[str] = mapped_column(String(64), nullable=False)
    overs_per_innings: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=10,
        server_default=text("10"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="scheduled",
        server_default=text("'scheduled'"),
    )
    current_cycle: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    current_innings_number: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    current_seq: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    is_demo: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    simulator_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    simulator_interval_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3000,
        server_default=text("3000"),
    )
    last_ball_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    innings: Mapped[list[Innings]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
    )
    deliveries: Mapped[list[Delivery]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<Match id={self.id!r} status={self.status!r} "
            f"cycle={self.current_cycle} seq={self.current_seq}>"
        )


class Innings(Base):
    """One innings within a match cycle, storing transactionally maintained totals."""

    __tablename__ = "innings"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "cycle_number",
            "innings_number",
            name="uq_innings_match_cycle_number",
        ),
        CheckConstraint("cycle_number >= 1", name="cycle_positive"),
        CheckConstraint("innings_number IN (1, 2)", name="number_valid"),
        CheckConstraint(
            "char_length(btrim(batting_team)) BETWEEN 1 AND 64",
            name="batting_team_non_empty",
        ),
        CheckConstraint(
            "char_length(btrim(bowling_team)) BETWEEN 1 AND 64",
            name="bowling_team_non_empty",
        ),
        CheckConstraint(
            "lower(btrim(batting_team)) <> lower(btrim(bowling_team))",
            name="teams_distinct",
        ),
        CheckConstraint("target_runs IS NULL OR target_runs >= 1", name="target_positive"),
        CheckConstraint("total_runs >= 0", name="total_runs_non_negative"),
        CheckConstraint("wickets BETWEEN 0 AND 10", name="wickets_range"),
        CheckConstraint("legal_balls >= 0", name="legal_balls_non_negative"),
        CheckConstraint("status IN ('live', 'completed')", name="status_valid"),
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
    cycle_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    innings_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    batting_team: Mapped[str] = mapped_column(String(64), nullable=False)
    bowling_team: Mapped[str] = mapped_column(String(64), nullable=False)
    target_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_runs: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    wickets: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    legal_balls: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="live",
        server_default=text("'live'"),
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    match: Mapped[Match] = relationship(back_populates="innings")
    deliveries: Mapped[list[Delivery]] = relationship(
        back_populates="innings",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<Innings match={self.match_id!r} cycle={self.cycle_number} "
            f"innings={self.innings_number} {self.total_runs}/{self.wickets} "
            f"balls={self.legal_balls}>"
        )


class Delivery(Base):
    """Immutable delivery event log ordered monotonically by `(match_id, seq)`."""

    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_deliveries_match_seq"),
        UniqueConstraint(
            "innings_id",
            "over_number",
            "delivery_in_over",
            name="uq_deliveries_innings_over_delivery",
        ),
        Index("ix_deliveries_innings_over", "innings_id", "over_number"),
        Index("ix_deliveries_innings_batter", "innings_id", "batter"),
        Index("ix_deliveries_innings_bowler", "innings_id", "bowler"),
        Index(
            "ix_deliveries_match_cycle_innings_seq",
            "match_id",
            "cycle_number",
            "innings_number",
            text("seq DESC"),
        ),
        CheckConstraint("cycle_number >= 1", name="cycle_positive"),
        CheckConstraint("innings_number IN (1, 2)", name="innings_number_valid"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint("over_number >= 1", name="over_number_positive"),
        CheckConstraint("delivery_in_over >= 1", name="delivery_in_over_positive"),
        CheckConstraint(
            "(is_legal AND legal_ball_number BETWEEN 1 AND 6) "
            "OR (NOT is_legal AND legal_ball_number IS NULL)",
            name="legal_ball_number_matches_legality",
        ),
        CheckConstraint("char_length(btrim(batter)) BETWEEN 1 AND 100", name="batter_non_empty"),
        CheckConstraint(
            "char_length(btrim(non_striker)) BETWEEN 1 AND 100",
            name="non_striker_non_empty",
        ),
        CheckConstraint("char_length(btrim(bowler)) BETWEEN 1 AND 100", name="bowler_non_empty"),
        CheckConstraint("batter_runs BETWEEN 0 AND 6", name="batter_runs_range"),
        CheckConstraint("extra_runs >= 0", name="extra_runs_non_negative"),
        CheckConstraint(
            "extras_type IN ('none', 'wide', 'no_ball', 'bye', 'leg_bye', 'penalty')",
            name="extras_type_valid",
        ),
        CheckConstraint("total_runs = batter_runs + extra_runs", name="total_runs_sum"),
        CheckConstraint(
            "is_legal = (extras_type NOT IN ('wide', 'no_ball'))",
            name="is_legal_matches_extras",
        ),
        CheckConstraint(
            "extras_type NOT IN ('wide', 'bye', 'leg_bye') OR batter_runs = 0",
            name="batter_runs_zero_for_non_bat_extras",
        ),
        CheckConstraint(
            "(extras_type = 'none' AND extra_runs = 0) "
            "OR (extras_type <> 'none' AND extra_runs >= 1)",
            name="extra_runs_matches_extras_type",
        ),
        CheckConstraint(
            "wicket_type IS NULL OR wicket_type IN ("
            "'bowled', 'caught', 'lbw', 'run_out', 'stumped', "
            "'hit_wicket', 'obstructing_field', 'retired_out')",
            name="wicket_type_valid",
        ),
        CheckConstraint(
            "(is_wicket AND wicket_type IS NOT NULL AND dismissed_batter IS NOT NULL "
            "AND dismissed_batter IN (batter, non_striker)) "
            "OR (NOT is_wicket AND wicket_type IS NULL AND dismissed_batter IS NULL "
            "AND fielder IS NULL)",
            name="wicket_fields_consistent",
        ),
        CheckConstraint("cumulative_runs >= 0", name="cumulative_runs_non_negative"),
        CheckConstraint("cumulative_wickets BETWEEN 0 AND 10", name="cumulative_wickets_range"),
        CheckConstraint(
            "cumulative_legal_balls >= 0",
            name="cumulative_legal_balls_non_negative",
        ),
        CheckConstraint(
            "commentary_status IN ('pending', 'ready', 'fallback', 'failed')",
            name="commentary_status_valid",
        ),
        CheckConstraint(
            "commentary_source IS NULL OR commentary_source IN "
            "('llm', 'cached_llm', 'template_fallback')",
            name="commentary_source_valid",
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
    innings_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("innings.id", ondelete="CASCADE"),
        nullable=False,
    )
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    innings_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    over_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    delivery_in_over: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    legal_ball_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    batter: Mapped[str] = mapped_column(String(100), nullable=False)
    non_striker: Mapped[str] = mapped_column(String(100), nullable=False)
    bowler: Mapped[str] = mapped_column(String(100), nullable=False)

    batter_runs: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    extra_runs: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    extras_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="none",
        server_default=text("'none'"),
    )
    total_runs: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    is_legal: Mapped[bool] = mapped_column(Boolean, nullable=False)

    is_wicket: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    wicket_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dismissed_batter: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fielder: Mapped[str | None] = mapped_column(String(100), nullable=True)

    cumulative_runs: Mapped[int] = mapped_column(Integer, nullable=False)
    cumulative_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    cumulative_legal_balls: Mapped[int] = mapped_column(Integer, nullable=False)

    commentary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    commentary_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    commentary_source: Mapped[str | None] = mapped_column(String(24), nullable=True)
    event_signature: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bowled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    match: Mapped[Match] = relationship(back_populates="deliveries")
    innings: Mapped[Innings] = relationship(back_populates="deliveries")

    def __repr__(self) -> str:
        return (
            f"<Delivery match={self.match_id!r} seq={self.seq} "
            f"over={self.over_number}.{self.delivery_in_over} total={self.total_runs} "
            f"legal={self.is_legal} wicket={self.is_wicket}>"
        )
