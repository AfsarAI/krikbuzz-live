"""Contract and race-condition tests for native WebSocket `/ws` hub and replay."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.core.security import create_access_token
from app.main import create_app
from app.matches.models import Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery
from app.realtime.broker import InMemoryBroker
from app.realtime.events import build_cycle_started_event
from app.realtime.hub import WebSocketHub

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

    def __init__(self, *, slow_delay: float = 0.0) -> None:
        self.sent: list[dict] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None
        self._slow_delay = slow_delay
        self._recv_queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def accept(self) -> None:
        return None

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

    def disconnect(self) -> None:
        self._recv_queue.put_nowait(None)


async def test_buffering_draining_live_race_has_zero_gaps_and_zero_duplicates() -> None:
    """Deterministic proof of docs/06 Section 4.2: since=10, DB=[11..14], live dup 14 + 15 + 16."""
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
    # Mid-replay live commits: duplicate 14, new 15, non-ball cycle_started, and 16!
    broker.publish("demo", _make_fake_ball("demo", 14, replayed=False))
    broker.publish("demo", _make_fake_ball("demo", 15, replayed=False))
    broker.publish("demo", build_cycle_started_event(match_id="demo", cycle=2, innings=1, seq=15))
    broker.publish("demo", _make_fake_ball("demo", 16, replayed=False))

    allow_replay_finish.set()
    await asyncio.sleep(0.05)

    # Also test live duplicate drop + next live ball 17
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
    # Buffered non-ball event arrives strictly after replay_complete
    cs_index = next(i for i, m in enumerate(ws.sent) if m["type"] == "cycle_started")
    assert cs_index > rc_index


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
    assert [m["seq"] for m in fast_ws.sent if m["type"] == "ball"] == list(range(1, 15))
    assert hub.active_connection_count() == 0


@pytest.mark.integration
def test_websocket_validation_replay_reconnect_and_ping_pong() -> None:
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

    ok = asyncio.run(_seed_initial())
    if not ok:
        pytest.skip("PostgreSQL not reachable in this environment")

    try:
        with TestClient(app) as client:
            # 1. Validation close codes
            with client.websocket_connect("/ws?matchId=missing-id&since=0") as ws:
                err = ws.receive_json()
                assert err["type"] == "error"
                assert err["code"] == "MATCH_NOT_FOUND"
                with pytest.raises(WebSocketDisconnect) as exc:
                    ws.receive_json()
                assert exc.value.code == 4004

            with client.websocket_connect(f"/ws?matchId={match_id}&since=-1") as ws:
                err = ws.receive_json()
                assert err["code"] == "INVALID_SINCE"
                with pytest.raises(WebSocketDisconnect) as exc:
                    ws.receive_json()
                assert exc.value.code == 4000

            with client.websocket_connect("/ws?since=0") as ws:
                err = ws.receive_json()
                assert err["code"] == "INVALID_MATCH_ID"
                with pytest.raises(WebSocketDisconnect) as exc:
                    ws.receive_json()
                assert exc.value.code == 4000

            with client.websocket_connect(f"/ws?matchId={match_id}&since=0&token=bad.jwt") as ws:
                err = ws.receive_json()
                assert err["code"] == "INVALID_TOKEN"
                with pytest.raises(WebSocketDisconnect) as exc:
                    ws.receive_json()
                assert exc.value.code == 4001

            # 2. Anonymous full replay + contract fields + ping/pong
            with client.websocket_connect(f"/ws?matchId={match_id}&since=0") as ws:
                received = [ws.receive_json() for _ in range(5)]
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
                ws.send_json({"type": "ping"})
                assert ws.receive_json()["type"] == "pong"

            # 3. Disconnect & reconnect since=2 -> only [3, 4]
            with client.websocket_connect(f"/ws?matchId={match_id}&since=2") as ws:
                b3 = ws.receive_json()
                b4 = ws.receive_json()
                done = ws.receive_json()
                assert (b3["seq"], b4["seq"]) == (3, 4)
                assert done["replayed_through_seq"] == 4

            # Valid unused token check fails closed with 4001 when user absent from DB
            orphan_token = create_access_token(
                user_id=uuid.uuid4(), role="fan", secret=_TEST_SECRET, expires_minutes=15
            )
            with client.websocket_connect(
                f"/ws?matchId={match_id}&since=0&token={orphan_token}"
            ) as ws:
                err = ws.receive_json()
                assert err["code"] == "INVALID_TOKEN"
    finally:
        asyncio.run(_cleanup())
