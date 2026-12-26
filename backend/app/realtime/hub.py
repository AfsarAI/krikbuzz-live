"""Native WebSocket hub implementing race-free BUFFERING -> DRAINING -> LIVE replay."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import func, select

from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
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
    buffer: deque[tuple[int | None, str]] = field(default_factory=deque)
    last_sent_seq: int = 0
    evicted: bool = False
    eviction_code: int = 1000
    eviction_reason: str = ""
    counted_disconnect: bool = False
    evicted_event: asyncio.Event = field(default_factory=asyncio.Event)
    last_send_at: float = field(default_factory=time.monotonic)
    last_recv_at: float = field(default_factory=time.monotonic)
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
        handshake_failure_limit: int = 30,
        handshake_failure_window_seconds: int = 60,
        handshake_failure_max_keys: int = 10_000,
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
        self.handshake_failure_limit = handshake_failure_limit
        self.handshake_failure_window_seconds = handshake_failure_window_seconds
        self._handshake_failure_max_keys = handshake_failure_max_keys
        self._replay_loader = replay_loader or self._default_replay_loader

        self._rooms: dict[str, set[ClientConnection]] = defaultdict(set)
        self._ip_counts: dict[str, int] = defaultdict(int)
        self._handshake_failure_limiter = SlidingWindowRateLimiter(
            max_keys=handshake_failure_max_keys
        )
        self._handshake_failure_blocked_until: dict[str, float] = {}
        self.total_evictions: int = 0
        self.total_disconnects: int = 0
        self.total_connections_accepted: int = 0
        self.total_frames_sent: int = 0

    def active_connection_count(self, match_id: str | None = None) -> int:
        if match_id is not None:
            room = self._rooms.get(match_id)
            return len(room) if room is not None else 0
        return sum(len(room) for room in self._rooms.values())

    def can_accept_ip(self, client_ip: str) -> bool:
        """Return whether `client_ip` is currently below the per-IP connection cap."""
        return self._ip_counts.get(client_ip, 0) < self.max_connections_per_ip

    def _try_reserve_ip(self, client_ip: str) -> bool:
        if self._ip_counts.get(client_ip, 0) >= self.max_connections_per_ip:
            return False
        self._ip_counts[client_ip] += 1
        return True

    def _release_ip(self, client_ip: str) -> None:
        if self._ip_counts.get(client_ip, 0) > 1:
            self._ip_counts[client_ip] -= 1
        else:
            self._ip_counts.pop(client_ip, None)

    def is_handshake_blocked(self, client_ip: str) -> bool:
        """Return True if `client_ip` is temporarily blocked after repeated bad handshakes."""
        blocked_until = self._handshake_failure_blocked_until.get(client_ip)
        if blocked_until is None:
            return False
        if time.monotonic() >= blocked_until:
            self._handshake_failure_blocked_until.pop(client_ip, None)
            return False
        return True

    def record_handshake_failure(
        self,
        client_ip: str,
        *,
        rate_limiter: SlidingWindowRateLimiter | None = None,
    ) -> bool:
        """Record a failed handshake attempt; return False once the IP becomes rate-limited."""
        limiter = rate_limiter or self._handshake_failure_limiter
        try:
            limiter.check(
                f"ws_handshake_fail:{client_ip}",
                limit=self.handshake_failure_limit,
                window_seconds=self.handshake_failure_window_seconds,
            )
            return True
        except AppError as exc:
            now = time.monotonic()
            retry_after_raw = exc.details.get("retry_after_seconds", 1) if exc.details else 1
            retry_after = max(1, int(retry_after_raw))
            if (
                len(self._handshake_failure_blocked_until) >= self._handshake_failure_max_keys
                and client_ip not in self._handshake_failure_blocked_until
            ):
                expired = [
                    ip
                    for ip, until in self._handshake_failure_blocked_until.items()
                    if now >= until
                ]
                for ip in expired:
                    del self._handshake_failure_blocked_until[ip]
                while (
                    len(self._handshake_failure_blocked_until) >= self._handshake_failure_max_keys
                ):
                    oldest_ip = next(iter(self._handshake_failure_blocked_until))
                    del self._handshake_failure_blocked_until[oldest_ip]
            self._handshake_failure_blocked_until[client_ip] = now + retry_after
            return False

    def get_metrics(self) -> dict[str, Any]:
        return {
            "active_connections": self.active_connection_count(),
            "connections_by_match": {mid: len(room) for mid, room in self._rooms.items()},
            "total_connections_accepted": self.total_connections_accepted,
            "total_evictions": self.total_evictions,
            "total_disconnects": self.total_disconnects,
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

    def _evict(
        self,
        conn: ClientConnection,
        *,
        code: int,
        reason: str,
        count_as_eviction: bool = True,
    ) -> None:
        if conn.evicted:
            return
        conn.evicted = True
        conn.eviction_code = code
        conn.eviction_reason = reason
        if count_as_eviction:
            self.total_evictions += 1
            logger.warning(
                "Evicting WebSocket client conn_id=%s match_id=%s code=%d reason=%s",
                conn.conn_id,
                conn.match_id,
                code,
                reason,
            )
        else:
            if not conn.counted_disconnect:
                conn.counted_disconnect = True
                self.total_disconnects += 1
            logger.debug(
                "WebSocket client disconnected conn_id=%s match_id=%s code=%d reason=%s",
                conn.conn_id,
                conn.match_id,
                code,
                reason,
            )
        conn.evicted_event.set()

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
            self._evict(
                conn,
                code=1001,
                reason="client_disconnected",
                count_as_eviction=False,
            )
        except asyncio.CancelledError:
            raise

    async def _heartbeat_loop(self, conn: ClientConnection) -> None:
        try:
            while not conn.evicted:
                await asyncio.sleep(self.heartbeat_interval_seconds)
                if conn.evicted:
                    return
                if conn.state != "LIVE":
                    continue
                idle = time.monotonic() - conn.last_send_at
                if idle >= self.heartbeat_interval_seconds:
                    try:
                        conn.send_queue.put_nowait(serialize_event(build_ping_event()))
                    except asyncio.QueueFull:
                        self._evict(conn, code=4008, reason="slow_consumer")
                        return
        except asyncio.CancelledError:
            raise

    async def _replay_and_go_live(
        self,
        conn: ClientConnection,
        *,
        since: int,
        latest_seq: int | None = None,
    ) -> bool:
        effective_since = since
        history_truncated = False
        if latest_seq is not None and since > latest_seq:
            # Clamp ahead-of-head cursors instead of silently dropping all future balls.
            effective_since = latest_seq
            history_truncated = True
            ok = await self._enqueue_replay(
                conn,
                serialize_event(
                    build_error_event(
                        "SINCE_AHEAD_OF_HEAD",
                        f"Cursor since={since} exceeds latest seq={latest_seq}; "
                        f"resuming from seq={latest_seq}",
                    )
                ),
            )
            if not ok:
                return False

        high_water_seq = effective_since
        conn.last_sent_seq = effective_since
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
                history_truncated = history_truncated or (
                    earliest_seq is not None and (effective_since + 1) < earliest_seq
                )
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

        # Step 4: Drain buffer in FIFO order (chunked when larger than send_queue) and
        # flip BUFFERING -> DRAINING -> LIVE atomically with zero awaits inside the switch.
        replay_complete_sent = False
        deadline = time.monotonic() + self.send_timeout_seconds
        while True:
            if conn.evicted:
                return False
            if len(conn.buffer) > self.max_buffer_size:
                self._evict(conn, code=4008, reason="replay_buffer_overflow")
                return False

            # Drop leading already-replayed balls before sizing outbound queue demand.
            while (
                conn.buffer
                and conn.buffer[0][0] is not None
                and conn.buffer[0][0] <= conn.last_sent_seq
            ):
                conn.buffer.popleft()

            extra_frame = 0 if replay_complete_sent else 1
            needed = extra_frame + len(conn.buffer)
            free = conn.send_queue.maxsize - conn.send_queue.qsize()

            if needed <= conn.send_queue.maxsize and free >= needed:
                # === ATOMIC SINGLE-LOOP-TURN SECTION (ZERO awaits) ===
                conn.state = "DRAINING"
                if not replay_complete_sent:
                    conn.send_queue.put_nowait(
                        serialize_event(
                            build_replay_complete_event(
                                replayed_through_seq=high_water_seq,
                                history_truncated=history_truncated,
                            )
                        )
                    )
                while conn.buffer:
                    event_seq, raw_json = conn.buffer.popleft()
                    if event_seq is not None:
                        if event_seq <= conn.last_sent_seq or event_seq <= high_water_seq:
                            continue
                        conn.last_sent_seq = event_seq
                        high_water_seq = event_seq
                    conn.send_queue.put_nowait(raw_json)
                conn.state = "LIVE"
                return True

            if needed > conn.send_queue.maxsize:
                # Emit replay_complete once before chunk-draining so interleaved non-ball
                # events stay strictly after replay_complete and preserve exact FIFO order.
                if not replay_complete_sent:
                    ok = await self._enqueue_replay(
                        conn,
                        serialize_event(
                            build_replay_complete_event(
                                replayed_through_seq=high_water_seq,
                                history_truncated=history_truncated,
                            )
                        ),
                    )
                    if not ok:
                        return False
                    replay_complete_sent = True

                chunk_limit = max(1, conn.send_queue.maxsize // 2)
                chunk: list[tuple[int | None, str]] = []
                while conn.buffer and len(chunk) < chunk_limit:
                    chunk.append(conn.buffer.popleft())
                for event_seq, raw_json in chunk:
                    if conn.evicted:
                        return False
                    if event_seq is not None:
                        if event_seq <= conn.last_sent_seq or event_seq <= high_water_seq:
                            continue
                        ok = await self._enqueue_replay(conn, raw_json)
                        if not ok:
                            return False
                        conn.last_sent_seq = event_seq
                        high_water_seq = event_seq
                    else:
                        ok = await self._enqueue_replay(conn, raw_json)
                        if not ok:
                            return False
                deadline = time.monotonic() + self.send_timeout_seconds
                continue

            if time.monotonic() >= deadline:
                self._evict(conn, code=4008, reason="slow_consumer")
                return False
            await asyncio.sleep(0.01)

    async def reject(self, websocket: WebSocket, *, code: int, error_code: str, msg: str) -> None:
        """Accept briefly to emit a structured error frame, then close with `code`."""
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
        latest_seq: int | None = None,
    ) -> None:
        """Accept, replay missed deliveries gap-free, and stream live events."""
        # Reserve the per-IP slot synchronously before any await to prevent TOCTOU bursts.
        if not self._try_reserve_ip(client_ip):
            await self.reject(
                websocket,
                code=4029,
                error_code="TOO_MANY_CONNECTIONS",
                msg="Per-IP WebSocket connection limit exceeded",
            )
            return

        conn: ClientConnection | None = None
        writer_task: asyncio.Task[None] | None = None
        heartbeat_task: asyncio.Task[None] | None = None
        reader_task: asyncio.Task[None] | None = None
        evict_task: asyncio.Task[bool] | None = None
        replay_task: asyncio.Task[bool] | None = None
        try:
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

            async def _reader() -> None:
                try:
                    while not conn.evicted:
                        raw_msg = await websocket.receive_text()
                        conn.last_recv_at = time.monotonic()
                        try:
                            parsed = json.loads(raw_msg)
                        except ValueError:
                            continue
                        if not isinstance(parsed, dict):
                            continue
                        msg_type = parsed.get("type")
                        if msg_type == "ping":
                            pong_payload = serialize_event(build_pong_event())
                            if conn.state == "LIVE":
                                try:
                                    conn.send_queue.put_nowait(pong_payload)
                                except asyncio.QueueFull:
                                    self._evict(conn, code=4008, reason="slow_consumer")
                                    return
                            else:
                                with contextlib.suppress(asyncio.QueueFull):
                                    conn.send_queue.put_nowait(pong_payload)
                        elif msg_type == "pong":
                            conn.last_recv_at = time.monotonic()
                except WebSocketDisconnect:
                    self._evict(
                        conn,
                        code=1000,
                        reason="client_disconnected",
                        count_as_eviction=False,
                    )
                except RuntimeError:
                    if conn.evicted:
                        return
                    raise

            writer_task = asyncio.create_task(
                self._writer_loop(conn), name=f"ws-writer-{conn.conn_id}"
            )
            heartbeat_task = asyncio.create_task(
                self._heartbeat_loop(conn), name=f"ws-hb-{conn.conn_id}"
            )
            reader_task = asyncio.create_task(_reader(), name=f"ws-reader-{conn.conn_id}")
            evict_task = asyncio.create_task(
                conn.evicted_event.wait(), name=f"ws-evict-{conn.conn_id}"
            )
            replay_task = asyncio.create_task(
                self._replay_and_go_live(conn, since=since, latest_seq=latest_seq),
                name=f"ws-replay-{conn.conn_id}",
            )

            done, _ = await asyncio.wait(
                {replay_task, reader_task, evict_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            caught_up = False
            if replay_task in done:
                if not replay_task.cancelled():
                    caught_up = replay_task.result()
            else:
                replay_task.cancel()
                await asyncio.gather(replay_task, return_exceptions=True)

            if reader_task in done and not reader_task.cancelled():
                exc = reader_task.exception()
                if exc is not None:
                    raise exc

            if caught_up and not conn.evicted:
                done_live, _ = await asyncio.wait(
                    {reader_task, evict_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if reader_task in done_live and not reader_task.cancelled():
                    exc = reader_task.exception()
                    if exc is not None:
                        raise exc

            if conn.evicted and conn.eviction_code >= 4000:
                with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                    await websocket.close(code=conn.eviction_code, reason=conn.eviction_reason)
        except WebSocketDisconnect:
            if conn is not None:
                self._evict(
                    conn,
                    code=1000,
                    reason="client_disconnected",
                    count_as_eviction=False,
                )
        except Exception:
            conn_id = conn.conn_id if conn is not None else "pre-accept"
            logger.exception(
                "Unexpected WebSocket error conn_id=%s match_id=%s",
                conn_id,
                match_id,
            )
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                await websocket.close(code=1011, reason="internal_error")
        finally:
            if conn is not None:
                conn.evicted = True
                self._unregister(conn)
            self._release_ip(client_ip)
            tasks = [
                t
                for t in (replay_task, writer_task, heartbeat_task, reader_task, evict_task)
                if t is not None
            ]
            for bg_task in tasks:
                if not bg_task.done():
                    bg_task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
