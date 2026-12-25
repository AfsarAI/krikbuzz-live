"""Native WebSocket hub implementing race-free BUFFERING -> DRAINING -> LIVE replay."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import func, select

from app.core.database import DatabaseManager
from app.matches.models import Delivery, Innings, Match
from app.realtime.broker import EventBroker, EventCallback
from app.realtime.events import (
    build_ball_event,
    build_error_event,
    build_ping_event,
    build_pong_event,
    build_replay_complete_event,
    serialize_event,
)

logger = logging.getLogger(__name__)

ConnState = Literal["BUFFERING", "DRAINING", "LIVE"]

# Tuple: (balls_batch, earliest_available_seq_or_none)
ReplayChunk = tuple[list[dict[str, Any]], int | None]
ReplayLoader = Callable[[str, int, int, bool], Awaitable[ReplayChunk]]


@dataclass(eq=False, slots=True)
class ClientConnection:
    """State and bounded outbound queue for one connected WebSocket client."""

    conn_id: str
    websocket: WebSocket
    match_id: str
    client_ip: str
    user_id: uuid.UUID | None
    send_queue: asyncio.Queue[str]
    state: ConnState = "BUFFERING"
    buffer: list[tuple[int | None, str]] = field(default_factory=list)
    last_sent_seq: int = 0
    evicted: bool = False
    eviction_code: int = 1000
    eviction_reason: str = ""
    evicted_event: asyncio.Event = field(default_factory=asyncio.Event)
    last_send_at: float = field(default_factory=time.monotonic)
    callback: EventCallback | None = None


class WebSocketHub:
    """Manages per-match WebSocket rooms, bounded queues, heartbeats, and gap-free replay."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        broker: EventBroker,
        send_queue_size: int = 128,
        max_buffer_size: int = 512,
        replay_chunk_size: int = 200,
        heartbeat_interval_seconds: float = 25.0,
        send_timeout_seconds: float = 5.0,
        max_connections_per_ip: int = 100,
        replay_loader: ReplayLoader | None = None,
    ) -> None:
        self._db = db
        self._broker = broker
        self.send_queue_size = send_queue_size
        self.max_buffer_size = max_buffer_size
        self.replay_chunk_size = replay_chunk_size
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.send_timeout_seconds = send_timeout_seconds
        self.max_connections_per_ip = max_connections_per_ip
        self._replay_loader = replay_loader or self._default_replay_loader

        self._rooms: dict[str, set[ClientConnection]] = defaultdict(set)
        self._ip_counts: dict[str, int] = defaultdict(int)
        self.total_evictions: int = 0
        self.total_connections_accepted: int = 0
        self.total_frames_sent: int = 0

    def active_connection_count(self) -> int:
        return sum(len(room) for room in self._rooms.values())

    def get_metrics(self) -> dict[str, Any]:
        return {
            "active_connections": self.active_connection_count(),
            "connections_by_match": {mid: len(room) for mid, room in self._rooms.items()},
            "total_connections_accepted": self.total_connections_accepted,
            "total_evictions": self.total_evictions,
            "total_frames_sent": self.total_frames_sent,
        }

    async def _default_replay_loader(
        self,
        match_id: str,
        after_seq: int,
        limit: int,
        include_earliest: bool,
    ) -> ReplayChunk:
        """Load one ascending replay chunk from PostgreSQL outside any write lock."""
        async with self._db.session_factory() as session:
            match = await session.scalar(select(Match).where(Match.id == match_id))
            if match is None:
                return [], None
            earliest_seq: int | None = None
            if include_earliest:
                raw_min = await session.scalar(
                    select(func.min(Delivery.seq)).where(Delivery.match_id == match_id)
                )
                earliest_seq = int(raw_min) if raw_min is not None else None

            rows = list(
                await session.scalars(
                    select(Delivery)
                    .where(Delivery.match_id == match_id, Delivery.seq > after_seq)
                    .order_by(Delivery.seq.asc())
                    .limit(limit)
                )
            )
            if not rows:
                return [], earliest_seq

            innings_ids = {row.innings_id for row in rows}
            target_by_innings: dict[uuid.UUID, int | None] = {}
            if innings_ids:
                target_rows = await session.execute(
                    select(Innings.id, Innings.target_runs).where(Innings.id.in_(innings_ids))
                )
                target_by_innings = {row[0]: row[1] for row in target_rows}

            events = [
                build_ball_event(
                    row,
                    target_runs=target_by_innings.get(row.innings_id),
                    overs_per_innings=match.overs_per_innings,
                    replayed=True,
                )
                for row in rows
            ]
            return events, earliest_seq

    def _evict(self, conn: ClientConnection, *, code: int, reason: str) -> None:
        if conn.evicted:
            return
        conn.evicted = True
        conn.eviction_code = code
        conn.eviction_reason = reason
        self.total_evictions += 1
        conn.evicted_event.set()
        logger.warning(
            "Evicting WebSocket client conn_id=%s match_id=%s code=%d reason=%s",
            conn.conn_id,
            conn.match_id,
            code,
            reason,
        )

    def _make_callback(self, conn: ClientConnection) -> EventCallback:
        def on_event(event_seq: int | None, raw_json: str) -> None:
            if conn.evicted:
                return
            if conn.state == "BUFFERING":
                if len(conn.buffer) >= self.max_buffer_size:
                    self._evict(conn, code=4008, reason="replay_buffer_overflow")
                    return
                conn.buffer.append((event_seq, raw_json))
                return

            # In LIVE mode (DRAINING never yields control to the event loop):
            if event_seq is not None:
                if event_seq <= conn.last_sent_seq:
                    return
                conn.last_sent_seq = event_seq

            try:
                conn.send_queue.put_nowait(raw_json)
            except asyncio.QueueFull:
                self._evict(conn, code=4008, reason="slow_consumer")

        return on_event

    def _register(self, conn: ClientConnection) -> None:
        callback = self._make_callback(conn)
        conn.callback = callback
        self._rooms[conn.match_id].add(conn)
        self._ip_counts[conn.client_ip] += 1
        self._broker.subscribe(conn.match_id, callback)
        self.total_connections_accepted += 1

    def _unregister(self, conn: ClientConnection) -> None:
        if conn.callback is not None:
            self._broker.unsubscribe(conn.match_id, conn.callback)
            conn.callback = None
        room = self._rooms.get(conn.match_id)
        if room is not None:
            room.discard(conn)
            if not room:
                del self._rooms[conn.match_id]
        if self._ip_counts.get(conn.client_ip, 0) > 1:
            self._ip_counts[conn.client_ip] -= 1
        else:
            self._ip_counts.pop(conn.client_ip, None)

    async def _enqueue_replay(self, conn: ClientConnection, raw_json: str) -> bool:
        try:
            await asyncio.wait_for(
                conn.send_queue.put(raw_json),
                timeout=self.send_timeout_seconds,
            )
            return True
        except TimeoutError:
            self._evict(conn, code=4008, reason="slow_consumer")
            return False

    async def _writer_loop(self, conn: ClientConnection) -> None:
        try:
            while not conn.evicted:
                message = await conn.send_queue.get()
                await asyncio.wait_for(
                    conn.websocket.send_text(message),
                    timeout=self.send_timeout_seconds,
                )
                conn.last_send_at = time.monotonic()
                self.total_frames_sent += 1
        except TimeoutError:
            self._evict(conn, code=4008, reason="slow_consumer")
        except (WebSocketDisconnect, RuntimeError, OSError):
            self._evict(conn, code=1001, reason="client_disconnected")
        except asyncio.CancelledError:
            raise

    async def _heartbeat_loop(self, conn: ClientConnection) -> None:
        try:
            while not conn.evicted:
                await asyncio.sleep(self.heartbeat_interval_seconds)
                if conn.evicted:
                    return
                idle = time.monotonic() - conn.last_send_at
                if idle >= self.heartbeat_interval_seconds:
                    try:
                        conn.send_queue.put_nowait(serialize_event(build_ping_event()))
                    except asyncio.QueueFull:
                        self._evict(conn, code=4008, reason="slow_consumer")
                        return
        except asyncio.CancelledError:
            raise

    async def _replay_and_go_live(self, conn: ClientConnection, *, since: int) -> bool:
        high_water_seq = since
        conn.last_sent_seq = since
        history_truncated = False
        first_chunk = True

        # Step 2 & 3: Stream persisted rows strictly ascending while live events buffer.
        while not conn.evicted:
            events, earliest_seq = await self._replay_loader(
                conn.match_id,
                high_water_seq,
                self.replay_chunk_size,
                first_chunk,
            )
            if first_chunk:
                history_truncated = earliest_seq is not None and (since + 1) < earliest_seq
                first_chunk = False
            if not events:
                break

            for event in events:
                if conn.evicted:
                    return False
                seq = int(event["seq"])
                if seq <= conn.last_sent_seq:
                    continue
                ok = await self._enqueue_replay(conn, serialize_event(event))
                if not ok:
                    return False
                high_water_seq = seq
                conn.last_sent_seq = seq

        # Step 4: Drain buffer and flip to LIVE atomically (zero awaits inside switch!).
        deadline = time.monotonic() + self.send_timeout_seconds
        while True:
            if conn.evicted:
                return False
            needed = 1 + len(conn.buffer)
            if needed > conn.send_queue.maxsize or len(conn.buffer) > self.max_buffer_size:
                self._evict(conn, code=4008, reason="slow_consumer")
                return False
            free = conn.send_queue.maxsize - conn.send_queue.qsize()
            if free >= needed:
                # === ATOMIC SINGLE-LOOP-TURN SECTION (ZERO awaits) ===
                conn.state = "DRAINING"
                conn.send_queue.put_nowait(
                    serialize_event(
                        build_replay_complete_event(
                            replayed_through_seq=high_water_seq,
                            history_truncated=history_truncated,
                        )
                    )
                )
                pending_balls = sorted(
                    (
                        item
                        for item in conn.buffer
                        if item[0] is not None and item[0] > high_water_seq
                    ),
                    key=lambda item: item[0],  # type: ignore[arg-type,return-value]
                )
                pending_other = [item for item in conn.buffer if item[0] is None]
                for event_seq, raw_json in pending_balls:
                    assert event_seq is not None
                    if event_seq > conn.last_sent_seq:
                        conn.send_queue.put_nowait(raw_json)
                        conn.last_sent_seq = event_seq
                        high_water_seq = event_seq
                for _, raw_json in pending_other:
                    conn.send_queue.put_nowait(raw_json)
                conn.buffer.clear()
                conn.state = "LIVE"
                return True
            if time.monotonic() >= deadline:
                self._evict(conn, code=4008, reason="slow_consumer")
                return False
            await asyncio.sleep(0.01)

    async def _reject(self, websocket: WebSocket, *, code: int, error_code: str, msg: str) -> None:
        await websocket.accept()
        with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
            await websocket.send_text(serialize_event(build_error_event(error_code, msg)))
        with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
            await websocket.close(code=code, reason=error_code)

    async def serve(
        self,
        websocket: WebSocket,
        *,
        match_id: str,
        since: int,
        client_ip: str,
        user_id: uuid.UUID | None = None,
    ) -> None:
        """Accept, replay missed deliveries gap-free, and stream live events."""
        if self._ip_counts.get(client_ip, 0) >= self.max_connections_per_ip:
            await self._reject(
                websocket,
                code=4029,
                error_code="TOO_MANY_CONNECTIONS",
                msg="Per-IP WebSocket connection limit exceeded",
            )
            return

        await websocket.accept()
        conn = ClientConnection(
            conn_id=uuid.uuid4().hex[:12],
            websocket=websocket,
            match_id=match_id,
            client_ip=client_ip,
            user_id=user_id,
            send_queue=asyncio.Queue(maxsize=self.send_queue_size),
        )
        # Step 1: Subscribe in BUFFERING mode strictly BEFORE querying PostgreSQL.
        self._register(conn)
        writer_task = asyncio.create_task(self._writer_loop(conn), name=f"ws-writer-{conn.conn_id}")
        heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(conn), name=f"ws-hb-{conn.conn_id}"
        )

        async def _reader() -> None:
            while not conn.evicted:
                raw_msg = await websocket.receive_text()
                try:
                    parsed = json.loads(raw_msg)
                except ValueError:
                    continue
                if isinstance(parsed, dict) and parsed.get("type") == "ping":
                    try:
                        conn.send_queue.put_nowait(serialize_event(build_pong_event()))
                    except asyncio.QueueFull:
                        self._evict(conn, code=4008, reason="slow_consumer")
                        return

        reader_task: asyncio.Task[None] | None = None
        evict_task: asyncio.Task[bool] | None = None
        try:
            caught_up = await self._replay_and_go_live(conn, since=since)
            if caught_up and not conn.evicted:
                reader_task = asyncio.create_task(_reader(), name=f"ws-reader-{conn.conn_id}")
                evict_task = asyncio.create_task(conn.evicted_event.wait())
                done, pending = await asyncio.wait(
                    {reader_task, evict_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if task is reader_task and not task.cancelled():
                        exc = task.exception()
                        if exc is not None and not isinstance(exc, WebSocketDisconnect):
                            raise exc

            if conn.evicted:
                with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                    await websocket.close(code=conn.eviction_code, reason=conn.eviction_reason)
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception(
                "Unexpected WebSocket error conn_id=%s match_id=%s",
                conn.conn_id,
                conn.match_id,
            )
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                await websocket.close(code=1011, reason="internal_error")
        finally:
            conn.evicted = True
            self._unregister(conn)
            for bg_task in (writer_task, heartbeat_task, reader_task, evict_task):
                if bg_task is not None and not bg_task.done():
                    bg_task.cancel()
            await asyncio.gather(
                *[t for t in (writer_task, heartbeat_task, reader_task, evict_task) if t],
                return_exceptions=True,
            )
