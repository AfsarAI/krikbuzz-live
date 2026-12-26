"""Transactional PostgreSQL services for predictions, settlement, and leaderboards."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from fastapi import status
from sqlalchemy import case, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.exceptions import AppError
from app.matches.models import Delivery, Innings, Match
from app.predictions.models import OverSettlement, Prediction, PredictionStatus, SettlementReason
from app.predictions.schemas import (
    LeaderboardEntryResponse,
    LeaderboardResponse,
    MyPredictionsResponse,
    PredictionResponse,
    PredictionSummaryResponse,
)
from app.predictions.scoring import (
    POINTS_ADJACENT,
    POINTS_EXACT,
    VALID_BUCKETS,
    PredictionBucket,
    bucket_of,
    score_prediction,
)


@dataclass(frozen=True, slots=True)
class SettledOverSummary:
    """Committed over settlement summary emitted as a post-commit WebSocket event."""

    match_id: str
    cycle: int
    innings: int
    over: int
    actual_runs: int
    winning_bucket: PredictionBucket
    deliveries_count: int
    legal_balls: int
    settlement_reason: SettlementReason
    predictions_scored: int
    settled_at_seq: int
    settled_at: datetime


def build_prediction_response(prediction: Prediction) -> PredictionResponse:
    """Map a `Prediction` ORM model to its public API representation."""
    return PredictionResponse(
        id=prediction.id,
        match_id=prediction.match_id,
        cycle=prediction.cycle_number,
        innings=prediction.innings_number,
        over=prediction.over_number,
        bucket=prediction.bucket,  # type: ignore[arg-type]
        status=prediction.status,  # type: ignore[arg-type]
        actual_runs=prediction.actual_runs,
        points_awarded=prediction.points_awarded,
        created_at=prediction.created_at,
        scored_at=prediction.scored_at,
    )


async def submit_prediction(
    session: AsyncSession,
    *,
    match_id: str,
    user_id: uuid.UUID,
    innings: int,
    over: int,
    bucket: PredictionBucket,
    cycle: int | None = None,
) -> Prediction:
    """Persist one prediction atomically under `FOR SHARE` match/innings locks.

    Lock hierarchy matches all writers: `matches` -> `innings` -> `deliveries` /
    `over_settlements` / `predictions`. `FOR SHARE` allows parallel fan submissions
    while strictly serializing against `record_delivery()`'s `FOR UPDATE`.
    """
    try:
        match = await session.scalar(
            select(Match).where(Match.id == match_id).with_for_update(read=True)
        )
        if match is None:
            raise AppError(
                code="MATCH_NOT_FOUND",
                message=f"Match '{match_id}' was not found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if cycle is not None and cycle != match.current_cycle:
            raise AppError(
                code="CYCLE_CHANGED",
                message=(
                    f"Match cycle changed from {cycle} to {match.current_cycle}; "
                    "refresh before submitting a prediction"
                ),
                status_code=status.HTTP_409_CONFLICT,
                details={"expected_cycle": cycle, "current_cycle": match.current_cycle},
            )
        if match.status != "live":
            raise AppError(
                code="MATCH_NOT_LIVE",
                message="Predictions are only accepted while the match is live",
                status_code=status.HTTP_409_CONFLICT,
                details={"match_status": match.status},
            )
        if not (1 <= over <= match.overs_per_innings):
            raise AppError(
                code="INVALID_OVER",
                message=f"Over must be between 1 and {match.overs_per_innings}",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details={"overs_per_innings": match.overs_per_innings},
            )
        if innings < match.current_innings_number:
            raise AppError(
                code="INNINGS_CLOSED",
                message=f"Innings {innings} is already closed",
                status_code=status.HTTP_409_CONFLICT,
            )
        if innings > match.current_innings_number:
            raise AppError(
                code="INNINGS_NOT_STARTED",
                message=f"Innings {innings} has not started yet",
                status_code=status.HTTP_409_CONFLICT,
            )

        # Combine innings FOR SHARE lock with both lock-boundary EXISTS checks while
        # strictly preserving `matches -> innings` lock acquisition order.
        has_delivery_expr = exists().where(
            Delivery.innings_id == Innings.id,
            Delivery.over_number == over,
        )
        has_settlement_expr = exists().where(
            OverSettlement.innings_id == Innings.id,
            OverSettlement.over_number == over,
        )
        innings_check = (
            await session.execute(
                select(
                    Innings.status,
                    has_delivery_expr.label("has_delivery"),
                    has_settlement_expr.label("has_settlement"),
                )
                .where(
                    Innings.match_id == match.id,
                    Innings.cycle_number == match.current_cycle,
                    Innings.innings_number == innings,
                )
                .with_for_update(read=True)
            )
        ).one_or_none()
        if innings_check is None or innings_check.status != "live":
            raise AppError(
                code="INNINGS_CLOSED",
                message=f"Innings {innings} is not currently accepting predictions",
                status_code=status.HTTP_409_CONFLICT,
            )

        # First persisted delivery (legal OR illegal wide/no-ball) locks the over.
        if innings_check.has_delivery:
            raise AppError(
                code="PREDICTION_LOCKED",
                message=f"Over {over} has already started and is locked for predictions",
                status_code=status.HTTP_409_CONFLICT,
            )

        # Defense in depth against any already-settled over marker.
        if innings_check.has_settlement:
            raise AppError(
                code="PREDICTION_LOCKED",
                message=f"Over {over} has already been settled and is locked for predictions",
                status_code=status.HTTP_409_CONFLICT,
            )

        insert_stmt = (
            pg_insert(Prediction)
            .values(
                match_id=match.id,
                cycle_number=match.current_cycle,
                innings_number=innings,
                over_number=over,
                user_id=user_id,
                bucket=bucket,
                status="pending",
            )
            .returning(Prediction)
        )
        try:
            prediction = await session.scalar(insert_stmt)
            if prediction is None:
                raise RuntimeError("INSERT ... RETURNING returned no prediction row")
            await session.commit()
        except IntegrityError as exc:
            orig = exc.orig
            sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
            if sqlstate == "23505":
                raise AppError(
                    code="DUPLICATE_PREDICTION",
                    message=f"You have already submitted a prediction for over {over}",
                    status_code=status.HTTP_409_CONFLICT,
                ) from exc
            raise
    except Exception:
        await session.rollback()
        raise

    return prediction


async def settle_over_in_tx(
    session: AsyncSession,
    *,
    match: Match,
    innings: Innings,
    over_number: int,
    trigger_seq: int,
    reason: SettlementReason,
    settled_at: datetime,
) -> SettledOverSummary | None:
    """Atomically settle an over inside the caller's open DB transaction.

    Uses `INSERT ... ON CONFLICT DO NOTHING RETURNING id` on `over_settlements`
    so concurrent workers or retries can never double-score rows or emit
    duplicate `prediction_scored` events. Does NOT commit or roll back.
    """
    agg_row = (
        await session.execute(
            select(
                func.coalesce(func.sum(Delivery.total_runs), 0).label("actual_runs"),
                func.count(Delivery.id).label("deliveries_count"),
                func.count(Delivery.id).filter(Delivery.is_legal.is_(True)).label("legal_balls"),
            ).where(
                Delivery.innings_id == innings.id,
                Delivery.over_number == over_number,
            )
        )
    ).one()

    deliveries_count = int(agg_row.deliveries_count)
    if deliveries_count < 1:
        return None
    actual_runs = int(agg_row.actual_runs)
    legal_balls = int(agg_row.legal_balls)
    winning_bucket = bucket_of(actual_runs)
    score_by_bucket = {bucket: score_prediction(bucket, actual_runs) for bucket in VALID_BUCKETS}

    insert_stmt = (
        pg_insert(OverSettlement)
        .values(
            match_id=match.id,
            innings_id=innings.id,
            cycle_number=innings.cycle_number,
            innings_number=innings.innings_number,
            over_number=over_number,
            actual_runs=actual_runs,
            winning_bucket=winning_bucket,
            deliveries_count=deliveries_count,
            legal_balls=legal_balls,
            settlement_reason=reason,
            trigger_seq=trigger_seq,
            predictions_scored=0,
            settled_at=settled_at,
        )
        .on_conflict_do_nothing(
            index_elements=["match_id", "cycle_number", "innings_number", "over_number"]
        )
        .returning(OverSettlement.id)
    )
    settlement_id = await session.scalar(insert_stmt)
    if settlement_id is None:
        return None

    points_case = case(
        *((Prediction.bucket == bucket, points) for bucket, points in score_by_bucket.items()),
        else_=0,
    )
    update_stmt = (
        update(Prediction)
        .where(
            Prediction.match_id == match.id,
            Prediction.cycle_number == innings.cycle_number,
            Prediction.innings_number == innings.innings_number,
            Prediction.over_number == over_number,
            Prediction.status == "pending",
        )
        .values(
            actual_runs=actual_runs,
            points_awarded=points_case,
            status="scored",
            scored_at=settled_at,
        )
        .returning(Prediction.id)
        .execution_options(synchronize_session=False)
    )
    updated_ids = list(await session.scalars(update_stmt))
    predictions_scored = len(updated_ids)

    if predictions_scored > 0:
        await session.execute(
            update(OverSettlement)
            .where(OverSettlement.id == settlement_id)
            .values(predictions_scored=predictions_scored)
            .execution_options(synchronize_session=False)
        )

    return SettledOverSummary(
        match_id=match.id,
        cycle=innings.cycle_number,
        innings=innings.innings_number,
        over=over_number,
        actual_runs=actual_runs,
        winning_bucket=winning_bucket,
        deliveries_count=deliveries_count,
        legal_balls=legal_balls,
        settlement_reason=reason,
        predictions_scored=predictions_scored,
        settled_at_seq=trigger_seq,
        settled_at=settled_at,
    )


async def void_future_innings_predictions_in_tx(
    session: AsyncSession,
    *,
    match_id: str,
    cycle_number: int,
    innings_number: int,
    after_over_number: int,
    voided_at: datetime,
) -> int:
    """Void pending predictions for unstarted overs after an innings finishes early.

    Must execute inside the caller's open DB transaction; does NOT commit or roll back.
    """
    stmt = (
        update(Prediction)
        .where(
            Prediction.match_id == match_id,
            Prediction.cycle_number == cycle_number,
            Prediction.innings_number == innings_number,
            Prediction.over_number > after_over_number,
            Prediction.status == "pending",
        )
        .values(
            actual_runs=None,
            points_awarded=None,
            status="void",
            scored_at=voided_at,
        )
        .returning(Prediction.id)
        .execution_options(synchronize_session=False)
    )
    return len(list(await session.scalars(stmt)))


async def void_cycle_predictions_in_tx(
    session: AsyncSession,
    *,
    match_id: str,
    cycle_number: int,
    voided_at: datetime,
) -> int:
    """Void all remaining pending predictions in an outgoing cycle on reset.

    Must execute inside the caller's open DB transaction; does NOT commit or roll back.
    """
    stmt = (
        update(Prediction)
        .where(
            Prediction.match_id == match_id,
            Prediction.cycle_number == cycle_number,
            Prediction.status == "pending",
        )
        .values(
            actual_runs=None,
            points_awarded=None,
            status="void",
            scored_at=voided_at,
        )
        .returning(Prediction.id)
        .execution_options(synchronize_session=False)
    )
    return len(list(await session.scalars(stmt)))


async def get_my_predictions(
    session: AsyncSession,
    *,
    match_id: str,
    user_id: uuid.UUID,
    cycle: int | None = None,
    innings: int | None = None,
    status_filter: PredictionStatus | None = None,
    limit: int = 50,
) -> MyPredictionsResponse:
    """Return authenticated user's prediction history and summary for one match."""
    match_exists = await session.scalar(select(exists().where(Match.id == match_id)))
    if not match_exists:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    summary_filters = [Prediction.match_id == match_id, Prediction.user_id == user_id]
    if cycle is not None:
        summary_filters.append(Prediction.cycle_number == cycle)

    summary_row = (
        await session.execute(
            select(
                func.coalesce(
                    func.sum(Prediction.points_awarded).filter(Prediction.status == "scored"),
                    0,
                ).label("total_points"),
                func.count(Prediction.id)
                .filter(
                    Prediction.status == "scored",
                    Prediction.points_awarded == POINTS_EXACT,
                )
                .label("exact_hits"),
                func.count(Prediction.id)
                .filter(
                    Prediction.status == "scored",
                    Prediction.points_awarded == POINTS_ADJACENT,
                )
                .label("adjacent_hits"),
                func.count(Prediction.id)
                .filter(Prediction.status == "scored")
                .label("predictions_scored"),
                func.count(Prediction.id)
                .filter(Prediction.status == "pending")
                .label("predictions_pending"),
                func.count(Prediction.id)
                .filter(Prediction.status == "void")
                .label("predictions_void"),
            ).where(*summary_filters)
        )
    ).one()

    list_filters = [*summary_filters]
    if innings is not None:
        list_filters.append(Prediction.innings_number == innings)
    if status_filter is not None:
        list_filters.append(Prediction.status == status_filter)

    rows = list(
        await session.scalars(
            select(Prediction)
            .where(*list_filters)
            .order_by(Prediction.created_at.desc(), Prediction.id.desc())
            .limit(limit)
        )
    )

    return MyPredictionsResponse(
        match_id=match_id,
        summary=PredictionSummaryResponse(
            total_points=int(summary_row.total_points),
            exact_hits=int(summary_row.exact_hits),
            adjacent_hits=int(summary_row.adjacent_hits),
            predictions_scored=int(summary_row.predictions_scored),
            predictions_pending=int(summary_row.predictions_pending),
            predictions_void=int(summary_row.predictions_void),
        ),
        predictions=[build_prediction_response(row) for row in rows],
    )


