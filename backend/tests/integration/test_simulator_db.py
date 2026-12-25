"""PostgreSQL integration tests for demo seeding, simulator lifecycle, rollover, and locks."""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.matches.models import Delivery, Innings, Match
from app.matches.scoring import DeliveryInput
from app.matches.service import (
    create_match,
    load_active_innings_context,
    record_delivery,
    reset_match_cycle,
)
from app.realtime.broker import InMemoryBroker
from app.simulator import service as simulator_service
from app.simulator.lock import SimulatorLeaderLock
from app.simulator.roster import AUS_XI, IND_XI
from app.simulator.schemas import SimulatedOutcomeInput
from app.simulator.service import SimulatorManager

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from seed_demo import ensure_demo_match  # noqa: E402

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)


async def _ensure_pg_or_skip() -> DatabaseManager:
    settings = Settings(_env_file=None, environment="test", database_url=_DB_URL, db_pool_size=10)
    db = DatabaseManager(settings)
    health = await db.check_health()
    if not health.ok:
        await db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return db


@pytest.mark.integration
async def test_seed_demo_is_idempotent_and_preserves_running_state() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-seed-{uuid.uuid4().hex[:8]}"
    try:
        async with db.session_factory() as session:
            match1, created1 = await ensure_demo_match(
                session, match_id=match_id, overs_per_innings=2, enable_simulator=False
            )
            assert created1 is True
            assert match1.is_demo is True
            assert match1.current_seq == 0

        # Step once, then re-run seed — running state must NOT be overwritten!
        sim = SimulatorManager(
            db=db, broker=InMemoryBroker(), managed_match_id=match_id, rng=random.Random(1)
        )
        await sim.step_once(match_id)

        async with db.session_factory() as session:
            match2, created2 = await ensure_demo_match(
                session, match_id=match_id, overs_per_innings=2, enable_simulator=True
            )
            assert created2 is False
            assert match2.current_seq == 1
            assert match2.simulator_enabled is False
            innings_count = await session.scalar(
                select(func.count(Innings.id)).where(Innings.match_id == match_id)
            )
            assert innings_count == 1
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_simulator_innings_transition_and_cycle_rollover_preserve_seq() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-roll-{uuid.uuid4().hex[:8]}"
    broker = InMemoryBroker()
    events: list[tuple[int | None, str]] = []
    broker.subscribe(match_id, lambda seq, raw: events.append((seq, raw)))
    sim = SimulatorManager(db=db, broker=broker, managed_match_id=match_id, rng=random.Random(7))
    try:
        async with db.session_factory() as session:
            await ensure_demo_match(
                session, match_id=match_id, overs_per_innings=1, enable_simulator=False
            )

        # Innings 1: 6 legal dots -> innings_break
        for _ in range(6):
            res = await sim.step_once(
                match_id,
                outcome=SimulatedOutcomeInput(batter_runs=1, extras_type="none", extra_runs=0),
            )
        assert res.status == "innings_break"
        assert res.current_seq == 6

        # Next step automatically opens Innings 2 and scores ball 1 (target=7)
        r7 = await sim.step_once(
            match_id,
            outcome=SimulatedOutcomeInput(batter_runs=6, extras_type="none", extra_runs=0),
        )
        assert r7.innings == 2
        assert r7.current_seq == 7
        assert r7.status == "live"

        # Next legal run chases target=7 -> completed
        r8 = await sim.step_once(
            match_id,
            outcome=SimulatedOutcomeInput(batter_runs=2, extras_type="none", extra_runs=0),
        )
        assert r8.status == "completed"
        assert r8.current_seq == 8

        # Next step automatically rolls over to cycle 2 (alternated team) preserving seq=9!
        r9 = await sim.step_once(
            match_id,
            outcome=SimulatedOutcomeInput(batter_runs=4, extras_type="none", extra_runs=0),
        )
        assert r9.cycle == 2
        assert r9.innings == 1
        assert r9.current_seq == 9
        assert r9.status == "live"

        # Verify cycle_started preceded ball seq=9 post-commit
        event_texts = [raw for _, raw in events]
        cycle_idx = next(i for i, text in enumerate(event_texts) if '"cycle_started"' in text)
        ball9_idx = next(i for i, text in enumerate(event_texts) if '"seq":9' in text)
        assert cycle_idx < ball9_idx
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_advisory_lock_allows_single_leader_and_failover_on_shutdown() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-lock-{uuid.uuid4().hex[:8]}"
    lock1 = SimulatorLeaderLock(db, match_id)
    lock2 = SimulatorLeaderLock(db, match_id)
    try:
        assert await lock1.try_acquire() is True
        assert await lock2.try_acquire() is False
        assert await lock1.verify_alive() is True

        await lock1.release()
        assert await lock2.try_acquire() is True
        await lock2.release()
    finally:
        await lock1.release()
        await lock2.release()

    # Two SimulatorManager instances competing for the same match -> exactly 1 leader!
    sim_a = SimulatorManager(
        db=db, broker=InMemoryBroker(), managed_match_id=match_id, leader_retry_seconds=0.1
    )
    sim_b = SimulatorManager(
        db=db, broker=InMemoryBroker(), managed_match_id=match_id, leader_retry_seconds=0.1
    )
    try:
        async with db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Leader Test",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=2,
                is_demo=True,
            )
            match = await session.scalar(select(Match).where(Match.id == match_id))
            assert match is not None
            match.simulator_enabled = False
            await session.commit()

        sim_a.start(match_id)
        sim_b.start(match_id)
        await asyncio.sleep(0.35)

        leaders = [
            sim_a.get_health_status()[1] == "leader",
            sim_b.get_health_status()[1] == "leader",
        ]
        assert sum(leaders) == 1

        # Shut down active leader; standby must take over cleanly!
        leader_sim = sim_a if leaders[0] else sim_b
        standby_sim = sim_b if leaders[0] else sim_a
        await leader_sim.shutdown()
        await asyncio.sleep(0.35)
        assert standby_sim.get_health_status()[1] == "leader"
    finally:
        await sim_a.shutdown()
        await sim_b.shutdown()
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_simulator_recovers_from_transient_db_error(monkeypatch: pytest.MonkeyPatch) -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-rec-{uuid.uuid4().hex[:8]}"
    sim = SimulatorManager(
        db=db,
        broker=InMemoryBroker(),
        managed_match_id=match_id,
        leader_retry_seconds=0.1,
    )
    attempts = 0
    original_step = sim.step_once

    async def flaky_step(mid: str, *, outcome=None):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("SELECT 1", {}, Exception("transient outage"))
        return await original_step(
            mid,
            outcome=SimulatedOutcomeInput(batter_runs=1, extras_type="none", extra_runs=0),
        )

    monkeypatch.setattr(sim, "step_once", flaky_step)
    try:
        async with db.session_factory() as session:
            await ensure_demo_match(
                session,
                match_id=match_id,
                overs_per_innings=2,
                interval_ms=500,
                enable_simulator=True,
            )
        sim.start(match_id)
        await asyncio.sleep(2.1)
        assert attempts >= 2
        async with db.session_factory() as session:
            seq = await session.scalar(select(Match.current_seq).where(Match.id == match_id))
            assert seq is not None and seq >= 1
    finally:
        await sim.shutdown()
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_concurrent_step_once_and_reset_never_mix_cycle_squads() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-race-{uuid.uuid4().hex[:8]}"
    sim = SimulatorManager(
        db=db,
        broker=InMemoryBroker(),
        managed_match_id=match_id,
        rng=random.Random(11),
    )
    try:
        async with db.session_factory() as session:
            await ensure_demo_match(
                session,
                match_id=match_id,
                overs_per_innings=2,
                enable_simulator=False,
            )

        await sim.step_once(match_id)
        await asyncio.gather(
            sim.step_once(match_id),
            sim.execute_action(match_id, action="reset"),
        )
        await sim.step_once(match_id)

        assert match_id not in sim._step_locks
        async with db.session_factory() as session:
            rows = list(
                await session.scalars(
                    select(Delivery)
                    .where(Delivery.match_id == match_id)
                    .order_by(Delivery.seq.asc())
                )
            )
        assert [row.seq for row in rows] == list(range(1, len(rows) + 1))
        assert any(row.cycle_number == 1 for row in rows)
        assert any(row.cycle_number == 2 for row in rows)
        for row in rows:
            if row.cycle_number == 1:
                assert row.batter in IND_XI.batters
                assert row.non_striker in IND_XI.batters
                assert row.bowler in AUS_XI.bowlers
            elif row.cycle_number == 2:
                assert row.batter in AUS_XI.batters
                assert row.non_striker in AUS_XI.batters
                assert row.bowler in IND_XI.bowlers
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_step_once_retries_on_stale_cycle_innings_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-stale-{uuid.uuid4().hex[:8]}"
    sim = SimulatorManager(
        db=db,
        broker=InMemoryBroker(),
        managed_match_id=match_id,
        rng=random.Random(3),
    )
    try:
        async with db.session_factory() as session:
            await ensure_demo_match(
                session,
                match_id=match_id,
                overs_per_innings=2,
                enable_simulator=False,
            )

        await sim.step_once(match_id)

        async with db.session_factory() as session:
            stale_ctx = await load_active_innings_context(session, match_id)
        async with db.session_factory() as session:
            await reset_match_cycle(session, match_id)

        # Direct call with stale expected_cycle must fail with 409 STALE_MATCH_CONTEXT.
        async with db.session_factory() as session:
            with pytest.raises(AppError) as direct_exc:
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput(
                        batter=IND_XI.batters[0],
                        non_striker=IND_XI.batters[1],
                        bowler=AUS_XI.bowlers[0],
                        batter_runs=1,
                    ),
                    expected_cycle=1,
                    expected_innings=1,
                )
        assert direct_exc.value.status_code == 409
        assert direct_exc.value.code == "STALE_MATCH_CONTEXT"

        calls = 0

        async def stale_once_loader(session, mid: str, *, for_update: bool = False):
            nonlocal calls
            calls += 1
            if calls == 1:
                return stale_ctx
            return await load_active_innings_context(session, mid, for_update=for_update)

        monkeypatch.setattr(simulator_service, "load_active_innings_context", stale_once_loader)

        res = await sim.step_once(match_id)
        assert calls == 2
        assert res.cycle == 2
        assert res.innings == 1
        assert res.ball is not None
        assert res.ball.batter in AUS_XI.batters
        assert res.ball.bowler in IND_XI.bowlers
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_invalid_outcome_on_completed_match_and_delivery_failure_event_consistency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-ovl-{uuid.uuid4().hex[:8]}"
    broker = InMemoryBroker()
    events: list[tuple[int | None, str]] = []
    broker.subscribe(match_id, lambda seq, raw: events.append((seq, raw)))
    sim = SimulatorManager(db=db, broker=broker, managed_match_id=match_id, rng=random.Random(5))
    try:
        async with db.session_factory() as session:
            await ensure_demo_match(
                session,
                match_id=match_id,
                overs_per_innings=1,
                enable_simulator=False,
            )

        for _ in range(6):
            await sim.step_once(
                match_id,
                outcome=SimulatedOutcomeInput(batter_runs=1, extras_type="none", extra_runs=0),
            )
        await sim.step_once(
            match_id,
            outcome=SimulatedOutcomeInput(batter_runs=6, extras_type="none", extra_runs=0),
        )
        done = await sim.step_once(
            match_id,
            outcome=SimulatedOutcomeInput(batter_runs=2, extras_type="none", extra_runs=0),
        )
        assert done.status == "completed"
        assert done.current_seq == 8
        events.clear()

        # Invalid outcome must fail with 422 BEFORE mutating cycle/status or emitting events.
        with pytest.raises(AppError) as bad_exc:
            await sim.step_once(
                match_id,
                outcome=SimulatedOutcomeInput(extras_type="wide", batter_runs=4, extra_runs=1),
            )
        assert bad_exc.value.status_code == 422
        assert bad_exc.value.code == "INVALID_DELIVERY"
        assert events == []

        async with db.session_factory() as session:
            unchanged = await session.scalar(select(Match).where(Match.id == match_id))
            assert unchanged is not None
            assert unchanged.status == "completed"
            assert unchanged.current_cycle == 1
            assert unchanged.current_seq == 8

        # If reset_match_cycle() commits and follow-up record_delivery() fails,
        # cycle_started must still be published immediately post-commit (with no ball event).
        async def failing_record_delivery(*args, **kwargs):
            raise OperationalError("INSERT", {}, Exception("simulated delivery failure"))

        monkeypatch.setattr(simulator_service, "record_delivery", failing_record_delivery)
        with pytest.raises(OperationalError):
            await sim.step_once(match_id)

        async with db.session_factory() as session:
            rolled = await session.scalar(select(Match).where(Match.id == match_id))
            assert rolled is not None
            assert rolled.status == "live"
            assert rolled.current_cycle == 2
            assert rolled.current_innings_number == 1
            assert rolled.current_seq == 8

        event_types = [json.loads(raw)["type"] for _, raw in events]
        assert "cycle_started" in event_types
        assert "ball" not in event_types
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_seed_demo_repairs_missing_innings_with_cycle_teams_and_status() -> None:
    db = await _ensure_pg_or_skip()
    match_id = f"sim-rep-{uuid.uuid4().hex[:8]}"
    try:
        async with db.session_factory() as session:
            session.add(
                Match(
                    id=match_id,
                    title="Repair Test",
                    team_a=IND_XI.name,
                    team_b=AUS_XI.name,
                    overs_per_innings=2,
                    status="completed",
                    current_cycle=2,
                    current_innings_number=1,
                    current_seq=12,
                    is_demo=True,
                    simulator_enabled=False,
                )
            )
            await session.commit()

        async with db.session_factory() as session:
            match, created = await ensure_demo_match(session, match_id=match_id)
            assert created is False
            assert match.current_cycle == 2
            repaired = await session.scalar(
                select(Innings).where(
                    Innings.match_id == match_id,
                    Innings.cycle_number == 2,
                    Innings.innings_number == 1,
                )
            )
            assert repaired is not None
            assert repaired.batting_team == AUS_XI.name
            assert repaired.bowling_team == IND_XI.name
            assert repaired.status == "completed"
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await db.dispose()
