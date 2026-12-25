"""Contract and race-condition tests for native WebSocket `/ws` hub and replay."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import socket
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import uvicorn
import websockets
from fastapi import FastAPI
from sqlalchemy import delete
from starlette.websockets import WebSocketDisconnect
from websockets.exceptions import ConnectionClosed

from app.core.config import Settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import create_access_token
from app.main import create_app
from app.matches.models import Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery
from app.realtime.broker import InMemoryBroker
from app.realtime.events import build_cycle_started_event
from app.realtime.hub import WebSocketHub
from app.realtime.router import match_websocket

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_TEST_SECRET = "websocket-contract-test-secret-with-entropy-123456"


def _make_fake_ball(match_id: str, seq: int, *, replayed: bool = False) -> dict:
    return {
        "type": "ball",
        "match_id": match_id,
        "cycle": 1,
        "innings": 1,
        "seq": seq,
        "over": 1 + (seq - 1) // 6,
        "delivery_in_over": 1 + (seq - 1) % 6,
        "legal_ball_number": 1 + (seq - 1) % 6,
        "overs_display": f"{seq // 6}.{seq % 6}",
        "batter": "V. Kohli",
        "non_striker": "R. Sharma",
        "bowler": "M. Starc",
        "batter_runs": 1,
        "extra_runs": 0,
        "extras_type": "none",
        "total_runs": 1,
        "is_legal": True,
        "is_wicket": False,
        "wicket_type": None,
        "dismissed_batter": None,
        "fielder": None,
        "score": {
            "runs": seq,
            "wickets": 0,
            "legal_balls": seq,
            "overs": f"{seq // 6}.{seq % 6}",
            "run_rate": 6.0,
            "target_runs": None,
            "required_run_rate": None,
        },
        "commentary": None,
        "commentary_status": "pending",
        "replayed": replayed,
        "bowled_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


class _FakeWebSocket:
    """In-memory WebSocket double for deterministic concurrency/eviction unit tests."""

    def __init__(
        self,
        *,
        slow_delay: float = 0.0,
        accept_delay: float = 0.0,
        query_params: dict[str, str] | None = None,
        client_host: str = "127.0.0.1",
        app: object | None = None,
    ) -> None:
        self.sent: list[dict] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None
        self.query_params = query_params or {}
        self.client = SimpleNamespace(host=client_host)
        self.app = app
        self._slow_delay = slow_delay
        self._accept_delay = accept_delay
        self._recv_queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def accept(self) -> None:
        if self._accept_delay > 0:
            await asyncio.sleep(self._accept_delay)

    async def send_text(self, data: str) -> None:
        if self._slow_delay > 0:
            await asyncio.sleep(self._slow_delay)
        self.sent.append(json.loads(data))

    async def receive_text(self) -> str:
        item = await self._recv_queue.get()
        if item is None:
            raise WebSocketDisconnect(1000)
        return item

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code
        self.closed_reason = reason
        await self._recv_queue.put(None)

    def send_client_json(self, payload: dict) -> None:
        self._recv_queue.put_nowait(json.dumps(payload))

    def disconnect(self) -> None:
        self._recv_queue.put_nowait(None)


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


async def _assert_ws_closed(ws, expected_code: int) -> None:
    with pytest.raises(ConnectionClosed) as exc:
        await asyncio.wait_for(ws.recv(), timeout=5.0)
    assert exc.value.rcvd is not None
    assert exc.value.rcvd.code == expected_code


async def test_buffering_draining_live_race_has_zero_gaps_and_zero_duplicates() -> None:
    """Deterministic proof of docs/06 Section 4.2 with exact FIFO non-ball interleaving."""
    broker = InMemoryBroker()
    replay_entered = asyncio.Event()
    allow_replay_finish = asyncio.Event()

    async def controlled_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        if after_seq == 10:
            replay_entered.set()
            await allow_replay_finish.wait()
            return ([_make_fake_ball(match_id, s, replayed=True) for s in (11, 12, 13, 14)], 1)
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        replay_loader=controlled_loader,
        heartbeat_interval_seconds=60.0,
    )
    ws = _FakeWebSocket()
    serve_task = asyncio.create_task(
        hub.serve(ws, match_id="demo", since=10, client_ip="127.0.0.1")  # type: ignore[arg-type]
    )

    await replay_entered.wait()
    # Mid-replay live commits: duplicate 14, new 15, non-ball cycle_started, and 16.
    broker.publish("demo", _make_fake_ball("demo", 14, replayed=False))
    broker.publish("demo", _make_fake_ball("demo", 15, replayed=False))
    broker.publish("demo", build_cycle_started_event(match_id="demo", cycle=2, innings=1, seq=15))
    broker.publish("demo", _make_fake_ball("demo", 16, replayed=False))

    allow_replay_finish.set()
    await asyncio.sleep(0.05)

    # Also test live duplicate drop + next live ball 17 + JSON pong handling.
    ws.send_client_json({"type": "pong"})
    broker.publish("demo", _make_fake_ball("demo", 15, replayed=False))
    broker.publish("demo", _make_fake_ball("demo", 17, replayed=False))
    await asyncio.sleep(0.05)

    ws.disconnect()
    await serve_task

    ball_seqs = [m["seq"] for m in ws.sent if m["type"] == "ball"]
    assert ball_seqs == [11, 12, 13, 14, 15, 16, 17]
    replay_flags = [m["replayed"] for m in ws.sent if m["type"] == "ball"]
    assert replay_flags == [True, True, True, True, False, False, False]

    rc_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "replay_complete")
    assert ws.sent[rc_index]["replayed_through_seq"] == 14
    assert ws.sent[rc_index]["history_truncated"] is False
    # Exact FIFO order preserved after replay_complete: ball 15 -> cycle_started -> ball 16.
    b15_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "ball" and m["seq"] == 15)
    cs_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "cycle_started")
    b16_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "ball" and m["seq"] == 16)
    b17_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "ball" and m["seq"] == 17)
    assert rc_index < b15_index < cs_index < b16_index < b17_index
    assert hub.total_evictions == 0
    assert hub.total_disconnects == 1


async def test_buffer_larger_than_send_queue_drains_without_false_4008() -> None:
    """Buffering 150+ items with send_queue_size=16, max_buffer_size=256 delivers FIFO."""
    broker = InMemoryBroker()
    replay_entered = asyncio.Event()
    allow_replay_finish = asyncio.Event()

    async def controlled_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        if after_seq == 0:
            replay_entered.set()
            await allow_replay_finish.wait()
            return ([_make_fake_ball(match_id, s, replayed=True) for s in range(1, 6)], 1)
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        send_queue_size=16,
        max_buffer_size=256,
        send_timeout_seconds=1.0,
        heartbeat_interval_seconds=60.0,
        replay_loader=controlled_loader,
    )
    ws = _FakeWebSocket()
    serve_task = asyncio.create_task(
        hub.serve(ws, match_id="demo", since=0, client_ip="127.0.0.1")  # type: ignore[arg-type]
    )

    await replay_entered.wait()
    # Duplicate seq 5 + 150 new live balls (6..155) + interleaved cycle_started between 80 & 81.
    broker.publish("demo", _make_fake_ball("demo", 5, replayed=False))
    for seq in range(6, 156):
        broker.publish("demo", _make_fake_ball("demo", seq, replayed=False))
        if seq == 80:
            broker.publish(
                "demo", build_cycle_started_event(match_id="demo", cycle=2, innings=1, seq=80)
            )

    allow_replay_finish.set()
    await asyncio.sleep(0.15)
    broker.publish("demo", _make_fake_ball("demo", 156, replayed=False))
    await asyncio.sleep(0.05)

    ws.disconnect()
    await serve_task

    assert ws.closed_code is None
    assert hub.total_evictions == 0
    assert hub.total_disconnects == 1
    ball_seqs = [m["seq"] for m in ws.sent if m["type"] == "ball"]
    assert ball_seqs == list(range(1, 157))

    rc_idx = next(i for i, m in enumerate(ws.sent) if m["type"] == "replay_complete")
    assert ws.sent[rc_idx]["replayed_through_seq"] == 5
    b80_idx = next(i for i, m in enumerate(ws.sent) if m["type"] == "ball" and m["seq"] == 80)
    cs_idx = next(i for i, m in enumerate(ws.sent) if m["type"] == "cycle_started")
    b81_idx = next(i for i, m in enumerate(ws.sent) if m["type"] == "ball" and m["seq"] == 81)
    assert rc_idx < b80_idx < cs_idx < b81_idx


async def test_slow_client_evicted_with_4008_without_blocking_healthy_client() -> None:
    broker = InMemoryBroker()

    async def empty_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        send_queue_size=4,
        max_buffer_size=8,
        send_timeout_seconds=0.3,
        heartbeat_interval_seconds=60.0,
        replay_loader=empty_loader,
    )
    slow_ws = _FakeWebSocket(slow_delay=0.2)
    fast_ws = _FakeWebSocket(slow_delay=0.0)

    t_slow = asyncio.create_task(
        hub.serve(slow_ws, match_id="demo", since=0, client_ip="1.1.1.1")  # type: ignore[arg-type]
    )
    t_fast = asyncio.create_task(
        hub.serve(fast_ws, match_id="demo", since=0, client_ip="2.2.2.2")  # type: ignore[arg-type]
    )
    await asyncio.sleep(0.05)

    for seq in range(1, 15):
        broker.publish("demo", _make_fake_ball("demo", seq, replayed=False))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.15)

    fast_ws.disconnect()
    await asyncio.gather(t_slow, t_fast)

    assert slow_ws.closed_code == 4008
    assert hub.total_evictions == 1
    assert hub.total_disconnects == 1
    assert hub.get_metrics()["total_disconnects"] == 1
    assert [m["seq"] for m in fast_ws.sent if m["type"] == "ball"] == list(range(1, 15))
    assert hub.active_connection_count() == 0


async def test_concurrent_handshakes_enforce_per_ip_cap_without_toctou() -> None:
    """Launching max_connections_per_ip + 10 simultaneous serve() calls strictly enforces cap."""
    broker = InMemoryBroker()
    cap = 5

    async def empty_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        max_connections_per_ip=cap,
        heartbeat_interval_seconds=60.0,
        replay_loader=empty_loader,
    )
    sockets = [_FakeWebSocket(accept_delay=0.02) for _ in range(cap + 10)]
    tasks = [
        asyncio.create_task(
            hub.serve(ws, match_id="demo", since=0, client_ip="10.0.0.9")  # type: ignore[arg-type]
        )
        for ws in sockets
    ]

    await asyncio.sleep(0.08)
    rejected = [ws for ws in sockets if ws.closed_code == 4029]
    active = [ws for ws in sockets if ws.closed_code is None]
    assert len(active) == cap
    assert len(rejected) == 10
    assert hub.active_connection_count() == cap
    assert not hub.can_accept_ip("10.0.0.9")

    for ws in active:
        ws.disconnect()
    await asyncio.gather(*tasks)

    assert hub.active_connection_count() == 0
    assert hub.can_accept_ip("10.0.0.9")
    assert hub.total_evictions == 0
    assert hub.total_disconnects == cap


async def test_over_limit_ip_and_bad_handshake_rate_limit_skip_db(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Over-limit IPs and blocked handshake-failure floods return 4029 without touching DB."""
    broker = InMemoryBroker()

    class _FailIfCalledDB:
        def session_factory(self):
            raise AssertionError("Database session_factory must not be called")

    async def empty_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        max_connections_per_ip=1,
        handshake_failure_limit=2,
        handshake_failure_window_seconds=60,
        replay_loader=empty_loader,
    )
    fake_app = SimpleNamespace(
        state=SimpleNamespace(
            ws_hub=hub,
            db=_FailIfCalledDB(),
            jwt_secret=_TEST_SECRET,
            rate_limiter=SlidingWindowRateLimiter(),
            settings=SimpleNamespace(rate_limit_enabled=True),
        )
    )

    # 1. Saturate IP cap, then verify /ws rejects 4029 before hitting DB.
    holder = _FakeWebSocket()
    holder_task = asyncio.create_task(
        hub.serve(holder, match_id="demo", since=0, client_ip="203.0.113.10")  # type: ignore[arg-type]
    )
    await asyncio.sleep(0.02)
    ws_over_cap = _FakeWebSocket(
        query_params={"matchId": "demo", "since": "0", "token": "secret-jwt-value"},
        client_host="203.0.113.10",
        app=fake_app,
    )
    await match_websocket(ws_over_cap)  # type: ignore[arg-type]
    assert ws_over_cap.closed_code == 4029
    assert ws_over_cap.sent[0]["code"] == "TOO_MANY_CONNECTIONS"
    holder.disconnect()
    await holder_task

    # 2. Trip per-IP handshake failure limit (2 bad `since` values), then verify 3rd skips DB.
    hub_rl = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        max_connections_per_ip=5,
        handshake_failure_limit=2,
        handshake_failure_window_seconds=60,
        replay_loader=empty_loader,
    )
    fake_app_rl = SimpleNamespace(
        state=SimpleNamespace(
            ws_hub=hub_rl,
            db=_FailIfCalledDB(),
            jwt_secret=_TEST_SECRET,
            rate_limiter=SlidingWindowRateLimiter(),
            settings=SimpleNamespace(rate_limit_enabled=True),
        )
    )
    with caplog.at_level(logging.DEBUG):
        for expected_code, expected_err in (
            (4000, "INVALID_SINCE"),
            (4000, "INVALID_SINCE"),
            (4029, "RATE_LIMITED"),
        ):
            bad_since = _FakeWebSocket(
                query_params={"matchId": "demo", "since": "-1", "token": "secret-jwt-value"},
                client_host="203.0.113.30",
                app=fake_app_rl,
            )
            await match_websocket(bad_since)  # type: ignore[arg-type]
            assert bad_since.closed_code == expected_code
            assert bad_since.sent[0]["code"] == expected_err

        blocked_ws = _FakeWebSocket(
            query_params={"matchId": "demo", "since": "0", "token": "secret-jwt-value"},
            client_host="203.0.113.30",
            app=fake_app_rl,
        )
        await match_websocket(blocked_ws)  # type: ignore[arg-type]
        assert blocked_ws.closed_code == 4029
        assert blocked_ws.sent[0]["code"] == "RATE_LIMITED"
        assert "secret-jwt-value" not in caplog.text
        for frame in blocked_ws.sent:
            assert "secret-jwt-value" not in frame.get("message", "")