async def get_leaderboard(
    session: AsyncSession,
    *,
    match_id: str,
    cycle: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> LeaderboardResponse:
    """Return deterministically ranked public leaderboard from scored predictions only."""
    match_exists = await session.scalar(select(exists().where(Match.id == match_id)))
    if not match_exists:
        raise AppError(
            code="MATCH_NOT_FOUND",
            message=f"Match '{match_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    filters = [Prediction.match_id == match_id, Prediction.status == "scored"]
    if cycle is not None:
        filters.append(Prediction.cycle_number == cycle)

    points_expr = func.coalesce(func.sum(Prediction.points_awarded), 0)
    exact_hits_expr = func.count(Prediction.id).filter(Prediction.points_awarded == POINTS_EXACT)
    adjacent_hits_expr = func.count(Prediction.id).filter(
        Prediction.points_awarded == POINTS_ADJACENT
    )
    scored_count_expr = func.count(Prediction.id)
    earliest_exact_expr = func.min(Prediction.scored_at).filter(
        Prediction.points_awarded == POINTS_EXACT
    )
    total_ranked_expr = func.count().over()

    rows = (
        await session.execute(
            select(
                Prediction.user_id,
                User.name,
                points_expr.label("points"),
                exact_hits_expr.label("exact_hits"),
                adjacent_hits_expr.label("adjacent_hits"),
                scored_count_expr.label("predictions_scored"),
                total_ranked_expr.label("total_ranked"),
            )
            .join(User, User.id == Prediction.user_id)
            .where(*filters)
            .group_by(Prediction.user_id, User.name)
            .order_by(
                points_expr.desc(),
                exact_hits_expr.desc(),
                adjacent_hits_expr.desc(),
                earliest_exact_expr.asc().nulls_last(),
                Prediction.user_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    if rows:
        total_ranked = int(rows[0].total_ranked)
    elif offset > 0:
        total_ranked = int(
            await session.scalar(
                select(func.count(func.distinct(Prediction.user_id))).where(*filters)
            )
            or 0
        )
    else:
        total_ranked = 0

    scope: Literal["cumulative", "cycle"] = "cycle" if cycle is not None else "cumulative"
    leaderboard = [
        LeaderboardEntryResponse(
            rank=offset + idx + 1,
            user_id=row.user_id,
            name=row.name,
            points=int(row.points),
            exact_hits=int(row.exact_hits),
            adjacent_hits=int(row.adjacent_hits),
            predictions_scored=int(row.predictions_scored),
        )
        for idx, row in enumerate(rows)
    ]

    return LeaderboardResponse(
        match_id=match_id,
        scope=scope,
        cycle=cycle,
        total_ranked=total_ranked,
        limit=limit,
        offset=offset,
        leaderboard=leaderboard,
    )
