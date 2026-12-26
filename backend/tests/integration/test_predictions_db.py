"""PostgreSQL integration, concurrency, idempotency, and rollback tests for M4 predictions."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.auth.models import User
from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.matches import service as matches_service
from app.matches.models import Delivery, Innings, Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery, reset_match_cycle
from app.predictions.models import OverSettlement, Prediction
from app.predictions.service import get_leaderboard, settle_over_in_tx, submit_prediction

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$dGVzdHNhbHQ$dGVzdGhhc2g"


async def _ensure_pg_or_skip() -> DatabaseManager:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        db_pool_size=15,
        db_max_overflow=15,
    )
    db = DatabaseManager(settings)
    health = await db.check_health()
    if not health.ok:
        await db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return db


async def _create_test_users(db: DatabaseManager, prefix: str, count: int) -> list[User]:
    users: list[User] = []
    async with db.session_factory() as session:
        for idx in range(count):
            user = User(
                email=f"{prefix}-u{idx}@example.invalid",
                name=f"Fan {prefix[-4:]} #{idx}",
                password_hash=_DUMMY_HASH,
                role="fan",
                is_active=True,
            )
            session.add(user)
            users.append(user)
        await session.commit()
        for user in users:
            await session.refresh(user)
    return users


async def _cleanup(db: DatabaseManager, match_id: str, user_ids: list[uuid.UUID]) -> None:
    async with db.session_factory() as session:
        await session.execute(delete(Match).where(Match.id == match_id))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()
    await db.dispose()


async def _complete_over_with_dots(
    db: DatabaseManager, match_id: str, *, bowler: str = "M. Starc"
) -> None:
    for _ in range(6):
        async with db.session_factory() as session:
            await record_delivery(
                session,
                match_id,
                DeliveryInput("R. Sharma", "V. Kohli", bowler, batter_runs=0),
            )


@pytest.mark.integration
async def test_predictions_and_settlements_constraints_cascades_and_no_delivery_fk() -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-ck-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4ck-{tag}", 2)
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="M4 Constraint Test",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=3,
            )
            innings_id = await session.scalar(
                select(Innings.id).where(Innings.match_id == match_id)
            )
            assert innings_id is not None

        now = datetime.now(UTC)

        # Invalid CHECK constraint cases on predictions.
        bad_prediction_cases: list[dict[str, object]] = [
            {
                "cycle": 0,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 3,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 0,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-6",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "11+",
                "status": "won",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            # State consistency violations
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": 4,
                "pts": None,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": 10,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "scored",
                "runs": None,
                "pts": 10,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "scored",
                "runs": -1,
                "pts": 10,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "scored",
                "runs": 4,
                "pts": 5,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "scored",
                "runs": 4,
                "pts": 10,
                "scored_at": None,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "void",
                "runs": 4,
                "pts": None,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "void",
                "runs": None,
                "pts": 0,
                "scored_at": now,
            },
            {
                "cycle": 1,
                "inn": 1,
                "over": 1,
                "bucket": "0-5",
                "status": "void",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
            # Composite FK to nonexistent innings 2
            {
                "cycle": 1,
                "inn": 2,
                "over": 1,
                "bucket": "0-5",
                "status": "pending",
                "runs": None,
                "pts": None,
                "scored_at": None,
            },
        ]
        for case in bad_prediction_cases:
            async with db.session_factory() as session:
                with pytest.raises(IntegrityError):
                    await session.execute(
                        text(
                            """
                            INSERT INTO predictions (
                                match_id, cycle_number, innings_number, over_number,
                                user_id, bucket, status, actual_runs, points_awarded, scored_at
                            ) VALUES (
                                :mid, :cycle, :inn, :over, :uid, :bucket,
                                :status, :runs, :pts, :scored_at
                            )
                            """
                        ),
                        {"mid": match_id, "uid": users[0].id, **case},
                    )
                    await session.commit()
                await session.rollback()

        # Valid prediction insert + duplicate rejection (uq_predictions_user_over).
        async with db.session_factory() as session:
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=1,
                    user_id=users[0].id,
                    bucket="0-5",
                    status="pending",
                )
            )
            # Also verify no upper cap on actual_runs for scored rows (e.g., 42 runs).
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=2,
                    user_id=users[0].id,
                    bucket="11+",
                    status="scored",
                    actual_runs=42,
                    points_awarded=10,
                    scored_at=now,
                )
            )
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=3,
                    user_id=users[1].id,
                    bucket="6-10",
                    status="void",
                    actual_runs=None,
                    points_awarded=None,
                    scored_at=now,
                )
            )
            await session.commit()

        async with db.session_factory() as session:
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=1,
                    user_id=users[0].id,
                    bucket="11+",
                    status="pending",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # Invalid over_settlements CHECK constraints.
        bad_settlement_cases: list[dict[str, object]] = [
            {
                "runs": -1,
                "bucket": "0-5",
                "deliv": 6,
                "legal": 6,
                "reason": "over_completed",
                "seq": 6,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-6",
                "deliv": 6,
                "legal": 6,
                "reason": "over_completed",
                "seq": 6,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-5",
                "deliv": 0,
                "legal": 0,
                "reason": "over_completed",
                "seq": 6,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-5",
                "deliv": 6,
                "legal": 7,
                "reason": "over_completed",
                "seq": 6,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-5",
                "deliv": 6,
                "legal": 6,
                "reason": "aborted",
                "seq": 6,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-5",
                "deliv": 6,
                "legal": 6,
                "reason": "over_completed",
                "seq": 0,
                "scored": 0,
            },
            {
                "runs": 5,
                "bucket": "0-5",
                "deliv": 6,
                "legal": 6,
                "reason": "over_completed",
                "seq": 6,
                "scored": -1,
            },
        ]
        for case in bad_settlement_cases:
            async with db.session_factory() as session:
                with pytest.raises(IntegrityError):
                    await session.execute(
                        text(
                            """
                            INSERT INTO over_settlements (
                                match_id, innings_id, cycle_number, innings_number, over_number,
                                actual_runs, winning_bucket, deliveries_count, legal_balls,
                                settlement_reason, trigger_seq, predictions_scored
                            ) VALUES (
                                :mid, :iid, 1, 1, 1,
                                :runs, :bucket, :deliv, :legal,
                                :reason, :seq, :scored
                            )
                            """
                        ),
                        {"mid": match_id, "iid": innings_id, **case},
                    )
                    await session.commit()
                await session.rollback()

        # Complete Over 1 via real scoring so OverSettlement exists with trigger_seq=6.
        await _complete_over_with_dots(db, match_id)

        # Duplicate over_settlements context rejected (uq_over_settlements_context).
        async with db.session_factory() as session:
            session.add(
                OverSettlement(
                    match_id=match_id,
                    innings_id=innings_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=1,
                    actual_runs=0,
                    winning_bucket="0-5",
                    deliveries_count=6,
                    legal_balls=6,
                    settlement_reason="over_completed",
                    trigger_seq=6,
                    predictions_scored=0,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # trigger_seq survives delivery deletion (no FK to deliveries).
        async with db.session_factory() as session:
            await session.execute(delete(Delivery).where(Delivery.match_id == match_id))
            await session.commit()
            settlement = await session.scalar(
                select(OverSettlement).where(
                    OverSettlement.match_id == match_id,
                    OverSettlement.over_number == 1,
                )
            )
            assert settlement is not None
            assert settlement.trigger_seq == 6

        # Deleting a user cascades only that user's predictions.
        async with db.session_factory() as session:
            await session.execute(delete(User).where(User.id == users[0].id))
            await session.commit()
            remaining_preds = list(
                await session.scalars(select(Prediction).where(Prediction.match_id == match_id))
            )
            assert len(remaining_preds) == 1
            assert remaining_preds[0].user_id == users[1].id

        # Deleting the match cascades remaining predictions and over_settlements.
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
            assert (
                await session.scalar(
                    select(func.count(Prediction.id)).where(Prediction.match_id == match_id)
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count(OverSettlement.id)).where(OverSettlement.match_id == match_id)
                )
                == 0
            )
    finally:
        await _cleanup(db, match_id, [u.id for u in users])


@pytest.mark.integration
async def test_duplicate_prediction_race_allows_exactly_one_row() -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-dup-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4dup-{tag}", 1)
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Duplicate Race Match",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=3,
            )

        barrier = asyncio.Barrier(5)

        async def _submit() -> str:
            async with db.session_factory() as session:
                await barrier.wait()
                try:
                    await submit_prediction(
                        session,
                        match_id=match_id,
                        user_id=users[0].id,
                        innings=1,
                        over=1,
                        bucket="6-10",
                    )
                    return "ok"
                except AppError as exc:
                    assert exc.status_code == 409
                    return exc.code

        outcomes = await asyncio.gather(*[_submit() for _ in range(5)])
        assert outcomes.count("ok") == 1
        assert outcomes.count("DUPLICATE_PREDICTION") == 4

        async with db.session_factory() as session:
            row_count = await session.scalar(
                select(func.count(Prediction.id)).where(Prediction.match_id == match_id)
            )
            assert row_count == 1
    finally:
        await _cleanup(db, match_id, [u.id for u in users])


@pytest.mark.integration
@pytest.mark.parametrize("extras_type", ["wide", "no_ball"])
async def test_lock_boundary_race_barrier_serializes_with_illegal_delivery(
    extras_type: str,
) -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-lock-{extras_type}-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4lk-{extras_type[:2]}-{tag}", 2)
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title=f"Lock Barrier ({extras_type})",
                team_a="IND XI",
                team_b="ENG XI",
                overs_per_innings=3,
            )

        # 1. Deterministic lock blocking: delivery tx holds FOR UPDATE while prediction waits.
        lock_held = asyncio.Event()
        release_delivery = asyncio.Event()

        async def _hold_delivery_and_bowl_illegal() -> None:
            async with db.session_factory() as session:
                match = await session.scalar(
                    select(Match).where(Match.id == match_id).with_for_update()
                )
                assert match is not None
                lock_held.set()
                await release_delivery.wait()
                innings = await session.scalar(
                    select(Innings)
                    .where(
                        Innings.match_id == match_id,
                        Innings.cycle_number == 1,
                        Innings.innings_number == 1,
                    )
                    .with_for_update()
                )
                assert innings is not None
                session.add(
                    Delivery(
                        match_id=match_id,
                        innings_id=innings.id,
                        cycle_number=1,
                        innings_number=1,
                        seq=1,
                        over_number=1,
                        delivery_in_over=1,
                        legal_ball_number=None,
                        batter="R. Sharma",
                        non_striker="V. Kohli",
                        bowler="M. Starc",
                        batter_runs=0,
                        extra_runs=1,
                        extras_type=extras_type,
                        total_runs=1,
                        is_legal=False,
                        cumulative_runs=1,
                        cumulative_wickets=0,
                        cumulative_legal_balls=0,
                    )
                )
                innings.total_runs = 1
                match.current_seq = 1
                await session.commit()

        async def _try_predict_over_1() -> AppError:
            await lock_held.wait()
            async with db.session_factory() as session:
                with pytest.raises(AppError) as exc_info:
                    await submit_prediction(
                        session,
                        match_id=match_id,
                        user_id=users[0].id,
                        innings=1,
                        over=1,
                        bucket="0-5",
                    )
                return exc_info.value

        holder_task = asyncio.create_task(_hold_delivery_and_bowl_illegal())
        predict_task = asyncio.create_task(_try_predict_over_1())

        try:
            # Wait deterministically until PostgreSQL reports predict_task waiting on a lock.
            # Roll back between polls so PostgreSQL refreshes the pg_stat_activity snapshot.
            saw_lock_wait = False
            async with db.session_factory() as observer:
                for _ in range(200):
                    waiting = await observer.scalar(
                        text(
                            """
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE datname = current_database()
                              AND pid <> pg_backend_pid()
                              AND wait_event_type = 'Lock'
                              AND query LIKE '%matches%'
                            """
                        )
                    )
                    await observer.rollback()
                    if waiting and int(waiting) >= 1:
                        saw_lock_wait = True
                        break
                    await asyncio.sleep(0.01)
            assert saw_lock_wait, "submit_prediction did not block on matches FOR UPDATE lock"
            assert not predict_task.done()
        finally:
            release_delivery.set()
            await holder_task
            err = await predict_task

        assert err.status_code == 409
        assert err.code == "PREDICTION_LOCKED"

        # 2. Concurrent barrier race on Over 2: submit_prediction vs record_delivery(wide/no_ball).
        await _complete_over_with_dots(db, match_id)
        barrier = asyncio.Barrier(2)

        async def _race_predict() -> str:
            async with db.session_factory() as session:
                await barrier.wait()
                try:
                    await submit_prediction(
                        session,
                        match_id=match_id,
                        user_id=users[1].id,
                        innings=1,
                        over=2,
                        bucket="0-5",
                    )
                    return "predicted"
                except AppError as exc:
                    assert exc.status_code == 409
                    assert exc.code == "PREDICTION_LOCKED"
                    return "locked"

        async def _race_illegal_ball() -> str:
            async with db.session_factory() as session:
                await barrier.wait()
                cmd = DeliveryInput(
                    "R. Sharma",
                    "V. Kohli",
                    "P. Cummins",
                    extras_type=extras_type,  # type: ignore[arg-type]
                    extra_runs=1,
                )
                await record_delivery(session, match_id, cmd)
                return "bowled"

        pred_outcome, bowl_outcome = await asyncio.gather(_race_predict(), _race_illegal_ball())
        assert bowl_outcome == "bowled"
        assert pred_outcome in ("predicted", "locked")

        # Complete Over 2 and verify strictly serializable final DB state.
        await _complete_over_with_dots(db, match_id, bowler="P. Cummins")
        async with db.session_factory() as session:
            pred = await session.scalar(
                select(Prediction).where(
                    Prediction.match_id == match_id,
                    Prediction.over_number == 2,
                    Prediction.user_id == users[1].id,
                )
            )
            if pred_outcome == "predicted":
                assert pred is not None
                assert pred.status == "scored"
                assert pred.actual_runs == 1
                assert pred.points_awarded == 10
            else:
                assert pred is None
    finally:
        await _cleanup(db, match_id, [u.id for u in users])


@pytest.mark.integration
async def test_settlement_with_extras_all_out_cycle_reset_and_concurrent_workers() -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-settle-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4st-{tag}", 3)
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Settlement Lifecycle Match",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=3,
                is_demo=True,
            )

        # Predictions for Over 1 (will complete with extras = 8 runs -> "6-10"),
        # Over 2 (will end mid-over on 10th wicket), Over 3 (will be voided as unstarted).
        buckets = ("0-5", "6-10", "11+")
        async with db.session_factory() as session:
            for idx, user in enumerate(users):
                for over in (1, 2, 3):
                    await submit_prediction(
                        session,
                        match_id=match_id,
                        user_id=user.id,
                        innings=1,
                        over=over,
                        bucket=buckets[idx],  # type: ignore[arg-type]
                    )

        # Over 1: 8 deliveries (wide+no_ball+bye+leg_bye+4 legal = 6 legal balls, 8 total runs).
        over_1_balls = [
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", extras_type="wide", extra_runs=1),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", extras_type="no_ball", extra_runs=1),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=0),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=2),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", extras_type="bye", extra_runs=2),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", extras_type="leg_bye", extra_runs=1),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=1),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=0),
        ]
        last_res = None
        for cmd in over_1_balls:
            async with db.session_factory() as session:
                last_res = await record_delivery(session, match_id, cmd)
        assert last_res is not None
        assert last_res.prediction_settlement is not None
        assert last_res.prediction_settlement.actual_runs == 8
        assert last_res.prediction_settlement.winning_bucket == "6-10"
        assert last_res.prediction_settlement.deliveries_count == 8
        assert last_res.prediction_settlement.legal_balls == 6
        assert last_res.prediction_settlement.settlement_reason == "over_completed"
        assert last_res.prediction_settlement.predictions_scored == 3
        assert last_res.prediction_settlement.settled_at_seq == 8

        async with db.session_factory() as session:
            ov1_preds = list(
                await session.scalars(
                    select(Prediction).where(
                        Prediction.match_id == match_id,
                        Prediction.cycle_number == 1,
                        Prediction.over_number == 1,
                    )
                )
            )
            pts_by_user = {p.user_id: p.points_awarded for p in ov1_preds}
            assert pts_by_user[users[0].id] == 3  # 0-5 vs 6-10
            assert pts_by_user[users[1].id] == 10  # 6-10 exact
            assert pts_by_user[users[2].id] == 3  # 11+ vs 6-10

        # Take 10 wickets across Over 2 (10th wicket falls on Over 2 delivery 10 -> wait,
        # legal balls = 6 in Over 2 means over finishes; let's take 9 wickets on Over 2?
        # Wait: Over 2 has only 6 legal balls! Use 4 illegal run-outs/stumpings to reach 10 wickets
        # mid-over in Over 2! Legal ball 1..5 -> 5 wickets, plus 4 wides (stumped) + legal ball 6?
        # Actually easier: 5 wides (stumped) + 5 legal balls (bowled) = 10 wickets at 1.5!
        for i in range(5):
            async with db.session_factory() as session:
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput(
                        f"Bat{i}",
                        "Anchor",
                        "P. Cummins",
                        extras_type="wide",
                        extra_runs=1,
                        is_wicket=True,
                        wicket_type="stumped",
                        dismissed_batter=f"Bat{i}",
                        fielder="A. Carey",
                        incoming_batter=f"Bat{i + 1}",
                    ),
                )
        final_res = None
        for i in range(5, 10):
            async with db.session_factory() as session:
                final_res = await record_delivery(
                    session,
                    match_id,
                    DeliveryInput(
                        f"Bat{i}",
                        "Anchor",
                        "P. Cummins",
                        batter_runs=0,
                        is_wicket=True,
                        wicket_type="bowled",
                        dismissed_batter=f"Bat{i}",
                        incoming_batter=f"Bat{i + 1}" if i < 9 else None,
                    ),
                )
        assert final_res is not None
        assert final_res.computed.innings_completed is True
        assert final_res.computed.innings_end_reason == "all_out"
        assert final_res.prediction_settlement is not None
        assert final_res.prediction_settlement.settlement_reason == "innings_completed"
        assert final_res.prediction_settlement.actual_runs == 5  # 5 wides -> "0-5"
        assert final_res.prediction_settlement.deliveries_count == 10
        assert final_res.prediction_settlement.legal_balls == 5

        async with db.session_factory() as session:
            ov3_preds = list(
                await session.scalars(
                    select(Prediction).where(
                        Prediction.match_id == match_id,
                        Prediction.cycle_number == 1,
                        Prediction.over_number == 3,
                    )
                )
            )
            assert len(ov3_preds) == 3
            assert all(
                p.status == "void"
                and p.actual_runs is None
                and p.points_awarded is None
                and p.scored_at is not None
                for p in ov3_preds
            )

        # Reset match cycle: Cycle 2 Over 1 accepts fresh predictions without collision.
        async with db.session_factory() as session:
            match_c2, _inn_c2 = await reset_match_cycle(session, match_id)
            assert match_c2.current_cycle == 2

        async with db.session_factory() as session:
            for idx, user in enumerate(users):
                await submit_prediction(
                    session,
                    match_id=match_id,
                    user_id=user.id,
                    innings=1,
                    over=1,
                    bucket=buckets[idx],  # type: ignore[arg-type]
                )
                # Pending prediction on Cycle 2 Over 2 will be voided by next reset.
                await submit_prediction(
                    session,
                    match_id=match_id,
                    user_id=user.id,
                    innings=1,
                    over=2,
                    bucket="0-5",
                )

        # Insert 6 deliveries directly (bypassing record_delivery) so Cycle 2 Over 1 is unsettled,
        # then race 2 concurrent workers calling settle_over_in_tx() behind an asyncio.Barrier(2).
        async with db.session_factory() as session:
            m = await session.scalar(select(Match).where(Match.id == match_id))
            inn = await session.scalar(
                select(Innings).where(
                    Innings.match_id == match_id,
                    Innings.cycle_number == 2,
                    Innings.innings_number == 1,
                )
            )
            assert m is not None and inn is not None
            base_seq = m.current_seq
            for b in range(1, 7):
                session.add(
                    Delivery(
                        match_id=match_id,
                        innings_id=inn.id,
                        cycle_number=2,
                        innings_number=1,
                        seq=base_seq + b,
                        over_number=1,
                        delivery_in_over=b,
                        legal_ball_number=b,
                        batter="A",
                        non_striker="B",
                        bowler="P",
                        batter_runs=2 if b <= 4 else 0,
                        extra_runs=0,
                        extras_type="none",
                        total_runs=2 if b <= 4 else 0,
                        is_legal=True,
                        cumulative_runs=min(b, 4) * 2,
                        cumulative_wickets=0,
                        cumulative_legal_balls=b,
                    )
                )
            m.current_seq = base_seq + 6
            await session.commit()
            trigger_seq = base_seq + 6

        settled_at = datetime.now(UTC)
        worker_barrier = asyncio.Barrier(2)

        async def _settle_worker():
            async with db.session_factory() as session:
                m = await session.scalar(select(Match).where(Match.id == match_id))
                inn = await session.scalar(
                    select(Innings).where(
                        Innings.match_id == match_id,
                        Innings.cycle_number == 2,
                        Innings.innings_number == 1,
                    )
                )
                assert m is not None and inn is not None
                await worker_barrier.wait()
                summary = await settle_over_in_tx(
                    session,
                    match=m,
                    innings=inn,
                    over_number=1,
                    trigger_seq=trigger_seq,
                    reason="over_completed",
                    settled_at=settled_at,
                )
                await session.commit()
                return summary

        r1, r2 = await asyncio.gather(_settle_worker(), _settle_worker())
        winners = [r for r in (r1, r2) if r is not None]
        assert len(winners) == 1
        assert winners[0].predictions_scored == 3
        assert winners[0].actual_runs == 8
        assert winners[0].winning_bucket == "6-10"

        # Reset cycle 2 -> Cycle 2 Over 2 pending rows voided, scored Over 1 rows untouched.
        async with db.session_factory() as session:
            await reset_match_cycle(session, match_id)
            c2_settlements = await session.scalar(
                select(func.count(OverSettlement.id)).where(
                    OverSettlement.match_id == match_id,
                    OverSettlement.cycle_number == 2,
                    OverSettlement.over_number == 1,
                )
            )
            assert c2_settlements == 1
            c2_ov1 = list(
                await session.scalars(
                    select(Prediction).where(
                        Prediction.match_id == match_id,
                        Prediction.cycle_number == 2,
                        Prediction.over_number == 1,
                    )
                )
            )
            assert all(p.status == "scored" for p in c2_ov1)
            c2_ov2 = list(
                await session.scalars(
                    select(Prediction).where(
                        Prediction.match_id == match_id,
                        Prediction.cycle_number == 2,
                        Prediction.over_number == 2,
                    )
                )
            )
            assert len(c2_ov2) == 3
            assert all(p.status == "void" and p.points_awarded is None for p in c2_ov2)
    finally:
        await _cleanup(db, match_id, [u.id for u in users])


@pytest.mark.integration
async def test_failure_after_settlement_insert_rolls_back_entire_delivery_tx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-rb-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4rb-{tag}", 2)
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Failure Injection Match",
                team_a="IND XI",
                team_b="NZ XI",
                overs_per_innings=2,
            )
            await submit_prediction(
                session, match_id=match_id, user_id=users[0].id, innings=1, over=1, bucket="0-5"
            )
            await submit_prediction(
                session, match_id=match_id, user_id=users[1].id, innings=1, over=1, bucket="6-10"
            )

        for _ in range(5):
            async with db.session_factory() as session:
                await record_delivery(
                    session, match_id, DeliveryInput("A", "B", "P", batter_runs=1)
                )

        real_settle = matches_service.settle_over_in_tx
        saw_in_tx_settlement = False

        async def _failing_settle(session, **kwargs):
            nonlocal saw_in_tx_settlement
            summary = await real_settle(session, **kwargs)
            assert summary is not None
            in_tx_count = await session.scalar(
                select(func.count(OverSettlement.id)).where(OverSettlement.match_id == match_id)
            )
            assert in_tx_count == 1
            saw_in_tx_settlement = True
            raise RuntimeError("injected post-settlement failure before commit")

        monkeypatch.setattr(matches_service, "settle_over_in_tx", _failing_settle)

        async with db.session_factory() as session:
            with pytest.raises(RuntimeError, match="injected post-settlement failure"):
                await record_delivery(
                    session, match_id, DeliveryInput("A", "B", "P", batter_runs=2)
                )
        assert saw_in_tx_settlement is True

        # Verify full rollback across deliveries, over_settlements, predictions, match, innings.
        async with db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            innings = await session.scalar(select(Innings).where(Innings.match_id == match_id))
            delivery_count = await session.scalar(
                select(func.count(Delivery.id)).where(Delivery.match_id == match_id)
            )
            settlement_count = await session.scalar(
                select(func.count(OverSettlement.id)).where(OverSettlement.match_id == match_id)
            )
            preds = list(
                await session.scalars(select(Prediction).where(Prediction.match_id == match_id))
            )
            assert match is not None and match.current_seq == 5
            assert innings is not None and innings.legal_balls == 5 and innings.total_runs == 5
            assert delivery_count == 5
            assert settlement_count == 0
            assert len(preds) == 2
            assert all(
                p.status == "pending"
                and p.actual_runs is None
                and p.points_awarded is None
                and p.scored_at is None
                for p in preds
            )

        # Retry cleanly after removing monkeypatch -> settles exactly once.
        monkeypatch.setattr(matches_service, "settle_over_in_tx", real_settle)
        async with db.session_factory() as session:
            res = await record_delivery(
                session, match_id, DeliveryInput("A", "B", "P", batter_runs=2)
            )
            assert res.delivery.seq == 6
            assert res.prediction_settlement is not None
            assert res.prediction_settlement.actual_runs == 7
            assert res.prediction_settlement.predictions_scored == 2
    finally:
        await _cleanup(db, match_id, [u.id for u in users])


@pytest.mark.integration
async def test_leaderboard_tie_breaking_exclusions_and_cycle_scopes() -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-lb-{tag}"
    users: list[User] = []
    try:
        users = await _create_test_users(db, f"m4lb-{tag}", 8)
        # Sort two users by UUID so the user_id ASC tie-breaker expectation is exact.
        u_top = users[0]  # 33 pts (3 exact + 1 adj)
        u_30_exact = users[1]  # 30 pts (3 exact, 0 adj)
        u_30_adj = users[2]  # 30 pts (0 exact, 10 adj)
        u_10_early = users[3]  # 10 pts (1 exact at t1)
        u_10_tie_a, u_10_tie_b = sorted([users[4], users[5]], key=lambda u: u.id)  # 10 pts at t2
        u_pending_only = users[6]
        u_void_only = users[7]

        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Leaderboard Tiebreak Match",
                team_a="IND XI",
                team_b="SA XI",
                overs_per_innings=10,
                is_demo=True,
            )
            await reset_match_cycle(session, match_id)  # create Cycle 2 innings 1 context too

        t1 = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)
        t2 = t1 + timedelta(minutes=2)
        t3 = t1 + timedelta(minutes=5)

        async with db.session_factory() as session:
            # u_top: 2 exact in Cycle 1 + 1 exact & 1 adj in Cycle 2 = 33 cumulative
            for over in (1, 2):
                session.add(
                    Prediction(
                        match_id=match_id,
                        cycle_number=1,
                        innings_number=1,
                        over_number=over,
                        user_id=u_top.id,
                        bucket="0-5",
                        status="scored",
                        actual_runs=2,
                        points_awarded=10,
                        scored_at=t2,
                    )
                )
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=2,
                    innings_number=1,
                    over_number=1,
                    user_id=u_top.id,
                    bucket="6-10",
                    status="scored",
                    actual_runs=8,
                    points_awarded=10,
                    scored_at=t3,
                )
            )
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=2,
                    innings_number=1,
                    over_number=2,
                    user_id=u_top.id,
                    bucket="0-5",
                    status="scored",
                    actual_runs=8,
                    points_awarded=3,
                    scored_at=t3,
                )
            )

            # u_30_exact: 3 exact in Cycle 1 = 30 pts
            for over in (1, 2, 3):
                session.add(
                    Prediction(
                        match_id=match_id,
                        cycle_number=1,
                        innings_number=1,
                        over_number=over,
                        user_id=u_30_exact.id,
                        bucket="0-5",
                        status="scored",
                        actual_runs=3,
                        points_awarded=10,
                        scored_at=t3,
                    )
                )

            # u_30_adj: 10 adjacent across Cycle 1 (5) and Cycle 2 (5) = 30 pts, 0 exact
            for cycle in (1, 2):
                for over in range(1, 6):
                    session.add(
                        Prediction(
                            match_id=match_id,
                            cycle_number=cycle,
                            innings_number=1,
                            over_number=over,
                            user_id=u_30_adj.id,
                            bucket="0-5",
                            status="scored",
                            actual_runs=8,
                            points_awarded=3,
                            scored_at=t1,
                        )
                    )

            # u_10_early: 1 exact at t1
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=1,
                    user_id=u_10_early.id,
                    bucket="0-5",
                    status="scored",
                    actual_runs=4,
                    points_awarded=10,
                    scored_at=t1,
                )
            )
            # u_10_tie_a & u_10_tie_b: identical points, exact_hits, adj_hits, earliest_exact_at
            for u in (u_10_tie_a, u_10_tie_b):
                session.add(
                    Prediction(
                        match_id=match_id,
                        cycle_number=1,
                        innings_number=1,
                        over_number=1,
                        user_id=u.id,
                        bucket="0-5",
                        status="scored",
                        actual_runs=4,
                        points_awarded=10,
                        scored_at=t2,
                    )
                )

            # Excluded users: pending-only and void-only
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=9,
                    user_id=u_pending_only.id,
                    bucket="11+",
                    status="pending",
                )
            )
            session.add(
                Prediction(
                    match_id=match_id,
                    cycle_number=1,
                    innings_number=1,
                    over_number=10,
                    user_id=u_void_only.id,
                    bucket="11+",
                    status="void",
                    scored_at=t1,
                )
            )
            await session.commit()

        async with db.session_factory() as session:
            cumulative = await get_leaderboard(session, match_id=match_id)
            assert cumulative.scope == "cumulative"
            assert cumulative.cycle is None
            assert cumulative.total_ranked == 6
            assert [e.user_id for e in cumulative.leaderboard] == [
                u_top.id,
                u_30_exact.id,
                u_30_adj.id,
                u_10_early.id,
                u_10_tie_a.id,
                u_10_tie_b.id,
            ]
            assert [e.rank for e in cumulative.leaderboard] == [1, 2, 3, 4, 5, 6]
            assert [e.points for e in cumulative.leaderboard] == [33, 30, 30, 10, 10, 10]
            assert cumulative.leaderboard[1].exact_hits == 3
            assert cumulative.leaderboard[2].exact_hits == 0
            assert cumulative.leaderboard[2].adjacent_hits == 10

            c1 = await get_leaderboard(session, match_id=match_id, cycle=1)
            assert c1.scope == "cycle"
            assert c1.cycle == 1
            assert [e.user_id for e in c1.leaderboard] == [
                u_30_exact.id,  # 30
                u_top.id,  # 20
                u_30_adj.id,  # 15 (5 adj)
                u_10_early.id,  # 10 @ t1
                u_10_tie_a.id,  # 10 @ t2, lower UUID
                u_10_tie_b.id,  # 10 @ t2, higher UUID
            ]

            c2 = await get_leaderboard(session, match_id=match_id, cycle=2)
            assert c2.scope == "cycle"
            assert c2.cycle == 2
            assert c2.total_ranked == 2
            assert [e.user_id for e in c2.leaderboard] == [u_30_adj.id, u_top.id]
            assert [e.points for e in c2.leaderboard] == [15, 13]

            # Pagination preserves global rank and total_ranked.
            paged = await get_leaderboard(session, match_id=match_id, limit=2, offset=2)
            assert paged.total_ranked == 6
            assert [(e.rank, e.user_id) for e in paged.leaderboard] == [
                (3, u_30_adj.id),
                (4, u_10_early.id),
            ]

            # Empty page past total_ranked still reports exact total_ranked (fallback count).
            past_end = await get_leaderboard(session, match_id=match_id, limit=2, offset=20)
            assert past_end.total_ranked == 6
            assert past_end.leaderboard == []
    finally:
        await _cleanup(db, match_id, [u.id for u in users])
