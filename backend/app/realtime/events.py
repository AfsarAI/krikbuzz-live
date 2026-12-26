"""Canonical WebSocket event payload builders matching docs/06-websocket-and-realtime-design.md."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.matches.models import Delivery
from app.matches.scoring import calculate_required_run_rate, calculate_run_rate, format_overs


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def build_ball_event(
    delivery: Delivery,
    *,
    target_runs: int | None = None,
    overs_per_innings: int | None = None,
    replayed: bool = False,
) -> dict[str, Any]:
    """Build the WebSocket `ball` frame matching docs/06-websocket-and-realtime-design.md."""
    overs = format_overs(delivery.cumulative_legal_balls)
    req_rr: float | None = None
    if target_runs is not None and overs_per_innings is not None:
        req_rr = calculate_required_run_rate(
            target_runs=target_runs,
            total_runs=delivery.cumulative_runs,
            legal_balls=delivery.cumulative_legal_balls,
            overs_per_innings=overs_per_innings,
        )
    return {
        "type": "ball",
        "match_id": delivery.match_id,
        "cycle": delivery.cycle_number,
        "innings": delivery.innings_number,
        "seq": delivery.seq,
        "over": delivery.over_number,
        "delivery_in_over": delivery.delivery_in_over,
        "legal_ball_number": delivery.legal_ball_number,
        "overs_display": overs,
        "batter": delivery.batter,
        "non_striker": delivery.non_striker,
        "bowler": delivery.bowler,
        "batter_runs": delivery.batter_runs,
        "extra_runs": delivery.extra_runs,
        "extras_type": delivery.extras_type,
        "total_runs": delivery.total_runs,
        "is_legal": delivery.is_legal,
        "is_wicket": delivery.is_wicket,
        "wicket_type": delivery.wicket_type,
        "dismissed_batter": delivery.dismissed_batter,
        "fielder": delivery.fielder,
        "score": {
            "runs": delivery.cumulative_runs,
            "wickets": delivery.cumulative_wickets,
            "legal_balls": delivery.cumulative_legal_balls,
            "overs": overs,
            "run_rate": calculate_run_rate(
                delivery.cumulative_runs, delivery.cumulative_legal_balls
            ),
            "target_runs": target_runs,
            "required_run_rate": req_rr,
        },
        "commentary": delivery.commentary_text,
        "commentary_status": delivery.commentary_status,
        "replayed": replayed,
        "bowled_at": _iso_utc(delivery.bowled_at),
    }


def build_replay_complete_event(
    *,
    replayed_through_seq: int,
    history_truncated: bool,
) -> dict[str, Any]:
    return {
        "type": "replay_complete",
        "replayed_through_seq": replayed_through_seq,
        "history_truncated": history_truncated,
    }


def build_cycle_started_event(
    *,
    match_id: str,
    cycle: int,
    innings: int,
    seq: int,
) -> dict[str, Any]:
    return {
        "type": "cycle_started",
        "match_id": match_id,
        "cycle": cycle,
        "innings": innings,
        "seq": seq,
    }


def build_prediction_scored_event(
    *,
    match_id: str,
    cycle: int,
    innings: int,
    over: int,
    actual_runs: int,
    winning_bucket: str,
    settlement_reason: str,
    predictions_scored: int,
    settled_at_seq: int,
    settled_at: datetime,
) -> dict[str, Any]:
    """Build the WebSocket `prediction_scored` cache-invalidation frame (no PII)."""
    return {
        "type": "prediction_scored",
        "match_id": match_id,
        "cycle": cycle,
        "innings": innings,
        "over": over,
        "actual_runs": actual_runs,
        "winning_bucket": winning_bucket,
        "settlement_reason": settlement_reason,
        "predictions_scored": predictions_scored,
        "settled_at_seq": settled_at_seq,
        "settled_at": _iso_utc(settled_at),
    }


def build_chat_event(
    *,
    message_id: object,
    match_id: str,
    user_id: object | None,
    name: str,
    text: str,
    moderation_status: str,
    created_at: datetime,
) -> dict[str, Any]:
    """Build the WebSocket `chat` event frame for approved messages only (zero email PII)."""
    return {
        "type": "chat",
        "match_id": match_id,
        "message": {
            "id": str(message_id),
            "match_id": match_id,
            "user_id": str(user_id) if user_id is not None else None,
            "name": name,
            "text": text,
            "moderation_status": moderation_status,
            "created_at": _iso_utc(created_at),
        },
    }


def build_commentary_event(
    *,
    match_id: str,
    cycle: int,
    innings: int,
    seq: int,
    commentary: str,
    commentary_status: str,
    commentary_source: str,
) -> dict[str, Any]:
    """Build non-blocking WS `commentary` patch frame (never alters scoreboard)."""
    return {
        "type": "commentary",
        "match_id": match_id,
        "cycle": cycle,
        "innings": innings,
        "seq": seq,
        "commentary": commentary,
        "commentary_status": commentary_status,
        "commentary_source": commentary_source,
    }


def build_innings_summary_event(
    *,
    summary_id: object,
    innings_id: object,
    match_id: str,
    cycle: int,
    innings: int,
    highlights: list[dict[str, Any]],
    source: str,
    model_used: str | None,
) -> dict[str, Any]:
    """Build G2 WS `innings_summary` frame containing 3 grounded highlights."""
    return {
        "type": "innings_summary",
        "id": str(summary_id),
        "innings_id": str(innings_id),
        "match_id": match_id,
        "cycle": cycle,
        "innings": innings,
        "highlights": highlights,
        "source": source,
        "model_used": model_used,
    }


def build_ping_event() -> dict[str, Any]:
    return {
        "type": "ping",
        "ts": _iso_utc(datetime.now(UTC)),
    }


def build_pong_event() -> dict[str, Any]:
    return {
        "type": "pong",
        "ts": _iso_utc(datetime.now(UTC)),
    }


def build_error_event(code: str, message: str) -> dict[str, Any]:
    return {
        "type": "error",
        "code": code,
        "message": message,
    }


def serialize_event(payload: dict[str, Any]) -> str:
    """Serialize an event once to compact UTF-8 JSON for zero-overhead fan-out."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
