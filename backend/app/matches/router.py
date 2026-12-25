"""Public match, replay balls, and scoreboard HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db_session
from app.matches.schemas import (
    BallsListResponse,
    MatchDetailResponse,
    MatchesListResponse,
    ScoreboardDetailResponse,
)
from app.matches.service import (
    get_match_detail,
    get_scoreboard_detail,
    list_balls_since,
    list_matches,
)

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get(
    "",
    response_model=MatchesListResponse,
    summary="List matches with current scoreboard snapshots",
)
async def read_matches(
    session: AsyncSession = Depends(get_db_session),
) -> MatchesListResponse:
    return await list_matches(session)


@router.get(
    "/{match_id}",
    response_model=MatchDetailResponse,
    summary="Get detailed match state and current-cycle innings list",
)
async def read_match(
    match_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> MatchDetailResponse:
    return await get_match_detail(session, match_id)


@router.get(
    "/{match_id}/balls",
    response_model=BallsListResponse,
    summary="Fetch persisted deliveries with seq > since in ascending order",
)
async def read_match_balls(
    match_id: str,
    since: int = Query(default=0, ge=0, description="Return deliveries strictly after this seq."),
    limit: int = Query(default=200, ge=1, le=500, description="Maximum deliveries per page."),
    session: AsyncSession = Depends(get_db_session),
) -> BallsListResponse:
    return await list_balls_since(session, match_id, since=since, limit=limit)


@router.get(
    "/{match_id}/scoreboard",
    response_model=ScoreboardDetailResponse,
    summary="Get authoritative scoreboard, batting, bowling, and over-wise stats",
)
async def read_match_scoreboard(
    match_id: str,
    cycle: int | None = Query(default=None, ge=1, description="Optional cycle number filter."),
    innings: int | None = Query(
        default=None,
        ge=1,
        le=2,
        description="Optional innings number (1 or 2).",
    ),
    session: AsyncSession = Depends(get_db_session),
) -> ScoreboardDetailResponse:
    return await get_scoreboard_detail(
        session,
        match_id,
        cycle=cycle,
        innings_number=innings,
    )
