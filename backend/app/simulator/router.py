"""Admin-only simulator control route `POST /api/matches/{match_id}/simulate`."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Body, Depends, Path, Request

from app.auth.dependencies import require_admin
from app.auth.models import User
from app.simulator.schemas import SimulateRequest, SimulateResponse
from app.simulator.service import SimulatorManager

logger = logging.getLogger(__name__)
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
    match_id: str = Path(..., min_length=1, max_length=64),
    request_body: SimulateRequest | None = Body(default=None),
    admin_user: User = Depends(require_admin),
    simulator: SimulatorManager = Depends(get_simulator_manager),
) -> SimulateResponse:
    payload = request_body or SimulateRequest()
    result = await simulator.execute_action(
        match_id,
        action=payload.action,
        interval_ms=payload.interval_ms,
        outcome=payload.outcome,
    )
    logger.info(
        "admin_simulate_action %s",
        json.dumps(
            {
                "admin_user_id": str(admin_user.id),
                "match_id": result.match_id,
                "action": result.action,
                "interval_ms": payload.interval_ms,
                "cycle": result.cycle,
                "current_seq": result.current_seq,
            },
            sort_keys=True,
        ),
    )
    return result
