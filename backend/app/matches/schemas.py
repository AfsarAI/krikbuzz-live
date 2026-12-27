"""Pydantic response schemas matching the official match and balls API contract."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MatchScoreboardSummary(BaseModel):
    """Scoreboard summary embedded in `GET /api/matches` and `GET /api/matches/:id`."""

    batting_team: str
    bowling_team: str
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    target_runs: int | None
    required_run_rate: float | None


class MatchSummaryResponse(BaseModel):
    """Public match representation matching docs/05-api-specification.md."""

    id: str
    title: str
    team_a: str
    team_b: str
    status: Literal["scheduled", "live", "innings_break", "completed"]
    is_demo: bool
    overs_per_innings: int
    current_cycle: int
    current_innings: int
    current_seq: int
    open_prediction_over: int | None
    scoreboard: MatchScoreboardSummary | None
    last_ball_at: datetime | None


class MatchesListResponse(BaseModel):
    """Wrapper returned by `GET /api/matches`."""

    matches: list[MatchSummaryResponse]


class InningsOverview(BaseModel):
    """Compact innings metadata included on detailed match reads."""

    id: uuid.UUID
    cycle: int
    innings: int
    batting_team: str
    bowling_team: str
    target_runs: int | None
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    status: Literal["live", "completed"]
    started_at: datetime
    ended_at: datetime | None


class MatchDetailResponse(MatchSummaryResponse):
    """Additive detail response returned by `GET /api/matches/:id`."""

    innings_list: list[InningsOverview]


class BallScoreSnapshot(BaseModel):
    """Cumulative innings score immediately after a delivery."""

    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float


class BallResponse(BaseModel):
    """Single delivery item matching docs/05-api-specification.md."""

    id: uuid.UUID
    match_id: str
    cycle: int
    innings: int
    seq: int
    over: int
    delivery_in_over: int
    legal_ball_number: int | None
    overs_display: str
    batter: str
    non_striker: str
    bowler: str
    batter_runs: int
    extra_runs: int
    extras_type: str
    total_runs: int
    is_legal: bool
    is_wicket: bool
    wicket_type: str | None
    dismissed_batter: str | None
    fielder: str | None
    score: BallScoreSnapshot
    commentary: str | None
    commentary_status: str
    commentary_source: str | None
    bowled_at: datetime


class BallsListResponse(BaseModel):
    """Official replay response returned by `GET /api/matches/:id/balls?since=<seq>`."""

    balls: list[BallResponse]
    has_more: bool
    latest_seq: int
    earliest_available_seq: int | None
    history_truncated: bool


class ExtrasBreakdownResponse(BaseModel):
    """Detailed extras breakdown on the scoreboard endpoint."""

    total: int
    wides: int = Field(description="Sum of extra_runs on wide deliveries.")
    no_balls: int = Field(
        description=(
            "Sum of raw extra_runs on no-ball deliveries so "
            "sum(batter_runs) + extras.total == runs."
        )
    )
    byes: int
    leg_byes: int
    penalties: int


class BatterStatsResponse(BaseModel):
    """Batting scorecard row."""

    batter: str
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float
    is_out: bool
    dismissal_type: str | None


class BowlerStatsResponse(BaseModel):
    """Bowling figures row."""

    bowler: str
    legal_balls: int
    overs: str
    maidens: int
    runs_conceded: int
    wickets: int
    wides: int = Field(description="Total wide extra_runs conceded by the bowler.")
    no_balls: int = Field(description="Count of no-ball deliveries bowled by the bowler.")
    economy: float


class OverSummaryResponse(BaseModel):
    """Over-by-over run and wicket breakdown."""

    over: int
    runs: int
    batter_runs: int
    extra_runs: int
    wickets: int
    legal_balls: int
    deliveries: int
    is_complete: bool
    is_maiden: bool


class FallOfWicketResponse(BaseModel):
    """Fall of wicket entry."""

    wicket_number: int
    runs: int
    overs: str
    batter: str
    wicket_type: str
    seq: int


class PartnershipStatsResponse(BaseModel):
    """Batting partnership summary derived strictly from persisted deliveries."""

    wicket_number: int
    batter_1: str
    batter_2: str
    runs: int
    balls: int
    batter_1_runs: int
    batter_2_runs: int
    extras: int
    is_active: bool


class ScoreboardDetailResponse(BaseModel):
    """Additive full scoreboard derived strictly from persisted deliveries."""

    match_id: str
    cycle: int
    innings: int
    batting_team: str
    bowling_team: str
    status: str
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    target_runs: int | None
    required_run_rate: float | None
    extras: ExtrasBreakdownResponse
    batters: list[BatterStatsResponse]
    bowlers: list[BowlerStatsResponse]
    overs_summary: list[OverSummaryResponse]
    fall_of_wickets: list[FallOfWicketResponse]
    innings_overview: list[InningsOverview]
    partnerships: list[PartnershipStatsResponse] = Field(default_factory=list)
    current_partnership: PartnershipStatsResponse | None = None
    current_striker: str | None = None
    current_non_striker: str | None = None
    current_bowler: str | None = None
    yet_to_bat: list[str] = Field(default_factory=list)
