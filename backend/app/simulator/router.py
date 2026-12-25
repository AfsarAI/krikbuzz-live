"""Admin-only simulator control route `POST /api/matches/{match_id}/simulate`."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Request

from app.auth.dependencies import require_admin
from app.auth.models import User
from app.simulator.schemas import SimulateRequest, SimulateResponse
from app.simulator.service import SimulatorManager

router = APIRouter(prefix="/api/matches", tags=["simulator"])


def get_simulator_manager(request: Request) -> SimulatorManager:
    return request.app.state.simulator


@router.post(
    "/{match_id}/simulate",
    response_model=SimulateResponse,
    summary="Control match simulator (admin only)",
    description=(
        "Protected by server-side `require_admin`. Empty request body defaults to "
        '`{"action": "step"}`. Supports `start`, `pause`, `resume`, `step`, '
        "`speed` (alias `set_interval`), and `reset` (alias `reset_cycle`)."
    ),
)
async def simulate_match(
    match_id: str,
    request_body: SimulateRequest | None = Body(default=None),
    _admin: User = Depends(require_admin),
    simulator: SimulatorManager = Depends(get_simulator_manager),
) -> SimulateResponse:
    payload = request_body or SimulateRequest()
    return await simulator.execute_action(
        match_id,
        action=payload.action,
        interval_ms=payload.interval_ms,
        outcome=payload.outcome,
    )