async def test_disconnect_during_replay_cancels_promptly_without_eviction() -> None:
    """Reader runs during replay so client disconnects cancel replay and skip total_evictions."""
    broker = InMemoryBroker()
    replay_entered = asyncio.Event()
    replay_cancelled = asyncio.Event()

    async def hanging_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        replay_entered.set()
        try:
            await asyncio.sleep(30.0)
        except asyncio.CancelledError:
            replay_cancelled.set()
            raise
        return ([], None)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        heartbeat_interval_seconds=60.0,
        replay_loader=hanging_loader,
    )
    ws = _FakeWebSocket()
    serve_task = asyncio.create_task(
        hub.serve(ws, match_id="demo", since=0, client_ip="127.0.0.1")  # type: ignore[arg-type]
    )
    await replay_entered.wait()
    ws.disconnect()
    await asyncio.wait_for(serve_task, timeout=2.0)

    assert replay_cancelled.is_set()
    assert hub.total_evictions == 0
    assert hub.total_disconnects == 1
    assert hub.active_connection_count() == 0


async def test_since_ahead_of_latest_seq_emits_error_and_delivers_future_balls() -> None:
    """Ahead-of-head `since` emits SINCE_AHEAD_OF_HEAD and resumes without dropping live balls."""
    broker = InMemoryBroker()

    async def empty_loader(match_id: str, after_seq: int, limit: int, include_earliest: bool):
        return ([], 1)

    hub = WebSocketHub(
        db=None,  # type: ignore[arg-type]
        broker=broker,
        heartbeat_interval_seconds=60.0,
        replay_loader=empty_loader,
    )
    ws = _FakeWebSocket()
    serve_task = asyncio.create_task(
        hub.serve(
            ws,  # type: ignore[arg-type]
            match_id="demo",
            since=50,
            client_ip="127.0.0.1",
            latest_seq=4,
        )
    )
    await asyncio.sleep(0.05)

    broker.publish("demo", _make_fake_ball("demo", 5, replayed=False))
    await asyncio.sleep(0.05)
    ws.disconnect()
    await serve_task

    assert ws.sent[0]["type"] == "error"
    assert ws.sent[0]["code"] == "SINCE_AHEAD_OF_HEAD"
    assert ws.sent[1] == {
        "type": "replay_complete",
        "replayed_through_seq": 4,
        "history_truncated": True,
    }
    assert [m["seq"] for m in ws.sent if m["type"] == "ball"] == [5]


