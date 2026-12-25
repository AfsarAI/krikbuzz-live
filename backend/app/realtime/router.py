"""Native WebSocket endpoint `/ws?matchId=<id>&since=<seq>`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, WebSocket
from sqlalchemy import select

from app.auth.service import get_active_user_by_id
from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import decode_access_token
from app.matches.models import Match
from app.realtime.hub import WebSocketHub

router = APIRouter(tags=["realtime"])


async def _reject_failure(
    hub: WebSocketHub,
    websocket: WebSocket,
    *,
    client_ip: str,
    rate_limiter: SlidingWindowRateLimiter | None,
    rate_limit_enabled: bool,
    code: int,
    error_code: str,
    msg: str,
) -> None:
    if rate_limit_enabled and not hub.record_handshake_failure(
        client_ip, rate_limiter=rate_limiter
    ):
        await hub.reject(
            websocket,
            code=4029,
            error_code="RATE_LIMITED",
            msg="Too many failed WebSocket handshakes. Please retry later.",
        )
        return
    await hub.reject(websocket, code=code, error_code=error_code, msg=msg)


@router.websocket("/ws")
async def match_websocket(websocket: WebSocket) -> None:
    """Subscribe to real-time match deliveries with gap-free `since=<seq>` replay.

    Anonymous read-only connections are allowed so evaluators and unauthenticated
    fans can connect seamlessly. If `token` is explicitly passed, it is validated
    against JWT signing rules and the active PostgreSQL user record.
    """
    hub: WebSocketHub = websocket.app.state.ws_hub
    db: DatabaseManager = websocket.app.state.db
    jwt_secret: str = websocket.app.state.jwt_secret
    settings = getattr(websocket.app.state, "settings", None)
    rate_limiter: SlidingWindowRateLimiter | None = getattr(
        websocket.app.state, "rate_limiter", None
    )
    rate_limit_enabled = bool(settings.rate_limit_enabled) if settings is not None else True

    match_id = (websocket.query_params.get("matchId") or "").strip()
    raw_since = (websocket.query_params.get("since") or "0").strip()
    raw_token = websocket.query_params.get("token")
    client_ip = websocket.client.host if websocket.client is not None else "unknown"

    # Reject saturated or temporarily blocked IPs before any DB lookup.
    if not hub.can_accept_ip(client_ip):
        await hub.reject(
            websocket,
            code=4029,
            error_code="TOO_MANY_CONNECTIONS",
            msg="Per-IP WebSocket connection limit exceeded",
        )
        return

    if rate_limit_enabled and hub.is_handshake_blocked(client_ip):
        await hub.reject(
            websocket,
            code=4029,
            error_code="RATE_LIMITED",
            msg="Too many failed WebSocket handshakes. Please retry later.",
        )
        return

    if not match_id or len(match_id) > 64:
        await _reject_failure(
            hub,
            websocket,
            client_ip=client_ip,
            rate_limiter=rate_limiter,
            rate_limit_enabled=rate_limit_enabled,
            code=4000,
            error_code="INVALID_MATCH_ID",
            msg="Query parameter 'matchId' is required",
        )
        return

    try:
        since = int(raw_since)
        if since < 0:
            raise ValueError("negative")
    except ValueError:
        await _reject_failure(
            hub,
            websocket,
            client_ip=client_ip,
            rate_limiter=rate_limiter,
            rate_limit_enabled=rate_limit_enabled,
            code=4000,
            error_code="INVALID_SINCE",
            msg="Query parameter 'since' must be a non-negative integer",
        )
        return

    user_id: uuid.UUID | None = None
    async with db.session_factory() as session:
        if raw_token is not None and raw_token != "":
            try:
                token_payload = decode_access_token(raw_token, jwt_secret)
            except AppError:
                await _reject_failure(
                    hub,
                    websocket,
                    client_ip=client_ip,
                    rate_limiter=rate_limiter,
                    rate_limit_enabled=rate_limit_enabled,
                    code=4001,
                    error_code="INVALID_TOKEN",
                    msg="Provided authentication token is invalid or expired",
                )
                return
            user = await get_active_user_by_id(session, token_payload.user_id)
            if user is None:
                await _reject_failure(
                    hub,
                    websocket,
                    client_ip=client_ip,
                    rate_limiter=rate_limiter,
                    rate_limit_enabled=rate_limit_enabled,
                    code=4001,
                    error_code="INVALID_TOKEN",
                    msg="Provided authentication token is no longer valid",
                )
                return
            user_id = user.id

        latest_seq = await session.scalar(select(Match.current_seq).where(Match.id == match_id))
        if latest_seq is None:
            await _reject_failure(
                hub,
                websocket,
                client_ip=client_ip,
                rate_limiter=rate_limiter,
                rate_limit_enabled=rate_limit_enabled,
                code=4004,
                error_code="MATCH_NOT_FOUND",
                msg=f"Match '{match_id}' was not found",
            )
            return

    await hub.serve(
        websocket,
        match_id=match_id,
        since=since,
        client_ip=client_ip,
        user_id=user_id,
        latest_seq=int(latest_seq),
    )
