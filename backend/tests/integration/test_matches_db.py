"""PostgreSQL integration tests for M2 constraints, transactions, and concurrency."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.matches.models import Delivery, Innings, Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery, start_second_innings

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)


async def _ensure_pg_or_skip() -> DatabaseManager:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        db_pool_size=20,
        db_max_overflow=10,
    )
    db = DatabaseManager(settings)
    health = await db.check_health()
    if not health.ok:
        await db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return db


@pytest.mark.integration
async def test_matches_innings_deliveries_db_constraints() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"m2-ck-{uuid.uuid4().hex[:8]}"
    try:
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Constraint Check Match",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=2,
            )

        async with db.session_factory() as session:
            innings_id = await session.scalar(
                select(Innings.id).where(Innings.match_id == match_id)
            )
            assert innings_id is not None

        # 1. Valid delivery via service
        async with db.session_factory() as session:
            result = await record_delivery(
                session,
                match_id,
                DeliveryInput("V. Kohli", "R. Sharma", "M. Starc", batter_runs=4),
            )
            assert result.delivery.seq == 1

        # 2. Duplicate (match_id, seq) rejected by UNIQUE constraint
        async with db.session_factory() as session:
            session.add(
                Delivery(
                    match_id=match_id,
                    innings_id=innings_id,
                    cycle_number=1,
                    innings_number=1,
                    seq=1,
                    over_number=1,
                    delivery_in_over=2,
                    legal_ball_number=2,
                    batter="V. Kohli",
                    non_striker="R. Sharma",
                    bowler="M. Starc",
                    batter_runs=0,
                    extra_runs=0,
                    extras_type="none",
                    total_runs=0,
                    is_legal=True,
                    cumulative_runs=4,
                    cumulative_wickets=0,
                    cumulative_legal_balls=2,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # 3. Duplicate (innings_id, over_number, delivery_in_over) rejected
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        """
                        INSERT INTO deliveries (
                            match_id, innings_id, cycle_number, innings_number, seq,
                            over_number, delivery_in_over, legal_ball_number,
                            batter, non_striker, bowler, batter_runs, extra_runs,
                            extras_type, total_runs, is_legal, cumulative_runs,
                            cumulative_wickets, cumulative_legal_balls
                        ) VALUES (
                            :mid, :iid, 1, 1, 2, 1, 1, 2,
                            'A', 'B', 'C', 0, 0, 'none', 0, true, 4, 0, 2
                        )
                        """
                    ),
                    {"mid": match_id, "iid": innings_id},
                )
                await session.commit()
            await session.rollback()

        # 4. Wide marked is_legal=true rejected by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        """
                        INSERT INTO deliveries (
                            match_id, innings_id, cycle_number, innings_number, seq,
                            over_number, delivery_in_over, legal_ball_number,
                            batter, non_striker, bowler, batter_runs, extra_runs,
                            extras_type, total_runs, is_legal, cumulative_runs,
                            cumulative_wickets, cumulative_legal_balls
                        ) VALUES (
                            :mid, :iid, 1, 1, 3, 1, 2, 2,
                            'A', 'B', 'C', 0, 1, 'wide', 1, true, 5, 0, 2
                        )
                        """
                    ),
                    {"mid": match_id, "iid": innings_id},
                )
                await session.commit()
            await session.rollback()

        # 5. Mismatched total_runs rejected by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        """
                        INSERT INTO deliveries (
                            match_id, innings_id, cycle_number, innings_number, seq,
                            over_number, delivery_in_over, legal_ball_number,
                            batter, non_striker, bowler, batter_runs, extra_runs,
                            extras_type, total_runs, is_legal, cumulative_runs,
                            cumulative_wickets, cumulative_legal_balls
                        ) VALUES (
                            :mid, :iid, 1, 1, 4, 1, 3, 2,
                            'A', 'B', 'C', 4, 0, 'none', 6, true, 10, 0, 2
                        )
                        """
                    ),
                    {"mid": match_id, "iid": innings_id},
                )
                await session.commit()
            await session.rollback()

        # 6. Wicket with dismissed_batter not on pitch rejected by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        """
                        INSERT INTO deliveries (
                            match_id, innings_id, cycle_number, innings_number, seq,
                            over_number, delivery_in_over, legal_ball_number,
                            batter, non_striker, bowler, batter_runs, extra_runs,
                            extras_type, total_runs, is_legal, is_wicket, wicket_type,
                            dismissed_batter, cumulative_runs, cumulative_wickets,
                            cumulative_legal_balls
                        ) VALUES (
                            :mid, :iid, 1, 1, 5, 1, 4, 2,
                            'A', 'B', 'C', 0, 0, 'none', 0, true, true, 'bowled',
                            'Outsider', 4, 1, 2
                        )
                        """
                    ),
                    {"mid": match_id, "iid": innings_id},
                )
                await session.commit()
            await session.rollback()
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_concurrent_delivery_insertions_preserve_monotonic_seq_and_totals() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"m2-race-{uuid.uuid4().hex[:8]}"
    writer_count = 16
    try:
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Concurrency Stress Match",
                team_a="IND XI",
                team_b="ENG XI",
                overs_per_innings=10,
            )

        async def _write_one(idx: int) -> int:
            async with db.session_factory() as session:
                cmd = (
                    DeliveryInput("A", "B", "Bowler", extras_type="wide", extra_runs=1)
                    if idx % 4 == 0
                    else DeliveryInput("A", "B", "Bowler", batter_runs=(idx % 4))
                )
                res = await record_delivery(session, match_id, cmd)
                return res.delivery.seq

        seqs = await asyncio.gather(*[_write_one(i) for i in range(writer_count)])
        assert sorted(seqs) == list(range(1, writer_count + 1))

        async with db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            innings = await session.scalar(select(Innings).where(Innings.match_id == match_id))
            agg = (
                await session.execute(
                    select(
                        func.count(Delivery.id),
                        func.sum(Delivery.total_runs),
                        func.count(Delivery.id).filter(Delivery.is_legal.is_(True)),
                        func.count(Delivery.id).filter(Delivery.is_wicket.is_(True)),
                    ).where(Delivery.match_id == match_id)
                )
            ).one()

        assert match is not None and innings is not None
        assert match.current_seq == writer_count
        assert agg[0] == writer_count
        assert innings.total_runs == int(agg[1])
        assert innings.legal_balls == int(agg[2])
        assert innings.wickets == int(agg[3])
        assert innings.legal_balls == 12  # 4 wides (illegal) + 12 legal balls
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_failed_delivery_transaction_leaves_no_partial_state() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"m2-rb-{uuid.uuid4().hex[:8]}"
    try:
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Rollback Match",
                team_a="IND XI",
                team_b="NZ XI",
                overs_per_innings=2,
            )

        # Invalid cricket delivery raises AppError (422) and persists nothing.
        async with db.session_factory() as session:
            with pytest.raises(AppError) as exc_info:
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput("A", "B", "P", extras_type="wide", batter_runs=4, extra_runs=1),
                )
            assert exc_info.value.status_code == 422

        # Simulate a DB failure on commit after inserting a delivery row inside one tx.
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                match = await session.scalar(
                    select(Match).where(Match.id == match_id).with_for_update()
                )
                innings = await session.scalar(
                    select(Innings).where(Innings.match_id == match_id).with_for_update()
                )
                assert match is not None and innings is not None
                session.add(
                    Delivery(
                        match_id=match.id,
                        innings_id=innings.id,
                        cycle_number=1,
                        innings_number=1,
                        seq=1,
                        over_number=1,
                        delivery_in_over=1,
                        legal_ball_number=1,
                        batter="A",
                        non_striker="B",
                        bowler="P",
                        batter_runs=4,
                        extra_runs=0,
                        extras_type="none",
                        total_runs=4,
                        is_legal=True,
                        cumulative_runs=4,
                        cumulative_wickets=0,
                        cumulative_legal_balls=1,
                    )
                )
                await session.flush()
                innings.total_runs = 4
                innings.wickets = 99  # Violates CHECK (wickets BETWEEN 0 AND 10)
                match.current_seq = 1
                await session.commit()
            await session.rollback()

        async with db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            innings = await session.scalar(select(Innings).where(Innings.match_id == match_id))
            delivery_count = await session.scalar(
                select(func.count(Delivery.id)).where(Delivery.match_id == match_id)
            )
            assert match is not None and innings is not None
            assert match.current_seq == 0
            assert innings.total_runs == 0
            assert innings.wickets == 0
            assert innings.legal_balls == 0
            assert delivery_count == 0
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_innings_rollover_keeps_match_seq_monotonic() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"m2-roll-{uuid.uuid4().hex[:8]}"
    try:
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="1-Over Shootout",
                team_a="IND XI",
                team_b="SA XI",
                overs_per_innings=1,
            )

        # Complete innings 1 (6 legal balls = 12 runs)
        for i in range(6):
            async with db.session_factory() as session:
                res = await record_delivery(
                    session,
                    match_id,
                    DeliveryInput("A", "B", "P1", batter_runs=2),
                )
                assert res.delivery.seq == i + 1

        async with db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            assert match is not None and match.status == "innings_break"
            inn2 = await start_second_innings(session, match_id)
            assert inn2.target_runs == 13
            assert inn2.batting_team == "SA XI"

        # Chase target in innings 2 across 3 balls: seq continues at 7, 8, 9!
        async with db.session_factory() as session:
            r7 = await record_delivery(
                session, match_id, DeliveryInput("S1", "S2", "B1", batter_runs=6)
            )
            r8 = await record_delivery(
                session, match_id, DeliveryInput("S1", "S2", "B1", batter_runs=6)
            )
            r9 = await record_delivery(
                session, match_id, DeliveryInput("S1", "S2", "B1", extras_type="wide", extra_runs=1)
            )
            assert (r7.delivery.seq, r8.delivery.seq, r9.delivery.seq) == (7, 8, 9)
            assert r9.computed.innings_completed is True
            assert r9.computed.innings_end_reason == "target_chased"

        async with db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            assert match is not None
            assert match.status == "completed"
            assert match.current_seq == 9
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()
