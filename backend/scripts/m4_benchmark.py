"""Self-contained M4 prediction, settlement, leaderboard, and 50-WS benchmark.

Creates its own unique benchmark match and users, measures real end-to-end API,
PostgreSQL transaction, SQL query count, and WebSocket fan-out latencies against
an in-process uvicorn server, outputs structured JSON, and cleans up on exit.

Usage:
    uv run python scripts/m4_benchmark.py \
      --database-url postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz_test_m4
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import socket
import sys
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import uvicorn
import websockets
from fastapi import FastAPI
from sqlalchemy import delete, event, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.models import User  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import PasswordService, create_access_token  # noqa: E402
from app.main import create_app  # noqa: E402
from app.matches import service as matches_service  # noqa: E402
from app.matches.models import Match  # noqa: E402
from app.matches.scoring import DeliveryInput  # noqa: E402
from app.matches.service import create_match, record_delivery  # noqa: E402
from app.predictions.models import Prediction  # noqa: E402
from app.simulator.schemas import SimulatedOutcomeInput  # noqa: E402

_BENCH_JWT_KEY = "m4-benchmark-signing-key-with-sufficient-entropy-424242"


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


def _stats(vals: list[float]) -> dict[str, float | int]:
    ordered = sorted(vals)
    return {
        "samples": len(ordered),
        "p50": _percentile(ordered, 50),
        "p95": _percentile(ordered, 95),
        "p99": _percentile(ordered, 99),
        "max": round(ordered[-1], 2) if ordered else 0.0,
    }


@contextlib.asynccontextmanager
async def _run_uvicorn_server(app: FastAPI) -> AsyncIterator[tuple[str, str]]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    sock.setblocking(False)
    port = sock.getsockname()[1]

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="critical",
        log_config=None,
        lifespan="on",
        ws="websockets-sansio",
    )
    server = uvicorn.Server(config)
    server.capture_signals = contextlib.nullcontext  # type: ignore[method-assign]
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("Uvicorn benchmark server exited before starting")
            await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10.0)
        sock.close()


async def _ws_wait_for_prediction_scored(
    ws_url: str,
    ready_event: asyncio.Barrier,
) -> tuple[float | None, int, str | None]:
    """Connect, finish replay, signal readiness, and wait for Over 1 `prediction_scored`."""
    count = 0
    latency_ms: float | None = None
    try:
        async with websockets.connect(
            ws_url, open_timeout=10, ping_interval=None, proxy=None
        ) as ws:
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=15.0))
                if msg.get("type") == "replay_complete":
                    break
            await ready_event.wait()
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                recv_wall = time.time()
                msg = json.loads(raw)
                if msg.get("type") == "prediction_scored" and msg.get("over") == 1:
                    count += 1
                    settled_ts = datetime.fromisoformat(
                        msg["settled_at"].replace("Z", "+00:00")
                    ).timestamp()
                    latency_ms = max(0.0, (recv_wall - settled_ts) * 1000.0)
                    # Wait briefly via ping/pong round-trip to catch any spurious duplicate frame.
                    await ws.send(json.dumps({"type": "ping"}))
                    while True:
                        follow = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                        if follow.get("type") == "prediction_scored" and follow.get("over") == 1:
                            count += 1
                        elif follow.get("type") == "pong":
                            return latency_ms, count, None
    except Exception as exc:
        return None, count, f"{exc.__class__.__name__}: {exc}"
    return None, count, "timeout waiting for prediction_scored"


async def run_benchmark(database_url: str) -> dict[str, Any]:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret=_BENCH_JWT_KEY,
        db_pool_size=25,
        db_max_overflow=25,
        demo_simulator_enabled=False,
        ws_max_connections_per_ip=100,
    )
    app = create_app(settings)
    tag = uuid.uuid4().hex[:8]
    match_id = f"bench-m4-{tag}"
    user_ids: list[uuid.UUID] = []
    tokens: list[str] = []
    buckets = ("0-5", "6-10", "11+")

    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        raise RuntimeError(f"Database unreachable: {probe.error}")

    pw = PasswordService(memory_cost_kib=8192, max_concurrency=2)
    shared_hash = await pw.hash_password("bench-pass-not-used-for-login")

    async with app.state.db.session_factory() as session:
        await create_match(
            session,
            match_id=match_id,
            title=f"M4 Benchmark Match {tag}",
            team_a="IND XI",
            team_b="AUS XI",
            overs_per_innings=3,
        )
        users: list[User] = []
        for idx in range(50):
            user = User(
                email=f"bench-m4-{tag}-u{idx:02d}@example.invalid",
                name=f"Bench Fan {idx:02d}",
                password_hash=shared_hash,
                role="fan",
                is_active=True,
            )
            session.add(user)
            users.append(user)
        await session.commit()
        for user in users:
            await session.refresh(user)
            user_ids.append(user.id)
            tokens.append(
                create_access_token(
                    user_id=user.id,
                    role="fan",
                    secret=_BENCH_JWT_KEY,
                    expires_minutes=15,
                )
            )
    await app.state.db.dispose()

    try:
        async with _run_uvicorn_server(app) as (http_base, ws_base):
            limits = httpx.Limits(max_connections=100, max_keepalive_connections=100)
            async with httpx.AsyncClient(base_url=http_base, timeout=15.0, limits=limits) as client:
                # 1. 50 concurrent distinct users submitting Over 1 predictions.
                submit_barrier = asyncio.Barrier(50)

                async def _submit_one(idx: int) -> tuple[int, float, str | None]:
                    await submit_barrier.wait()
                    t0 = time.perf_counter()
                    try:
                        res = await client.post(
                            f"/api/matches/{match_id}/predictions",
                            headers={"Authorization": f"Bearer {tokens[idx]}"},
                            json={
                                "innings": 1,
                                "over": 1,
                                "bucket": buckets[idx % 3],
                                "cycle": 1,
                            },
                        )
                        ms = (time.perf_counter() - t0) * 1000.0
                        return res.status_code, ms, None if res.status_code == 201 else res.text
                    except Exception as exc:
                        return 0, (time.perf_counter() - t0) * 1000.0, str(exc)

                submit_results = await asyncio.gather(*[_submit_one(i) for i in range(50)])
                submit_ok = sum(1 for code, _, _ in submit_results if code == 201)
                submit_errors = [
                    {"status": code, "detail": err}
                    for code, _, err in submit_results
                    if code != 201
                ]
                submit_latencies = [ms for _, ms, _ in submit_results]

                # Bowl balls 1..5 of Over 1.
                for _ in range(5):
                    await app.state.simulator.step_once(
                        match_id,
                        outcome=SimulatedOutcomeInput(batter_runs=1),
                    )

                # 2. Connect 50 WS clients, wait for replay_complete, then settle Over 1 on ball 6.
                ws_ready = asyncio.Barrier(51)
                ws_url = f"{ws_base}/ws?matchId={match_id}&since=5"
                ws_tasks = [
                    asyncio.create_task(_ws_wait_for_prediction_scored(ws_url, ws_ready))
                    for _ in range(50)
                ]
                await ws_ready.wait()

                # Measure pure record_delivery() settlement duration inside step_once().
                real_record = matches_service.record_delivery
                settlement_db_ms = 0.0
                predictions_scored_count = 0

                async def _timed_record(*args, **kwargs):
                    nonlocal settlement_db_ms, predictions_scored_count
                    t0 = time.perf_counter()
                    res = await real_record(*args, **kwargs)
                    settlement_db_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    if res.prediction_settlement is not None:
                        predictions_scored_count = res.prediction_settlement.predictions_scored
                    return res

                # Patch simulator's imported reference too? Check simulator/service.py uses
                # `from app.matches.service import record_delivery`.
                from app.simulator import service as simulator_service

                orig_sim_record = simulator_service.record_delivery
                simulator_service.record_delivery = _timed_record  # type: ignore[assignment]
                try:
                    t_step0 = time.perf_counter()
                    await app.state.simulator.step_once(
                        match_id,
                        outcome=SimulatedOutcomeInput(batter_runs=2),
                    )
                    step_total_ms = round((time.perf_counter() - t_step0) * 1000.0, 2)
                finally:
                    simulator_service.record_delivery = orig_sim_record

                ws_results = await asyncio.gather(*ws_tasks)
                ws_latencies = [
                    lat for lat, cnt, err in ws_results if err is None and lat is not None
                ]
                ws_drops = sum(1 for _, cnt, err in ws_results if err is not None or cnt == 0)
                ws_dups = sum(max(0, cnt - 1) for _, cnt, _ in ws_results)
                ws_errors = [err for _, _, err in ws_results if err is not None]

                # 3. Leaderboard latency over 20 calls + SQLAlchemy SQL query count (50 ranked).
                sql_count = 0
                counting = False

                def _count_sql(conn, cursor, statement, parameters, context, executemany):
                    nonlocal sql_count
                    if counting:
                        sql_count += 1

                event.listen(app.state.db.engine.sync_engine, "before_cursor_execute", _count_sql)
                try:
                    lb_latencies: list[float] = []
                    total_ranked = 0
                    for idx in range(20):
                        if idx == 0:
                            sql_count = 0
                            counting = True
                        t0 = time.perf_counter()
                        res = await client.get(f"/api/matches/{match_id}/leaderboard?limit=50")
                        lb_latencies.append((time.perf_counter() - t0) * 1000.0)
                        if idx == 0:
                            counting = False
                        res.raise_for_status()
                        total_ranked = int(res.json()["total_ranked"])
                finally:
                    event.remove(
                        app.state.db.engine.sync_engine, "before_cursor_execute", _count_sql
                    )

                # 4. Concurrent lock-boundary race: 25 fans vs delivery 1 (wide) of Over 2.
                lock_barrier = asyncio.Barrier(26)

                async def _lock_fan(idx: int) -> tuple[int, str | None, float]:
                    await lock_barrier.wait()
                    t0 = time.perf_counter()
                    res = await client.post(
                        f"/api/matches/{match_id}/predictions",
                        headers={"Authorization": f"Bearer {tokens[idx]}"},
                        json={"innings": 1, "over": 2, "bucket": buckets[idx % 3], "cycle": 1},
                    )
                    ms = (time.perf_counter() - t0) * 1000.0
                    code = None
                    if res.status_code != 201:
                        code = res.json().get("error", {}).get("code")
                    return res.status_code, code, ms

                async def _lock_wide() -> tuple[str, float]:
                    await lock_barrier.wait()
                    t0 = time.perf_counter()
                    async with app.state.db.session_factory() as session:
                        await record_delivery(
                            session,
                            match_id,
                            DeliveryInput("A", "B", "P2", extras_type="wide", extra_runs=1),
                        )
                    return "ok", (time.perf_counter() - t0) * 1000.0

                lock_task_results = await asyncio.gather(
                    *[_lock_fan(i) for i in range(25)],
                    _lock_wide(),
                )
                fan_lock_results = lock_task_results[:25]
                wide_status, wide_ms = lock_task_results[25]
                fan_201 = sum(1 for status_code, _, _ in fan_lock_results if status_code == 201)
                fan_409_locked = sum(
                    1
                    for status_code, err_code, _ in fan_lock_results
                    if status_code == 409 and err_code == "PREDICTION_LOCKED"
                )
                fan_other = [
                    {"status": s, "code": c}
                    for s, c, _ in fan_lock_results
                    if not (s == 201 or (s == 409 and c == "PREDICTION_LOCKED"))
                ]
                lock_latencies = [ms for _, _, ms in fan_lock_results]

                # Verify DB persisted Over 2 prediction count matches fan_201.
                async with app.state.db.session_factory() as session:
                    ov2_rows = list(
                        await session.scalars(
                            select(Prediction).where(
                                Prediction.match_id == match_id,
                                Prediction.over_number == 2,
                            )
                        )
                    )
                lock_valid = (
                    wide_status == "ok"
                    and len(fan_other) == 0
                    and fan_201 + fan_409_locked == 25
                    and len(ov2_rows) == fan_201
                )

        return {
            "match_id": match_id,
            "db_pool": {"pool_size": 25, "max_overflow": 25},
            "concurrent_submissions_50": {
                "count": 50,
                "successes": submit_ok,
                "errors_count": len(submit_errors),
                "errors": submit_errors[:5],
                "latency_ms": _stats(submit_latencies),
            },
            "lock_boundary_25_vs_wide": {
                "fan_attempts": 25,
                "fan_succeeded_201": fan_201,
                "fan_locked_409": fan_409_locked,
                "other_errors_count": len(fan_other),
                "other_errors": fan_other[:5],
                "wide_delivery_status": wide_status,
                "wide_delivery_ms": round(wide_ms, 2),
                "lock_serialization_valid": lock_valid,
                "fan_latency_ms": _stats(lock_latencies),
            },
            "settlement_duration": {
                "predictions_settled": predictions_scored_count,
                "record_delivery_ms": settlement_db_ms,
                "step_once_total_ms": step_total_ms,
            },
            "leaderboard_query": {
                "calls": 20,
                "total_ranked": total_ranked,
                "sql_query_count": sql_count,
                "latency_ms": _stats(lb_latencies),
            },
            "ws_prediction_scored_50": {
                "clients": 50,
                "drops": ws_drops,
                "duplicates": ws_dups,
                "errors_count": len(ws_errors),
                "errors": ws_errors[:5],
                "latency_ms": _stats(ws_latencies),
            },
        }
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            if user_ids:
                await session.execute(delete(User).where(User.id.in_(user_ids)))
            await session.commit()
        await app.state.db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="M4 predictions & leaderboard benchmark.")
    parser.add_argument(
        "--database-url",
        default=os.getenv(
            "TEST_DATABASE_URL",
            os.getenv(
                "DATABASE_URL",
                "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz_test_m4",
            ),
        ),
        help="PostgreSQL asyncpg URL (isolated test DB recommended).",
    )
    args = parser.parse_args()
    report = asyncio.run(run_benchmark(args.database_url))
    print(json.dumps(report, indent=2))
    ok = (
        report["concurrent_submissions_50"]["successes"] == 50
        and report["concurrent_submissions_50"]["errors_count"] == 0
        and report["lock_boundary_25_vs_wide"]["lock_serialization_valid"] is True
        and report["settlement_duration"]["predictions_settled"] == 50
        and report["leaderboard_query"]["total_ranked"] == 50
        and report["ws_prediction_scored_50"]["drops"] == 0
        and report["ws_prediction_scored_50"]["duplicates"] == 0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