async def test_startup_warning_when_redis_url_configured_with_in_memory_broker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Startup emits an explicit WARNING when REDIS_URL is set while InMemoryBroker is active."""
    secret_url = "redis://:supersecretredis@127.0.0.1:6379/0"
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_SECRET,
        demo_simulator_enabled=False,
        redis_url=secret_url,
    )
    root_logger = logging.getLogger()
    saved_handlers = list(root_logger.handlers)
    saved_level = root_logger.level
    try:
        app = create_app(settings)
        fake_probe = SimpleNamespace(ok=True, latency_ms=1.0, alembic_revision="head")

        with (
            patch.object(app.state.db, "check_health", new=AsyncMock(return_value=fake_probe)),
            patch.object(app.state.db, "dispose", new=AsyncMock()),
        ):
            async with app.router.lifespan_context(app):
                pass
    finally:
        root_logger.handlers[:] = saved_handlers
        root_logger.setLevel(saved_level)

    output = capsys.readouterr().out
    records = [json.loads(line) for line in output.splitlines() if line.strip().startswith("{")]
    warnings = [rec["message"] for rec in records if rec.get("level") == "WARNING"]
    assert any(
        "REDIS_URL" in msg and "InMemoryBroker" in msg and "--workers 1" in msg for msg in warnings
    )
    assert "supersecretredis" not in output


@pytest.mark.integration
async def test_websocket_validation_replay_reconnect_and_ping_pong() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_SECRET,
        demo_simulator_enabled=False,
    )
    app = create_app(settings)
    match_id = f"ws-int-{uuid.uuid4().hex[:8]}"

    async def _seed_initial() -> bool:
        probe = await app.state.db.check_health()
        if not probe.ok:
            await app.state.db.dispose()
            return False
        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="WS Contract Match",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=2,
            )
            for runs in (0, 1, 4, 6):
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=runs),
                )
        await app.state.db.dispose()
        return True

    async def _cleanup() -> None:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await app.state.db.dispose()

    ok = await _seed_initial()
    if not ok:
        pytest.skip("PostgreSQL not reachable in this environment")

    try:
        async with _run_uvicorn_server(app) as ws_base:
            # 1. Validation close codes
            async with websockets.connect(
                f"{ws_base}/ws?matchId=missing-id&since=0", proxy=None
            ) as ws:
                err = await _recv_json(ws)
                assert err["type"] == "error"
                assert err["code"] == "MATCH_NOT_FOUND"
                await _assert_ws_closed(ws, 4004)

            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=-1", proxy=None
            ) as ws:
                err = await _recv_json(ws)
                assert err["code"] == "INVALID_SINCE"
                await _assert_ws_closed(ws, 4000)

            async with websockets.connect(f"{ws_base}/ws?since=0", proxy=None) as ws:
                err = await _recv_json(ws)
                assert err["code"] == "INVALID_MATCH_ID"
                await _assert_ws_closed(ws, 4000)

            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=0&token=bad.jwt", proxy=None
            ) as ws:
                err = await _recv_json(ws)
                assert err["code"] == "INVALID_TOKEN"
                await _assert_ws_closed(ws, 4001)

            # 2. Anonymous full replay + contract fields + ping/pong
            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None
            ) as ws:
                received = [await _recv_json(ws) for _ in range(5)]
                balls = received[:4]
                done_msg = received[4]
                assert [b["seq"] for b in balls] == [1, 2, 3, 4]
                assert all(b["type"] == "ball" and b["replayed"] is True for b in balls)
                assert {"target_runs", "required_run_rate"}.issubset(balls[0]["score"].keys())
                assert done_msg == {
                    "type": "replay_complete",
                    "replayed_through_seq": 4,
                    "history_truncated": False,
                }
                await ws.send(json.dumps({"type": "ping"}))
                assert (await _recv_json(ws))["type"] == "pong"

            # 3. Disconnect & reconnect since=2 -> only [3, 4]
            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=2", proxy=None
            ) as ws:
                b3 = await _recv_json(ws)
                b4 = await _recv_json(ws)
                done = await _recv_json(ws)
                assert (b3["seq"], b4["seq"]) == (3, 4)
                assert done["replayed_through_seq"] == 4

            # 4. Ahead-of-head cursor warns and clamps to latest_seq
            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=99", proxy=None
            ) as ws:
                err = await _recv_json(ws)
                done = await _recv_json(ws)
                assert err["code"] == "SINCE_AHEAD_OF_HEAD"
                assert done == {
                    "type": "replay_complete",
                    "replayed_through_seq": 4,
                    "history_truncated": True,
                }

            # 5. Valid unused token fails closed with 4001 when user absent from DB
            orphan_token = create_access_token(
                user_id=uuid.uuid4(), role="fan", secret=_TEST_SECRET, expires_minutes=15
            )
            async with websockets.connect(
                f"{ws_base}/ws?matchId={match_id}&since=0&token={orphan_token}", proxy=None
            ) as ws:
                err = await _recv_json(ws)
                assert err["code"] == "INVALID_TOKEN"
                await _assert_ws_closed(ws, 4001)
    finally:
        await _cleanup()
