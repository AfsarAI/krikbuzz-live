"""Transactional PostgreSQL services for matches, deliveries, replay, and scoreboards."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.matches.models import Delivery, Innings, Match
from app.matches.schemas import (
    BallResponse,
    BallScoreSnapshot,
    BallsListResponse,
    BatterStatsResponse,
    BowlerStatsResponse,
    ExtrasBreakdownResponse,
    FallOfWicketResponse,
    InningsOverview,
    MatchDetailResponse,
    MatchesListResponse,
    MatchScoreboardSummary,
    MatchSummaryResponse,
    OverSummaryResponse,
    PartnershipStatsResponse,
    ScoreboardDetailResponse,
)
from app.matches.scoring import (
    BALLS_PER_OVER,
    ComputedDelivery,
    DeliveryInput,
    DeliveryRecord,
    InningsState,
    ScoringValidationError,
    apply_delivery,
    calculate_required_run_rate,
    calculate_run_rate,
    compute_innings_statistics,
    format_overs,
)
from app.predictions.service import (
    SettledOverSummary,
    settle_over_in_tx,
    void_cycle_predictions_in_tx,
    void_future_innings_predictions_in_tx,
)
from app.simulator.roster import DEFAULT_SQUADS


@dataclass(frozen=True, slots=True)
class RecordedDeliveryResult:
    """Committed delivery row plus pure scoring and settlement transition metadata."""

    delivery: Delivery
    computed: ComputedDelivery
    prediction_settlement: SettledOverSummary | None = None


def _build_ball_response(delivery: Delivery) -> BallResponse:
    return BallResponse(
        id=delivery.id,
        match_id=delivery.match_id,
        cycle=delivery.cycle_number,
        innings=delivery.innings_number,
        seq=delivery.seq,
        over=delivery.over_number,
        delivery_in_over=delivery.delivery_in_over,
        legal_ball_number=delivery.legal_ball_number,
        overs_display=format_overs(delivery.cumulative_legal_balls),
        batter=delivery.batter,
        non_striker=delivery.non_striker,
        bowler=delivery.bowler,
        batter_runs=delivery.batter_runs,
        extra_runs=delivery.extra_runs,
        extras_type=delivery.extras_type,
        total_runs=delivery.total_runs,
        is_legal=delivery.is_legal,
        is_wicket=delivery.is_wicket,
        wicket_type=delivery.wicket_type,
        dismissed_batter=delivery.dismissed_batter,
        fielder=delivery.fielder,
        score=BallScoreSnapshot(
            runs=delivery.cumulative_runs,
            wickets=delivery.cumulative_wickets,
            legal_balls=delivery.cumulative_legal_balls,
            overs=format_overs(delivery.cumulative_legal_balls),
            run_rate=calculate_run_rate(delivery.cumulative_runs, delivery.cumulative_legal_balls),
        ),
        commentary=delivery.commentary_text,
        commentary_status=delivery.commentary_status,
        commentary_source=delivery.commentary_source,
        bowled_at=delivery.bowled_at,
    )


def _compute_open_prediction_over(
    *,
    match: Match,
    innings: Innings | None,
    has_delivery_in_current_over: bool,
) -> int | None:
    if match.status != "live" or innings is None or innings.status != "live":
        return None
    current_over = (innings.legal_balls // BALLS_PER_OVER) + 1
    candidate = current_over + 1 if has_delivery_in_current_over else current_over
    if candidate > match.overs_per_innings:
        return None
    return candidate


def _build_scoreboard_summary(
    match: Match, innings: Innings | None
) -> MatchScoreboardSummary | None:
    if innings is None:
        return None
    return MatchScoreboardSummary(
        batting_team=innings.batting_team,
        bowling_team=innings.bowling_team,
        runs=innings.total_runs,
        wickets=innings.wickets,
        legal_balls=innings.legal_balls,
        overs=format_overs(innings.legal_balls),
        run_rate=calculate_run_rate(innings.total_runs, innings.legal_balls),
        target_runs=innings.target_runs,
        required_run_rate=calculate_required_run_rate(
            target_runs=innings.target_runs,
            total_runs=innings.total_runs,
            legal_balls=innings.legal_balls,
            overs_per_innings=match.overs_per_innings,
        ),
    )


def _build_innings_overview(innings: Innings) -> InningsOverview:
    return InningsOverview(
        id=innings.id,
        cycle=innings.cycle_number,
        innings=innings.innings_number,
        batting_team=innings.batting_team,
        bowling_team=innings.bowling_team,
        target_runs=innings.target_runs,
        runs=innings.total_runs,
        wickets=innings.wickets,
        legal_balls=innings.legal_balls,
        overs=format_overs(innings.legal_balls),
        run_rate=calculate_run_rate(innings.total_runs, innings.legal_balls),
        status="completed" if innings.status == "completed" else "live",
        started_at=innings.started_at,
        ended_at=innings.ended_at,
    )


async def create_match(
    session: AsyncSession,
    *,
    match_id: str,
    title: str,
    team_a: str,
    team_b: str,
    overs_per_innings: int = 10,
    is_demo: bool = False,
    batting_first: str | None = None,
) -> Match:
    """Create a match and its opening innings atomically."""
    clean_a = team_a.strip()
    clean_b = team_b.strip()
    if batting_first is None:
        first_bat, first_bowl = clean_a, clean_b
    else:
        chosen = batting_first.strip()
        if chosen not in (clean_a, clean_b):
            raise AppError(
                code="INVALID_MATCH_CONFIG",
                message="batting_first must match team_a or team_b",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        first_bat = chosen
        first_bowl = clean_b if chosen == clean_a else clean_a

    match = Match(
        id=match_id.strip(),
        title=title.strip(),
        team_a=clean_a,
        team_b=clean_b,
        overs_per_innings=overs_per_innings,
        status="live",
        current_cycle=1,
        current_innings_number=1,
        current_seq=0,
        is_demo=is_demo,
        simulator_enabled=False,
    )
    opening_innings = Innings(
        match_id=match.id,
        cycle_number=1,
        innings_number=1,
        batting_team=first_bat,
        bowling_team=first_bowl,
        status="live",
    )
    session.add(match)
    session.add(opening_innings)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    await session.refresh(match)
    return match


async def start_second_innings(session: AsyncSession, match_id: str) -> Innings:
    """Open innings 2 for the current cycle after innings 1 has completed."""
    try:
        match = await session.scalar(select(Match).where(Match.id == match_id).with_for_update())
        if match is None:
            raise AppError(
                code="MATCH_NOT_FOUND",
                message=f"Match '{match_id}' was not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        first_innings = await session.scalar(
            select(Innings).where(
                Innings.match_id == match.id,
                Innings.cycle_number == match.current_cycle,
                Innings.innings_number == 1,
            )
        )
        if first_innings is None or first_innings.status != "completed":
            raise AppError(
                code="INNINGS_NOT_READY",
                message="First innings must be completed before starting second innings",
                status_code=status.HTTP_409_CONFLICT,
            )
        existing_second = await session.scalar(
            select(Innings).where(
                Innings.match_id == match.id,
                Innings.cycle_number == match.current_cycle,
                Innings.innings_number == 2,
            )
        )
        if existing_second is not None:
            raise AppError(
                code="INNINGS_ALREADY_EXISTS",
                message="Second innings already exists for the current cycle",
                status_code=status.HTTP_409_CONFLICT,
            )

        second_innings = Innings(
            match_id=match.id,
            cycle_number=match.current_cycle,
            innings_number=2,
            batting_team=first_innings.bowling_team,
            bowling_team=first_innings.batting_team,
            target_runs=first_innings.total_runs + 1,
            status="live",
        )
        match.current_innings_number = 2
        match.status = "live"
        session.add(second_innings)
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    await session.refresh(second_innings)
    return second_innings


async def reset_match_cycle(
    session: AsyncSession,
    match_id: str,
    *,
    timestamp: datetime | None = None,
) -> tuple[Match, Innings]:
    """Start the next loop cycle while preserving match identity and monotonic `seq`.

    Marks any open innings in the outgoing cycle as completed, increments
    `current_cycle`, alternates who bats first, resets `current_innings_number`
    to 1, and leaves `matches.current_seq` untouched so replay stays gap-free.
    """
    now = timestamp or datetime.now(UTC)
    try:
        match = await session.scalar(select(Match).where(Match.id == match_id).with_for_update())
        if match is None:
            raise AppError(
                code="MATCH_NOT_FOUND",
                message=f"Match '{match_id}' was not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        open_innings = list(
            await session.scalars(
                select(Innings)
                .where(
                    Innings.match_id == match.id,
                    Innings.cycle_number == match.current_cycle,
                    Innings.status == "live",
                )
                .with_for_update()
            )
        )
        for row in open_innings:
            row.status = "completed"
            row.ended_at = now

        await void_cycle_predictions_in_tx(
            session,
            match_id=match.id,
            cycle_number=match.current_cycle,
            voided_at=now,
        )

        next_cycle = match.current_cycle + 1
        # Alternate opening batting team across cycles for variety.
        if next_cycle % 2 == 1:
            first_bat, first_bowl = match.team_a, match.team_b
        else:
            first_bat, first_bowl = match.team_b, match.team_a

        new_innings = Innings(
            match_id=match.id,
            cycle_number=next_cycle,
            innings_number=1,
            batting_team=first_bat,
            bowling_team=first_bowl,
            status="live",
            started_at=now,
        )
        match.current_cycle = next_cycle
        match.current_innings_number = 1
        match.status = "live"
        session.add(new_innings)
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    await session.refresh(match)
    await session.refresh(new_innings)
    return match, new_innings


async def set_simulator_state(
    session: AsyncSession,
    match_id: str,
    *,
    enabled: bool | None = None,
    interval_ms: int | None = None,
) -> Match:
    """Persist simulator running state and/or cadence under the match row lock."""
    if interval_ms is not None and not (500 <= interval_ms <= 10000):
        raise AppError(
            code="INVALID_INTERVAL",
            message="interval_ms must be between 500 and 10000",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    try:
        match = await session.scalar(select(Match).where(Match.id == match_id).with_for_update())
        if match is None:
            raise AppError(
                code="MATCH_NOT_FOUND",
                message=f"Match '{match_id}' was not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if enabled is not None:
            match.simulator_enabled = enabled
        if interval_ms is not None:
            match.simulator_interval_ms = interval_ms
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    await session.refresh(match)
    return match


async def load_active_innings_context(
    session: AsyncSession,
    match_id: str,
    *,
    for_update: bool = False,
) -> tuple[Match | None, Innings | None, list[Delivery]]:
    """Load current match, active-cycle innings, and ordered deliveries for that innings."""
    match_stmt = select(Match).where(Match.id == match_id)
    if for_update:
        match_stmt = match_stmt.with_for_update()
    match = await session.scalar(match_stmt)
    if match is None:
        return None, None, []
    innings_stmt = select(Innings).where(
        Innings.match_id == match.id,
        Innings.cycle_number == match.current_cycle,
        Innings.innings_number == match.current_innings_number,
    )
    if for_update:
        innings_stmt = innings_stmt.with_for_update()
    innings = await session.scalar(innings_stmt)
    if innings is None:
        return match, None, []
    deliveries = list(
        await session.scalars(
            select(Delivery).where(Delivery.innings_id == innings.id).order_by(Delivery.seq.asc())
        )
    )
    return match, innings, deliveries


async def record_delivery(
    session: AsyncSession,
    match_id: str,
    delivery_input: DeliveryInput,
    *,
    bowled_at: datetime | None = None,
    expected_cycle: int | None = None,
    expected_innings: int | None = None,
) -> RecordedDeliveryResult:
    """Persist one delivery atomically under a per-match row lock.

    Transaction protocol:
    1. Lock `matches` row (`SELECT ... FOR UPDATE`) as the single sequence authority.
    2. Validate optional `(expected_cycle, expected_innings)` match current state.
    3. Read active `innings` and current over's `MAX(delivery_in_over)`.
    4. Run pure deterministic scoring (`apply_delivery`).
    5. Insert `deliveries` row, flush constraints, update `innings` and `matches.current_seq`.
    6. Settle completed/final overs and void future pending predictions on innings end.
    7. Commit atomically — rollback completely on any error so totals never drift.

    Any WebSocket fan-out (including `build_prediction_scored_event()` when
    `prediction_settlement is not None` for callers outside `SimulatorManager`)
    or async commentary task must run strictly AFTER this function commits and returns.
    """
    timestamp = bowled_at or datetime.now(UTC)
    try:
        match = await session.scalar(select(Match).where(Match.id == match_id).with_for_update())
        if match is None:
            raise AppError(
                code="MATCH_NOT_FOUND",
                message=f"Match '{match_id}' was not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if expected_cycle is not None and match.current_cycle != expected_cycle:
            raise AppError(
                code="STALE_MATCH_CONTEXT",
                message=(
                    f"Expected cycle {expected_cycle}, but match '{match_id}' "
                    f"is on cycle {match.current_cycle}"
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if expected_innings is not None and match.current_innings_number != expected_innings:
            raise AppError(
                code="STALE_MATCH_CONTEXT",
                message=(
                    f"Expected innings {expected_innings}, but match '{match_id}' "
                    f"is on innings {match.current_innings_number}"
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        innings = await session.scalar(
            select(Innings)
            .where(
                Innings.match_id == match.id,
                Innings.cycle_number == match.current_cycle,
                Innings.innings_number == match.current_innings_number,
            )
            .with_for_update()
        )
        if innings is None or innings.status != "live" or match.status != "live":
            raise AppError(
                code="INNINGS_NOT_LIVE",
                message="Match does not currently have a live innings accepting deliveries",
                status_code=status.HTTP_409_CONFLICT,
            )

        current_over_number = (innings.legal_balls // BALLS_PER_OVER) + 1
        last_delivery_in_over = (
            await session.scalar(
                select(func.coalesce(func.max(Delivery.delivery_in_over), 0)).where(
                    Delivery.innings_id == innings.id,
                    Delivery.over_number == current_over_number,
                )
            )
            or 0
        )

        state = InningsState(
            innings_number=innings.innings_number,
            overs_per_innings=match.overs_per_innings,
            total_runs=innings.total_runs,
            wickets=innings.wickets,
            legal_balls=innings.legal_balls,
            last_delivery_in_current_over=int(last_delivery_in_over),
            target_runs=innings.target_runs,
            is_completed=innings.status == "completed",
        )
        next_seq = match.current_seq + 1
        try:
            computed = apply_delivery(state, delivery_input, seq=next_seq)
        except ScoringValidationError as exc:
            raise AppError(
                code="INVALID_DELIVERY",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

        delivery = Delivery(
            match_id=match.id,
            innings_id=innings.id,
            cycle_number=innings.cycle_number,
            innings_number=innings.innings_number,
            seq=computed.seq,
            over_number=computed.over_number,
            delivery_in_over=computed.delivery_in_over,
            legal_ball_number=computed.legal_ball_number,
            batter=computed.batter,
            non_striker=computed.non_striker,
            bowler=computed.bowler,
            batter_runs=computed.batter_runs,
            extra_runs=computed.extra_runs,
            extras_type=computed.extras_type,
            total_runs=computed.total_runs,
            is_legal=computed.is_legal,
            is_wicket=computed.is_wicket,
            wicket_type=computed.wicket_type,
            dismissed_batter=computed.dismissed_batter,
            fielder=computed.fielder,
            cumulative_runs=computed.cumulative_runs,
            cumulative_wickets=computed.cumulative_wickets,
            cumulative_legal_balls=computed.cumulative_legal_balls,
            commentary_status="pending",
            event_signature=computed.event_signature,
            bowled_at=timestamp,
        )
        session.add(delivery)
        await session.flush()

        innings.total_runs = computed.cumulative_runs
        innings.wickets = computed.cumulative_wickets
        innings.legal_balls = computed.cumulative_legal_balls
        if computed.innings_completed:
            innings.status = "completed"
            innings.ended_at = timestamp
            match.status = "innings_break" if innings.innings_number == 1 else "completed"

        match.current_seq = computed.seq
        match.last_ball_at = timestamp

        prediction_settlement: SettledOverSummary | None = None
        if computed.over_completed or computed.innings_completed:
            settlement_reason: Literal["over_completed", "innings_completed"] = (
                "over_completed" if computed.over_completed else "innings_completed"
            )
            prediction_settlement = await settle_over_in_tx(
                session,
                match=match,
                innings=innings,
                over_number=computed.over_number,
                trigger_seq=computed.seq,
                reason=settlement_reason,
                settled_at=timestamp,
            )
        if computed.innings_completed:
            await void_future_innings_predictions_in_tx(
                session,
                match_id=match.id,
                cycle_number=innings.cycle_number,
                innings_number=innings.innings_number,
                after_over_number=computed.over_number,
                voided_at=timestamp,
            )

        await session.commit()
    except Exception:
        await session.rollback()
        raise

    await session.refresh(delivery)
    return RecordedDeliveryResult(
        delivery=delivery,
        computed=computed,
        prediction_settlement=prediction_settlement,
    )


async def list_matches(session: AsyncSession) -> MatchesListResponse:
    """Return all matches with their current cycle scoreboard snapshot."""
    matches = list(
        await session.scalars(select(Match).order_by(Match.is_demo.desc(), Match.created_at.asc()))
    )
    if not matches:
        return MatchesListResponse(matches=[])

    match_ids = [m.id for m in matches]
    innings_rows = list(
        await session.scalars(select(Innings).where(Innings.match_id.in_(match_ids)))
    )
    current_innings_by_match: dict[str, Innings] = {}
    innings_by_key = {
        (row.match_id, row.cycle_number, row.innings_number): row for row in innings_rows
    }
    for match in matches:
        found = innings_by_key.get((match.id, match.current_cycle, match.current_innings_number))
        if found is not None:
            current_innings_by_match[match.id] = found

    max_over_by_innings: dict[object, int] = {}
    current_innings_ids = [row.id for row in current_innings_by_match.values()]
    if current_innings_ids:
        max_rows = await session.execute(
            select(Delivery.innings_id, func.max(Delivery.over_number))
            .where(Delivery.innings_id.in_(current_innings_ids))
            .group_by(Delivery.innings_id)
        )
        max_over_by_innings = {row[0]: int(row[1]) for row in max_rows if row[1] is not None}

    summaries: list[MatchSummaryResponse] = []
    for match in matches:
        innings = current_innings_by_match.get(match.id)
        current_over = (innings.legal_balls // BALLS_PER_OVER) + 1 if innings else 1
        has_started_over = bool(
            innings is not None and max_over_by_innings.get(innings.id, 0) >= current_over
        )
        summaries.append(
            MatchSummaryResponse(
                id=match.id,
                title=match.title,
                team_a=match.team_a,
                team_b=match.team_b,
                status=match.status,  # type: ignore[arg-type]
                is_demo=match.is_demo,
                overs_per_innings=match.overs_per_innings,
                current_cycle=match.current_cycle,
                current_innings=match.current_innings_number,
                current_seq=match.current_seq,
                open_prediction_over=_compute_open_prediction_over(
                    match=match,
                    innings=innings,
                    has_delivery_in_current_over=has_started_over,
                ),
                scoreboard=_build_scoreboard_summary(match, innings),
                last_ball_at=match.last_ball_at,
            )
        )

    return MatchesListResponse(matches=summaries)


async def get_match_detail(session: AsyncSession, match_id: str) -> MatchDetailResponse:
    """Return detailed state and current-cycle innings list for a match."""
    match = await session.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    innings_rows = list(
        await session.scalars(
            select(Innings)
            .where(Innings.match_id == match.id, Innings.cycle_number == match.current_cycle)
            .order_by(Innings.innings_number.asc())
        )
    )
    current_innings = next(
        (row for row in innings_rows if row.innings_number == match.current_innings_number),
        None,
    )
    has_started_over = False
    if current_innings is not None:
        current_over = (current_innings.legal_balls // BALLS_PER_OVER) + 1
        max_over = await session.scalar(
            select(func.max(Delivery.over_number)).where(Delivery.innings_id == current_innings.id)
        )
        has_started_over = max_over is not None and int(max_over) >= current_over

    return MatchDetailResponse(
        id=match.id,
        title=match.title,
        team_a=match.team_a,
        team_b=match.team_b,
        status=match.status,  # type: ignore[arg-type]
        is_demo=match.is_demo,
        overs_per_innings=match.overs_per_innings,
        current_cycle=match.current_cycle,
        current_innings=match.current_innings_number,
        current_seq=match.current_seq,
        open_prediction_over=_compute_open_prediction_over(
            match=match,
            innings=current_innings,
            has_delivery_in_current_over=has_started_over,
        ),
        scoreboard=_build_scoreboard_summary(match, current_innings),
        last_ball_at=match.last_ball_at,
        innings_list=[_build_innings_overview(row) for row in innings_rows],
    )


async def list_balls_since(
    session: AsyncSession,
    match_id: str,
    *,
    since: int = 0,
    limit: int = 200,
) -> BallsListResponse:
    """Return deliveries with `seq > since` in strictly ascending match sequence order."""
    match = await session.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    earliest_seq = await session.scalar(
        select(func.min(Delivery.seq)).where(Delivery.match_id == match.id)
    )
    rows = list(
        await session.scalars(
            select(Delivery)
            .where(Delivery.match_id == match.id, Delivery.seq > since)
            .order_by(Delivery.seq.asc())
            .limit(limit + 1)
        )
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    history_truncated = earliest_seq is not None and (since + 1) < int(earliest_seq)

    return BallsListResponse(
        balls=[_build_ball_response(row) for row in page_rows],
        has_more=has_more,
        latest_seq=match.current_seq,
        earliest_available_seq=int(earliest_seq) if earliest_seq is not None else None,
        history_truncated=history_truncated,
    )


async def get_scoreboard_detail(
    session: AsyncSession,
    match_id: str,
    *,
    cycle: int | None = None,
    innings_number: int | None = None,
) -> ScoreboardDetailResponse:
    """Compute authoritative full scoreboard directly from persisted delivery rows."""
    match = await session.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    target_cycle = cycle if cycle is not None else match.current_cycle
    target_innings_number = (
        innings_number if innings_number is not None else match.current_innings_number
    )

    cycle_innings = list(
        await session.scalars(
            select(Innings)
            .where(Innings.match_id == match.id, Innings.cycle_number == target_cycle)
            .order_by(Innings.innings_number.asc())
        )
    )
    selected_innings = next(
        (row for row in cycle_innings if row.innings_number == target_innings_number),
        None,
    )
    if selected_innings is None:
        raise AppError(
            code="INNINGS_NOT_FOUND",
            message=(
                f"Innings {target_innings_number} for cycle {target_cycle} "
                f"was not found for match '{match_id}'"
            ),
            status_code=status.HTTP_404_NOT_FOUND,
        )

    delivery_rows = list(
        await session.scalars(
            select(Delivery)
            .where(Delivery.innings_id == selected_innings.id)
            .order_by(Delivery.seq.asc())
        )
    )
    records = [
        DeliveryRecord(
            seq=row.seq,
            over_number=row.over_number,
            delivery_in_over=row.delivery_in_over,
            legal_ball_number=row.legal_ball_number,
            batter=row.batter,
            non_striker=row.non_striker,
            bowler=row.bowler,
            batter_runs=row.batter_runs,
            extra_runs=row.extra_runs,
            extras_type=row.extras_type,
            total_runs=row.total_runs,
            is_legal=row.is_legal,
            is_wicket=row.is_wicket,
            wicket_type=row.wicket_type,
            dismissed_batter=row.dismissed_batter,
            cumulative_runs=row.cumulative_runs,
            cumulative_wickets=row.cumulative_wickets,
            cumulative_legal_balls=row.cumulative_legal_balls,
        )
        for row in delivery_rows
    ]
    stats = compute_innings_statistics(
        records,
        batting_team=selected_innings.batting_team,
        bowling_team=selected_innings.bowling_team,
        innings_number=selected_innings.innings_number,
        overs_per_innings=match.overs_per_innings,
        target_runs=selected_innings.target_runs,
        status=selected_innings.status,
    )
    sb = stats.scoreboard

    return ScoreboardDetailResponse(
        match_id=match.id,
        cycle=selected_innings.cycle_number,
        innings=selected_innings.innings_number,
        batting_team=sb.batting_team,
        bowling_team=sb.bowling_team,
        status=sb.status,
        runs=sb.runs,
        wickets=sb.wickets,
        legal_balls=sb.legal_balls,
        overs=sb.overs,
        run_rate=sb.run_rate,
        target_runs=sb.target_runs,
        required_run_rate=sb.required_run_rate,
        extras=ExtrasBreakdownResponse(
            total=sb.extras.total,
            wides=sb.extras.wides,
            no_balls=sb.extras.no_balls,
            byes=sb.extras.byes,
            leg_byes=sb.extras.leg_byes,
            penalties=sb.extras.penalties,
        ),
        batters=[
            BatterStatsResponse(
                batter=b.batter,
                runs=b.runs,
                balls_faced=b.balls_faced,
                fours=b.fours,
                sixes=b.sixes,
                strike_rate=b.strike_rate,
                is_out=b.is_out,
                dismissal_type=b.dismissal_type,
            )
            for b in stats.batters
        ],
        bowlers=[
            BowlerStatsResponse(
                bowler=bw.bowler,
                legal_balls=bw.legal_balls,
                overs=bw.overs,
                maidens=bw.maidens,
                runs_conceded=bw.runs_conceded,
                wickets=bw.wickets,
                wides=bw.wides,
                no_balls=bw.no_balls,
                economy=bw.economy,
            )
            for bw in stats.bowlers
        ],
        overs_summary=[
            OverSummaryResponse(
                over=ov.over_number,
                runs=ov.runs,
                batter_runs=ov.batter_runs,
                extra_runs=ov.extra_runs,
                wickets=ov.wickets,
                legal_balls=ov.legal_balls,
                deliveries=ov.deliveries,
                is_complete=ov.is_complete,
                is_maiden=ov.is_maiden,
            )
            for ov in stats.overs_summary
        ],
        fall_of_wickets=[
            FallOfWicketResponse(
                wicket_number=fw.wicket_number,
                runs=fw.runs,
                overs=fw.overs,
                batter=fw.batter,
                wicket_type=fw.wicket_type,
                seq=fw.seq,
            )
            for fw in stats.fall_of_wickets
        ],
        innings_overview=[_build_innings_overview(row) for row in cycle_innings],
        partnerships=[
            PartnershipStatsResponse(
                wicket_number=p.wicket_number,
                batter_1=p.batter_1,
                batter_2=p.batter_2,
                runs=p.runs,
                balls=p.balls,
                batter_1_runs=p.batter_1_runs,
                batter_2_runs=p.batter_2_runs,
                extras=p.extras,
                is_active=p.is_active,
            )
            for p in stats.partnerships
        ],
        current_partnership=next(
            (
                PartnershipStatsResponse(
                    wicket_number=p.wicket_number,
                    batter_1=p.batter_1,
                    batter_2=p.batter_2,
                    runs=p.runs,
                    balls=p.balls,
                    batter_1_runs=p.batter_1_runs,
                    batter_2_runs=p.batter_2_runs,
                    extras=p.extras,
                    is_active=p.is_active,
                )
                for p in stats.partnerships
                if p.is_active
            ),
            None,
        ),
        current_striker=stats.current_striker,
        current_non_striker=stats.current_non_striker,
        current_bowler=stats.current_bowler,
        yet_to_bat=(
            [
                player
                for player in DEFAULT_SQUADS[selected_innings.batting_team].batters
                if player not in {b.batter for b in stats.batters}
            ]
            if match.is_demo and selected_innings.batting_team in DEFAULT_SQUADS
            else []
        ),
    )
