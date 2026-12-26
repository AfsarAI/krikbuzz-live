"""Bounded asynchronous background worker for non-blocking M6 commentary and G2 summaries."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass

from app.ai.grounding import DeliveryFact
from app.ai.provider import LLMOrchestrator
from app.ai.service import (
    generate_and_persist_commentary,
    generate_and_persist_innings_summary,
)
from app.core.database import DatabaseManager
from app.matches.models import Delivery
from app.matches.scoring import format_overs
from app.realtime.broker import EventBroker

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _CommentaryJob:
    fact: DeliveryFact
    allow_llm: bool


@dataclass(frozen=True, slots=True)
class _SummaryJob:
    match_id: str
    innings_id: uuid.UUID


class AIWorker:
    """Single-loop bounded `asyncio.Queue` consumer decoupled from the live scoring path.

    Invariants:
    - `enqueue_commentary()` and `enqueue_innings_summary()` never block or await I/O.
    - Deduplicates in-flight jobs by `(kind, key)` so retries never duplicate LLM work.
    - Drops cleanly when queue is full (never grows memory unboundedly).
    - Publishes `commentary` / `innings_summary` strictly after DB commit succeeds.
    """

    def __init__(
        self,
        *,
        db: DatabaseManager,
        broker: EventBroker,
        orchestrator: LLMOrchestrator,
        max_queue_size: int = 200,
        commentary_timeout_seconds: float = 4.0,
        summary_timeout_seconds: float = 6.0,
    ) -> None:
        self._db = db
        self._broker = broker
        self._orchestrator = orchestrator
        self._queue: asyncio.Queue[_CommentaryJob | _SummaryJob] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self._enqueued_keys: set[tuple[str, str]] = set()
        self._commentary_timeout = commentary_timeout_seconds
        self._summary_timeout = summary_timeout_seconds
        self._task: asyncio.Task[None] | None = None
        self.processed_count = 0
        self.dropped_count = 0
        self.error_count = 0

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="ai-commentary-worker")

    async def shutdown(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None
        self._enqueued_keys.clear()
        await self._orchestrator.aclose()

    def enqueue_commentary(
        self,
        delivery: Delivery,
        *,
        target_runs: int | None = None,
        allow_llm: bool = True,
    ) -> bool:
        """Schedule async commentary for a committed delivery without blocking."""
        dedupe_key = ("commentary", f"{delivery.match_id}:{delivery.seq}")
        if dedupe_key in self._enqueued_keys:
            return False
        fact = DeliveryFact(
            match_id=delivery.match_id,
            cycle=delivery.cycle_number,
            innings=delivery.innings_number,
            seq=delivery.seq,
            over_number=delivery.over_number,
            delivery_in_over=delivery.delivery_in_over,
            overs_display=format_overs(delivery.cumulative_legal_balls),
            batter=delivery.batter,
            non_striker=delivery.non_striker,
            bowler=delivery.bowler,
            batter_runs=delivery.batter_runs,
            extra_runs=delivery.extra_runs,
            extras_type=delivery.extras_type,
            total_runs=delivery.total_runs,
            is_legal=delivery.is_legal,
            is_wicket=delivery.is_wicket,
            wicket_type=delivery.wicket_type,
            dismissed_batter=delivery.dismissed_batter,
            fielder=delivery.fielder,
            cumulative_runs=delivery.cumulative_runs,
            cumulative_wickets=delivery.cumulative_wickets,
            cumulative_legal_balls=delivery.cumulative_legal_balls,
            target_runs=target_runs,
        )
        try:
            self._queue.put_nowait(_CommentaryJob(fact=fact, allow_llm=allow_llm))
            self._enqueued_keys.add(dedupe_key)
            return True
        except asyncio.QueueFull:
            self.dropped_count += 1
            logger.warning(
                "AI queue full; dropping commentary job (match_id=%s, seq=%s, dropped=%s)",
                delivery.match_id,
                delivery.seq,
                self.dropped_count,
            )
            return False

    def enqueue_innings_summary(self, *, match_id: str, innings_id: uuid.UUID) -> bool:
        """Schedule idempotent G2 innings recap generation without blocking."""
        dedupe_key = ("summary", str(innings_id))
        if dedupe_key in self._enqueued_keys:
            return False
        try:
            self._queue.put_nowait(_SummaryJob(match_id=match_id, innings_id=innings_id))
            self._enqueued_keys.add(dedupe_key)
            return True
        except asyncio.QueueFull:
            self.dropped_count += 1
            logger.warning(
                "AI queue full; dropping summary job (match_id=%s, innings_id=%s)",
                match_id,
                innings_id,
            )
            return False

    async def process_one(self, job: _CommentaryJob | _SummaryJob) -> None:
        if isinstance(job, _CommentaryJob):
            event = await generate_and_persist_commentary(
                self._db,
                self._orchestrator,
                job.fact,
                allow_llm=job.allow_llm,
                timeout_seconds=self._commentary_timeout,
            )
            if event is not None:
                self._broker.publish(job.fact.match_id, event)
            return

        event = await generate_and_persist_innings_summary(
            self._db,
            self._orchestrator,
            match_id=job.match_id,
            innings_id=job.innings_id,
            timeout_seconds=self._summary_timeout,
        )
        if event is not None:
            self._broker.publish(job.match_id, event)

    async def _run(self) -> None:
        try:
            while True:
                job = await self._queue.get()
                key = (
                    ("commentary", f"{job.fact.match_id}:{job.fact.seq}")
                    if isinstance(job, _CommentaryJob)
                    else ("summary", str(job.innings_id))
                )
                try:
                    await self.process_one(job)
                    self.processed_count += 1
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.error_count += 1
                    logger.warning(
                        "AI worker job failed (%s: %s)",
                        key[0],
                        exc.__class__.__name__,
                    )
                finally:
                    self._enqueued_keys.discard(key)
                    self._queue.task_done()
        except asyncio.CancelledError:
            raise
