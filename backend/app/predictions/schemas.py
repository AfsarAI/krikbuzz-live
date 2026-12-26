"""Pydantic request and response schemas for predictions and leaderboard routes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.predictions.models import PredictionStatus
from app.predictions.scoring import PredictionBucket


class PredictionCreateRequest(BaseModel):
    """Request payload for `POST /api/matches/{match_id}/predictions`."""

    model_config = ConfigDict(extra="ignore")

    innings: StrictInt = Field(ge=1, le=2, description="Target innings number (1 or 2).")
    over: StrictInt = Field(
        ge=1,
        le=50,
        description="1-indexed target over number within the innings.",
    )
    bucket: PredictionBucket = Field(description="Predicted run bucket: 0-5, 6-10, or 11+.")
    cycle: StrictInt | None = Field(
        default=None,
        ge=1,
        description="Optional displayed cycle number for loop-rollover protection.",
    )


class PredictionResponse(BaseModel):
    """Serialized prediction item returned on create and self-history endpoints."""

    id: uuid.UUID
    match_id: str
    cycle: int
    innings: int
    over: int
    bucket: PredictionBucket
    status: PredictionStatus
    actual_runs: int | None
    points_awarded: int | None
    created_at: datetime
    scored_at: datetime | None


class PredictionCreateResponse(BaseModel):
    """Wrapper returned by `POST /api/matches/{match_id}/predictions`."""

    prediction: PredictionResponse


class PredictionSummaryResponse(BaseModel):
    """Aggregated personal prediction counts and points for a match."""

    total_points: int
    exact_hits: int
    adjacent_hits: int
    predictions_scored: int
    predictions_pending: int
    predictions_void: int


class MyPredictionsResponse(BaseModel):
    """Response returned by `GET /api/matches/{match_id}/predictions/me`."""

    match_id: str
    summary: PredictionSummaryResponse
    predictions: list[PredictionResponse]


class LeaderboardEntryResponse(BaseModel):
    """Public ranked leaderboard row strictly excluding private user attributes."""

    rank: int
    user_id: uuid.UUID
    name: str
    points: int
    exact_hits: int
    adjacent_hits: int
    predictions_scored: int


class LeaderboardResponse(BaseModel):
    """Response returned by `GET /api/matches/{match_id}/leaderboard`."""

    match_id: str
    scope: Literal["cumulative", "cycle"]
    cycle: int | None
    total_ranked: int
    limit: int
    offset: int
    leaderboard: list[LeaderboardEntryResponse]
