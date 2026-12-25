"""Pydantic schemas for admin `POST /api/matches/:id/simulate` control endpoint."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.matches.schemas import BallResponse
from app.matches.scoring import ExtrasType, WicketType

SimulateAction = Literal[
    "step",
    "start",
    "pause",
    "resume",
    "speed",
    "set_interval",
    "reset",
    "reset_cycle",
]


class SimulatedOutcomeInput(BaseModel):
    """Optional deterministic delivery override for admin testing / demos."""

    model_config = ConfigDict(extra="forbid")

    batter: str | None = Field(default=None, min_length=1, max_length=100)
    non_striker: str | None = Field(default=None, min_length=1, max_length=100)
    bowler: str | None = Field(default=None, min_length=1, max_length=100)
    batter_runs: int = Field(default=0, ge=0, le=6)
    extra_runs: int = Field(default=0, ge=0, le=10)
    extras_type: ExtrasType = "none"
    is_wicket: bool = False
    wicket_type: WicketType | None = None
    dismissed_batter: str | None = Field(default=None, min_length=1, max_length=100)
    fielder: str | None = Field(default=None, min_length=1, max_length=100)
    incoming_batter: str | None = Field(default=None, min_length=1, max_length=100)


class SimulateRequest(BaseModel):
    """Control payload matching official admin simulate contract (empty defaults to `step`)."""

    model_config = ConfigDict(extra="forbid")

    action: SimulateAction = "step"
    interval_ms: int | None = Field(default=None, ge=500, le=10000)
    outcome: SimulatedOutcomeInput | None = None

    @model_validator(mode="after")
    def validate_action_fields(self) -> SimulateRequest:
        if self.action in ("speed", "set_interval") and self.interval_ms is None:
            raise ValueError("interval_ms (500..10000) is required when action is 'speed'")
        return self


class SimulateResponse(BaseModel):
    """Structured response returned by `POST /api/matches/:id/simulate`."""

    match_id: str
    action: str
    simulator_enabled: bool
    simulator_interval_ms: int
    status: str
    cycle: int
    innings: int
    current_seq: int
    ball: BallResponse | None = None
