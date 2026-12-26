"""Pydantic request/response schemas for M6 Ask the Match and G2 innings summaries."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

AskSource = Literal["llm", "template_fallback", "policy_refusal"]


class AskQuestionRequest(BaseModel):
    """Official `POST /api/matches/:id/ask` payload."""

    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., min_length=1, max_length=400)

    @field_validator("question", mode="before")
    @classmethod
    def validate_and_trim_question(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Question must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be blank")
        if _CONTROL_CHARS_RE.search(cleaned):
            raise ValueError("Question contains invalid control characters")
        if len(cleaned) > 400:
            raise ValueError("Question must be at most 400 characters")
        return cleaned


class AskQuestionResponse(BaseModel):
    """Grounded response envelope matching `docs/05-api-specification.md`."""

    answer: str
    grounded: bool = True
    refused: bool = False
    source: AskSource
    sources: list[str] = Field(default_factory=list)
    intent: str


class InningsSummaryHighlightSchema(BaseModel):
    text: str
    evidence_seq: list[int] = Field(default_factory=list)


class InningsSummaryResponse(BaseModel):
    id: uuid.UUID
    innings_id: uuid.UUID
    match_id: str
    cycle: int
    innings: int
    highlights: list[InningsSummaryHighlightSchema]
    source: Literal["llm", "template_fallback"]
    model_used: str | None = None
    created_at: datetime


class InningsSummariesListResponse(BaseModel):
    match_id: str
    cycle: int
    summaries: list[InningsSummaryResponse]
