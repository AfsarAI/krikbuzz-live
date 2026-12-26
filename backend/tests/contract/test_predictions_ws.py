"""WebSocket contract tests for `prediction_scored`, replay, disconnect, and post-commit."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import uuid
from collections.abc import AsyncIterator

import pytest
import uvicorn
import websockets
from fastapi import FastAPI
from sqlalchemy import delete, func, select

from app.auth.models import User
from app.core.config import Settings
from app.main import create_app
from app.matches import service as matches_service
from app.matches.models import Match
from app.matches.service import create_match
from app.predictions.models import OverSettlement, Prediction
from app.predictions.service import get_leaderboard, submit_prediction
from app.simulator.schemas import SimulatedOutcomeInput

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_TEST_JWT_KEY = "m4-ws-contract-signing-key-with-plenty-entropy-112233"
_DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$dGVzdHNhbHQ$dGVzdGhhc2g"
_EXPECTED_PREDICTION_SCORED_KEYS = {
    "type",
    "match_id",
    "cycle",
    "innings",
    "over",
    "actual_runs",
    "winning_bucket",
    "settlement_reason",
    "predictions_scored",
    "settled_at_seq",
    "settled_at",
}


@contextlib.asynccontextmanager
async def _run_uvicorn_server(app: FastAPI) -> AsyncIterator[str]:
    """Run FastAPI inside an in-process uvicorn server on an ephemeral loopback port."""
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
                raise RuntimeError("Uvicorn test server exited before starting")
            await asyncio.sleep(0.01)
        yield f"ws://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10.0)
        sock.close()


async def _recv_json(ws) -> dict:
    return json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))


async def _wait_for_replay_complete(ws) -> list[dict]:
    frames: list[dict] = []
    while True:
        msg = await _recv_json(ws)
        frames.append(msg)
        if msg["type"] == "replay_complete":
            return frames


async def _seed_match_and_users(app, match_id: str, tag: str) -> list[User] | None:
    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        return None
    users: list[User] = []
    async with app.state.db.session_factory() as session:
        await create_match(
            session,
            match_id=match_id,
            title="WS Prediction Contract Match",
            team_a="IND XI",
            team_b="AUS XI",
            overs_per_innings=2,
        )
        for idx, _bucket in enumerate(("0-5", "6-10")):
            user = User(
                email=f"ws-{tag}-u{idx}@example.invalid",
                name=f"WS Fan {idx}",
                password_hash=_DUMMY_HASH,
                role="fan",
                is_active=True,
            )
            session.add(user)
            users.append(user)
        await session.commit()
        for user in users:
            await session.refresh(user)
        for user, bucket in zip(users, ("0-5", "6-10"), strict=True):
            await submit_prediction(
                session,
                match_id=match_id,
                user_id=user.id,
                innings=1,
                over=1,
                bucket=bucket,  # type: ignore[arg-type]
            )
    await app.state.db.dispose()
    return users


async def _cleanup(app, match_id: str, user_ids: list[uuid.UUID]) -> None:
    async with app.state.db.session_factory() as session:
        await session.execute(delete(Match).where(Match.id == match_id))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()
    await app.state.db.dispose()


@pytest.mark.integration
async def test_prediction_scored_ws_order_envelope_replay_and_disconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_JWT_KEY,
        demo_simulator_enabled=False,
    )
    app = create_app(settings)
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-ws-{tag}"
    users = await _seed_match_and_users(app, match_id, tag)
    if users is None:
        pytest.skip("PostgreSQL not reachable in this environment")

    try:
        async with _run_uvicorn_server(app) as ws_base:
            async with (
                websockets.connect(f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None) as ws_ok,
                websockets.connect(
                    f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None
                ) as ws_drop,
            ):
                await _wait_for_replay_complete(ws_ok)
                await _wait_for_replay_complete(ws_drop)

                # Step first 5 legal balls (1 run each = 5 runs so far).
                async def _recv_non_commentary(sock):
                    while True:
                        msg = await _recv_json(sock)
                        if msg.get("type") != "commentary":
                            return msg

                for _ in range(5):
                    await app.state.simulator.step_once(
                        match_id,
                        outcome=SimulatedOutcomeInput(batter_runs=1),
                    )
                seen_ok = [await _recv_non_commentary(ws_ok) for _ in range(5)]
                seen_drop = [await _recv_non_commentary(ws_drop) for _ in range(5)]
                assert [m["seq"] for m in seen_ok] == [1, 2, 3, 4, 5]
                assert [m["seq"] for m in seen_drop] == [1, 2, 3, 4, 5]

                # Deterministically disconnect ws_drop literally mid-settlement.
                real_settle = matches_service.settle_over_in_tx
                entered_settlement = asyncio.Event()
                allow_settlement_finish = asyncio.Event()

                async def _paused_settle(session, **kwargs):
                    entered_settlement.set()
                    await allow_settlement_finish.wait()
                    return await real_settle(session, **kwargs)

                monkeypatch.setattr(matches_service, "settle_over_in_tx", _paused_settle)

                step_task = asyncio.create_task(
                    app.state.simulator.step_once(
                        match_id,
                        outcome=SimulatedOutcomeInput(batter_runs=2),
                    )
                )
                await entered_settlement.wait()
                await ws_drop.close()
                allow_settlement_finish.set()
                await step_task

                # Surviving subscriber receives ball (seq 6) THEN prediction_scored.
                ball_6 = await _recv_non_commentary(ws_ok)
                scored = await _recv_non_commentary(ws_ok)
                assert ball_6["type"] == "ball"
                assert ball_6["seq"] == 6
                assert set(scored.keys()) == _EXPECTED_PREDICTION_SCORED_KEYS
                assert scored["type"] == "prediction_scored"
                assert scored["match_id"] == match_id
                assert scored["cycle"] == 1
                assert scored["innings"] == 1
                assert scored["over"] == 1
                assert scored["actual_runs"] == 7
                assert scored["winning_bucket"] == "6-10"
                assert scored["settlement_reason"] == "over_completed"
                assert scored["predictions_scored"] == 2
                assert scored["settled_at_seq"] == 6
                assert scored["settled_at"].endswith("Z")
                assert "email" not in scored
                assert "user_id" not in scored
                assert "password_hash" not in scored

            # Reconnect replay since=3 yields [4, 5, 6] + replay_complete with zero dup points.
            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=3", proxy=None
            ) as ws_replay:
                replay_frames = await _wait_for_replay_complete(ws_replay)
                replay_balls = replay_frames[:-1]
                replay_done = replay_frames[-1]
                assert [b["seq"] for b in replay_balls] == [4, 5, 6]
                assert all(b["type"] == "ball" and b["replayed"] is True for b in replay_balls)
                assert replay_done == {
                    "type": "replay_complete",
                    "replayed_through_seq": 6,
                    "history_truncated": False,
                }

            async with app.state.db.session_factory() as session:
                lb = await get_leaderboard(session, match_id=match_id)
                assert lb.total_ranked == 2
                pts_map = {e.user_id: e.points for e in lb.leaderboard}
                assert pts_map[users[0].id] == 3  # 0-5 vs 6-10
                assert pts_map[users[1].id] == 10  # 6-10 exact
    finally:
        await _cleanup(app, match_id, [u.id for u in users])


@pytest.mark.integration
async def test_failed_record_delivery_publishes_no_prediction_scored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_JWT_KEY,
        demo_simulator_enabled=False,
    )
    app = create_app(settings)
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-wsrb-{tag}"
    users = await _seed_match_and_users(app, match_id, tag)
    if users is None:
        pytest.skip("PostgreSQL not reachable in this environment")

    try:
        async with (
            _run_uvicorn_server(app) as ws_base,
            websockets.connect(f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None) as ws,
        ):
            await _wait_for_replay_complete(ws)

            async def _recv_non_commentary(sock):
                while True:
                    msg = await _recv_json(sock)
                    if msg.get("type") != "commentary":
                        return msg

            for _ in range(5):
                await app.state.simulator.step_once(
                    match_id,
                    outcome=SimulatedOutcomeInput(batter_runs=1),
                )
            balls = [await _recv_non_commentary(ws) for _ in range(5)]
            assert [b["seq"] for b in balls] == [1, 2, 3, 4, 5]

            real_settle = matches_service.settle_over_in_tx

            async def _boom_after_insert(session, **kwargs):
                summary = await real_settle(session, **kwargs)
                assert summary is not None
                raise RuntimeError("injected pre-commit failure")

            monkeypatch.setattr(matches_service, "settle_over_in_tx", _boom_after_insert)

            with pytest.raises(RuntimeError, match="injected pre-commit failure"):
                await app.state.simulator.step_once(
                    match_id,
                    outcome=SimulatedOutcomeInput(batter_runs=2),
                )

            # Sending ping must return pong next — proving no ball 6 or prediction_scored sent.
            await ws.send(json.dumps({"type": "ping"}))
            next_frame = await _recv_non_commentary(ws)
            assert next_frame["type"] == "pong"

        async with app.state.db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            assert match is not None and match.current_seq == 5
            assert (
                await session.scalar(
                    select(func.count(OverSettlement.id)).where(OverSettlement.match_id == match_id)
                )
                == 0
            )
            preds = list(
                await session.scalars(select(Prediction).where(Prediction.match_id == match_id))
            )
            assert all(p.status == "pending" for p in preds)
    finally:
        await _cleanup(app, match_id, [u.id for u in users])
