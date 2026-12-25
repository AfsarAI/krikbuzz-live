"""EventBroker abstraction with default single-instance InMemoryBroker."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any, Protocol

from app.realtime.events import serialize_event

EventCallback = Callable[[int | None, str], None]


class EventBroker(Protocol):
    """Decouples event producers (simulator/routes) from WebSocket delivery fan-out.

    Keeping this protocol narrow lets G1 swap in a Redis Pub/Sub broker later
    without changing the scoring engine, simulator, or WebSocket replay protocol.
    """

    def subscribe(self, match_id: str, callback: EventCallback) -> None: ...

    def unsubscribe(self, match_id: str, callback: EventCallback) -> None: ...

    def publish(self, match_id: str, event: dict[str, Any]) -> int: ...


class InMemoryBroker:
    """Synchronous zero-allocation-per-client pub/sub broker for single-worker deployments.

    Serializes each event to JSON exactly once before invoking callbacks, keeping
    CPU overhead flat as subscriber counts grow.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, set[EventCallback]] = defaultdict(set)
        self.total_published: int = 0

    def subscribe(self, match_id: str, callback: EventCallback) -> None:
        self._subscribers[match_id].add(callback)

    def unsubscribe(self, match_id: str, callback: EventCallback) -> None:
        callbacks = self._subscribers.get(match_id)
        if callbacks is None:
            return
        callbacks.discard(callback)
        if not callbacks:
            del self._subscribers[match_id]

    def publish(self, match_id: str, event: dict[str, Any]) -> int:
        callbacks = self._subscribers.get(match_id)
        raw = serialize_event(event)
        self.total_published += 1
        if not callbacks:
            return 0
        seq_value = event.get("seq") if event.get("type") == "ball" else None
        event_seq = int(seq_value) if isinstance(seq_value, int) else None
        # Snapshot set so callbacks may safely unsubscribe on slow-client eviction.
        for callback in tuple(callbacks):
            callback(event_seq, raw)
        return len(callbacks)
