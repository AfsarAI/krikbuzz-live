"""HTTP routes for fan over predictions, personal history, and live leaderboard."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query
from fastapi import status as http_status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.core.config import Settings
from app.core.dependencies import get_app_settings, get_db_session, get_rate_limiter
from app.core.rate_limit import SlidingWindowRateLimiter
from app.predictions.models import PredictionStatus
from app.predictions.schemas import (
    LeaderboardResponse,
    MyPredictionsResponse,
    PredictionCreateRequest,
    PredictionCreateResponse,
)
from app.predictions.service import (
    build_prediction_response,
    get_leaderboard,
    get_my_predictions,
    submit_prediction,
)

router = APIRouter(prefix="/api/matches", tags=["predictions"])


def rate_limit_prediction_create(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    """Enforce per-user sliding-window limit on prediction submissions."""
    if settings.rate_limit_enabled:
        limiter.check(
            f"pred:create:{current_user.id}",
            limit=settings.predictions_rate_limit,
            window_seconds=settings.predictions_rate_window_seconds,
        )


@router.post(
    "/{match_id}/predictions",
    response_model=PredictionCreateResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Submit a run-bucket prediction for an upcoming over",
    dependencies=[Depends(rate_limit_prediction_create)],
)
async def create_prediction(
    payload: PredictionCreateRequest,
    match_id: str = Path(..., min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> PredictionCreateResponse:
    prediction = await submit_prediction(
        session,
        match_id=match_id,
        user_id=current_user.id,
        innings=payload.innings,
        over=payload.over,
        bucket=payload.bucket,
        cycle=payload.cycle,
    )
    return PredictionCreateResponse(prediction=build_prediction_response(prediction))


@router.get(
    "/{match_id}/predictions/me",
    response_model=MyPredictionsResponse,
    summary="Get the authenticated user's predictions and score summary for a match",
)
async def read_my_predictions(
    match_id: str = Path(..., min_length=1, max_length=64),
    cycle: int | None = Query(default=None, ge=1, description="Optional cycle number filter."),
    innings: int | None = Query(
        default=None,
        ge=1,
        le=2,
        description="Optional innings number (1 or 2).",
    ),
    status: PredictionStatus | None = Query(
        default=None,
        description="Optional status filter (pending, scored, void).",
    ),
    limit: int = Query(default=50, ge=1, le=100, description="Maximum predictions to return."),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MyPredictionsResponse:
    return await get_my_predictions(
        session,
        match_id=match_id,
        user_id=current_user.id,
        cycle=cycle,
        innings=innings,
        status_filter=status,
        limit=limit,
    )


@router.get(
    "/{match_id}/leaderboard",
    response_model=LeaderboardResponse,
    summary="Get public deterministically ranked match leaderboard",
)
async def read_match_leaderboard(
    match_id: str = Path(..., min_length=1, max_length=64),
    cycle: int | None = Query(
        default=None,
        ge=1,
        description="Optional cycle number filter (defaults to cumulative across cycles).",
    ),
    limit: int = Query(default=50, ge=1, le=100, description="Maximum ranked rows per page."),
    offset: int = Query(default=0, ge=0, le=1000, description="Pagination offset."),
    session: AsyncSession = Depends(get_db_session),
) -> LeaderboardResponse:
    return await get_leaderboard(
        session,
        match_id=match_id,
        cycle=cycle,
        limit=limit,
        offset=offset,
    )
