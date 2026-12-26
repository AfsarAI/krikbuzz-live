"""HTTP routes for M6 grounded Ask the Match and G2 innings summaries."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import LLMOrchestrator
from app.ai.schemas import (
    AskQuestionRequest,
    AskQuestionResponse,
    InningsSummariesListResponse,
)
from app.ai.service import answer_match_question, list_innings_summaries
from app.auth.dependencies import optional_user
from app.auth.models import User
from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_db_session, get_rate_limiter
from app.core.rate_limit import SlidingWindowRateLimiter

router = APIRouter(prefix="/api/matches", tags=["ai"])


def get_llm_orchestrator(request: Request) -> LLMOrchestrator:
    return request.app.state.llm_orchestrator


def rate_limit_ask(
    request: Request,
    current_user: User | None = Depends(optional_user),
    settings: Settings = Depends(get_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    """Rate limit Ask the Match (auth: 20/min per user, anon: 10/min per IP)."""
    if not settings.rate_limit_enabled:
        return
    if current_user is not None:
        limiter.check(
            f"ask:user:{current_user.id}",
            limit=settings.ask_auth_rate_limit,
            window_seconds=settings.ask_rate_window_seconds,
        )
        return
    client_host = request.client.host if request.client else "unknown"
    limiter.check(
        f"ask:ip:{client_host}",
        limit=settings.ask_anon_rate_limit,
        window_seconds=settings.ask_rate_window_seconds,
    )


@router.post(
    "/{match_id}/ask",
    response_model=AskQuestionResponse,
    summary="Ask a data-grounded question about the current match",
    dependencies=[Depends(rate_limit_ask)],
)
async def ask_match(
    payload: AskQuestionRequest,
    request: Request,
    match_id: str = Path(..., min_length=1, max_length=64),
    orchestrator: LLMOrchestrator = Depends(get_llm_orchestrator),
    settings: Settings = Depends(get_app_settings),
) -> AskQuestionResponse:
    return await answer_match_question(
        request.app.state.db,
        orchestrator,
        match_id=match_id,
        question=payload.question,
        timeout_seconds=settings.ai_ask_timeout_seconds,
    )


@router.get(
    "/{match_id}/summaries",
    response_model=InningsSummariesListResponse,
    summary="List G2 grounded innings summaries for a match cycle",
)
async def get_match_summaries(
    match_id: str = Path(..., min_length=1, max_length=64),
    cycle: int | None = Query(default=None, ge=1),
    session: AsyncSession = Depends(get_db_session),
) -> InningsSummariesListResponse:
    return await list_innings_summaries(session, match_id=match_id, cycle=cycle)
