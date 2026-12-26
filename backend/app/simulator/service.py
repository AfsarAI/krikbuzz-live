"""Resilient background cricket simulator with advisory-lock leadership and post-commit publish."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import DatabaseManager
from app.core.exceptions import AppError
from app.matches.models import Match
from app.matches.scoring import (
    DeliveryInput,
    InningsState,
    ScoringValidationError,
    validate_delivery_input,
)
from app.matches.service import (
    _build_ball_response,
    load_active_innings_context,
    record_delivery,
    reset_match_cycle,
    set_simulator_state,
    start_second_innings,
)
from app.realtime.broker import EventBroker
from app.realtime.events import (
    build_ball_event,
    build_cycle_started_event,
    build_prediction_scored_event,
)
from app.simulator.generator import (
    InningsPlayState,
    generate_next_delivery,
    reconstruct_play_state,
)
from app.simulator.lock import SimulatorLeaderLock
from app.simulator.roster import get_squad_for_team
from app.simulator.schemas import SimulatedOutcomeInput, SimulateResponse

if TYPE_CHECKING:
    from app.ai.worker import AIWorker

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SimulatorRuntimeStatus:
    """Observable runtime state of a managed match simulator loop."""

    running_task: bool = False
    is_leader: bool = False
    consecutive_errors: int = 0
    last_error: str | None = None
    last_step_seq: int | None = None


class SimulatorManager:
    """Owns background simulation loops (max 1 task per match) and admin actions.

    Every delivery is persisted and committed to PostgreSQL BEFORE any event is
    published to the `EventBroker`.
    """

    def __init__(
        self,
        *,
        db: DatabaseManager,
        broker: EventBroker,
        managed_match_id: str = "demo",
        leader_retry_seconds: float = 5.0,
        rng: random.Random | None = None,
        ai_worker: AIWorker | None = None,
        ai_commentary_enabled: bool = True,
        has_viewers: Callable[[str], bool] | None = None,
    ) -> None:
        self._db = db
        self._broker = broker
        self.managed_match_id = managed_match_id
        self.leader_retry_seconds = leader_retry_seconds
        self._rng = rng
        self._ai_worker = ai_worker
        self._ai_commentary_enabled = ai_commentary_enabled
        self._has_viewers = has_viewers
        self._stop_event = asyncio.Event()
        self._wake_events: dict[str, asyncio.Event] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._status: dict[str, SimulatorRuntimeStatus] = {}
        self._step_locks: dict[str, asyncio.Lock] = {}
        self._step_lock_refs: dict[str, int] = {}
        self._started = False

    @asynccontextmanager
    async def _acquire_step_lock(self, match_id: str) -> AsyncIterator[None]:
        lock = self._step_locks.get(match_id)
        if lock is None:
            lock = asyncio.Lock()
            self._step_locks[match_id] = lock
            self._step_lock_refs[match_id] = 1
        else:
            self._step_lock_refs[match_id] = self._step_lock_refs.get(match_id, 0) + 1
        try:
            async with lock:
                yield
        finally:
            remaining = self._step_lock_refs.get(match_id, 1) - 1
            if remaining <= 0:
                self._step_lock_refs.pop(match_id, None)
                if self._step_locks.get(match_id) is lock:
                    self._step_locks.pop(match_id, None)
            else:
                self._step_lock_refs[match_id] = remaining

    def _get_wake_event(self, match_id: str) -> asyncio.Event:
        ev = self._wake_events.get(match_id)
        if ev is None:
            ev = asyncio.Event()
            self._wake_events[match_id] = ev
        return ev

    def get_health_status(self) -> tuple[str, str]:
        """Return `(ModuleCheck.status, detail)` for `/api/health/ready`."""
        if not self._started:
            return "not_configured", "disabled"
        st = self._status.get(self.managed_match_id)
        if st is None or not st.running_task:
            return "error", "stopped"
        if st.consecutive_errors >= 5:
            return "error", "degraded"
        return "ok", "leader" if st.is_leader else "standby"

    def start(self, match_id: str | None = None) -> None:
        """Start at most one background loop task for `match_id`."""
        target = match_id or self.managed_match_id
        existing = self._tasks.get(target)
        if existing is not None and not existing.done():
            return
        self._stop_event.clear()
        self._started = True
        self._status[target] = SimulatorRuntimeStatus(running_task=True)
        task = asyncio.create_task(self._run_loop(target), name=f"simulator-{target}")
        self._tasks[target] = task
        logger.info("Started simulator background loop for match_id=%s", target)

    async def shutdown(self) -> None:
        """Cancel all simulator tasks gracefully and await advisory lock release."""
        self._stop_event.set()
        for ev in self._wake_events.values():
            ev.set()
        tasks = list(self._tasks.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        for st in self._status.values():
            st.running_task = False
            st.is_leader = False
        self._started = False
        logger.info("Simulator shutdown complete.")

    async def _sleep_interruptible(self, match_id: str, seconds: float) -> None:
        wake = self._get_wake_event(match_id)
        wake.clear()
        stop_task = asyncio.create_task(self._stop_event.wait())
        wake_task = asyncio.create_task(wake.wait())
        try:
            done, pending = await asyncio.wait(
                {stop_task, wake_task},
                timeout=max(0.05, seconds),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        except asyncio.CancelledError:
            for task in (stop_task, wake_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stop_task, wake_task, return_exceptions=True)
            raise

    async def _run_loop(self, match_id: str) -> None:
        st = self._status.setdefault(match_id, SimulatorRuntimeStatus())
        st.running_task = True
        leader_lock = SimulatorLeaderLock(self._db, match_id)
        try:
            while not self._stop_event.is_set():
                if not leader_lock.is_held:
                    try:
                        acquired = await leader_lock.try_acquire()
                    except (SQLAlchemyError, OSError) as exc:
                        st.consecutive_errors += 1
                        st.last_error = exc.__class__.__name__
                        logger.warning(
                            "Advisory lock acquisition failed for match_id=%s: %s",
                            match_id,
                            exc.__class__.__name__,
                        )
                        await self._sleep_interruptible(
                            match_id,
                            min(10.0, self.leader_retry_seconds),
                        )
                        continue
                    if not acquired:
                        st.is_leader = False
                        await self._sleep_interruptible(match_id, self.leader_retry_seconds)
                        continue
                    st.is_leader = True

                # Verify lock connection health before performing work.
                if not await leader_lock.verify_alive():
                    st.is_leader = False
                    await self._sleep_interruptible(match_id, self.leader_retry_seconds)
                    continue

                interval_ms = 3000
                try:
                    async with self._db.session_factory() as session:
                        match = await session.scalar(select(Match).where(Match.id == match_id))
                    if match is None:
                        await self._sleep_interruptible(match_id, self.leader_retry_seconds)
                        continue
                    interval_ms = match.simulator_interval_ms
                    if match.simulator_enabled:
                        result = await self.step_once(match_id)
                        if result.ball is not None:
                            st.last_step_seq = result.ball.seq
                    st.consecutive_errors = 0
                    st.last_error = None
                except asyncio.CancelledError:
                    raise
                except (SQLAlchemyError, OSError) as exc:
                    st.consecutive_errors += 1
                    st.last_error = exc.__class__.__name__
                    backoff = min(10.0, 0.5 * (2 ** min(st.consecutive_errors, 4)))
                    logger.warning(
                        "Transient simulator error for match_id=%s (%s); retrying in %.1fs",
                        match_id,
                        exc.__class__.__name__,
                        backoff,
                    )
                    await leader_lock.release()
                    st.is_leader = False
                    await self._sleep_interruptible(match_id, backoff)
                    continue
                except AppError as exc:
                    if exc.code == "MATCH_COMPLETED":
                        await self._sleep_interruptible(match_id, self.leader_retry_seconds)
                        continue
                    st.consecutive_errors += 1
                    st.last_error = exc.code
                    logger.warning(
                        "Simulator domain error for match_id=%s code=%s msg=%s",
                        match_id,
                        exc.code,
                        exc.message,
                    )
                    await self._sleep_interruptible(match_id, interval_ms / 1000.0)
                    continue

                await self._sleep_interruptible(match_id, interval_ms / 1000.0)
        except asyncio.CancelledError:
            raise
        finally:
            await leader_lock.release()
            st.is_leader = False
            st.running_task = False

    @staticmethod
    def _build_delivery_input_from_outcome(
        outcome: SimulatedOutcomeInput,
        play_state: InningsPlayState,
    ) -> DeliveryInput:
        dismissed = outcome.dismissed_batter
        if outcome.is_wicket and dismissed is None:
            dismissed = outcome.batter or play_state.striker
        return DeliveryInput(
            batter=outcome.batter or play_state.striker,
            non_striker=outcome.non_striker or play_state.non_striker,
            bowler=outcome.bowler or play_state.bowler,
            batter_runs=outcome.batter_runs,
            extra_runs=outcome.extra_runs,
            extras_type=outcome.extras_type,
            is_wicket=outcome.is_wicket,
            wicket_type=outcome.wicket_type,
            dismissed_batter=dismissed,
            fielder=outcome.fielder,
            incoming_batter=outcome.incoming_batter or play_state.incoming_batter,
        )

    def _validate_outcome_for_fresh_innings(
        self,
        outcome: SimulatedOutcomeInput,
        *,
        match: Match,
        innings_number: int,
        batting_team: str,
        bowling_team: str,
        target_runs: int | None,
    ) -> None:
        batting_squad = get_squad_for_team(batting_team, fallback_prefix="Bat")
        bowling_squad = get_squad_for_team(bowling_team, fallback_prefix="Bowl")
        play_state = reconstruct_play_state(
            [],
            batting_squad,
            bowling_squad,
            innings_number=innings_number,
            overs_per_innings=match.overs_per_innings,
            target_runs=target_runs,
        )
        candidate = self._build_delivery_input_from_outcome(outcome, play_state)
        fresh_state = InningsState(
            innings_number=innings_number,
            overs_per_innings=match.overs_per_innings,
            target_runs=target_runs,
        )
        try:
            validate_delivery_input(candidate, fresh_state)
        except ScoringValidationError as exc:
            raise AppError(
                code="INVALID_DELIVERY",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

    async def step_once(
        self,
        match_id: str,
        *,
        outcome: SimulatedOutcomeInput | None = None,
    ) -> SimulateResponse:
        """Advance the match by exactly one delivery and publish strictly post-commit."""
        async with self._acquire_step_lock(match_id):
            for attempt in range(2):
                try:
                    async with self._db.session_factory() as session:
                        match, innings, deliveries = await load_active_innings_context(
                            session,
                            match_id,
                            for_update=True,
                        )
                        if match is None:
                            raise AppError(
                                code="MATCH_NOT_FOUND",
                                message=f"Match '{match_id}' was not found",
                                status_code=status.HTTP_404_NOT_FOUND,
                            )

                        if match.status == "innings_break":
                            if innings is not None and outcome is not None:
                                self._validate_outcome_for_fresh_innings(
                                    outcome,
                                    match=match,
                                    innings_number=2,
                                    batting_team=innings.bowling_team,
                                    bowling_team=innings.batting_team,
                                    target_runs=innings.total_runs + 1,
                                )
                            await start_second_innings(session, match_id)
                            match, innings, deliveries = await load_active_innings_context(
                                session,
                                match_id,
                                for_update=True,
                            )
                        elif match.status == "completed":
                            if not match.is_demo:
                                raise AppError(
                                    code="MATCH_COMPLETED",
                                    message=f"Match '{match_id}' is already completed",
                                    status_code=status.HTTP_409_CONFLICT,
                                )
                            if outcome is not None:
                                next_cycle = match.current_cycle + 1
                                if next_cycle % 2 == 1:
                                    next_bat, next_bowl = match.team_a, match.team_b
                                else:
                                    next_bat, next_bowl = match.team_b, match.team_a
                                self._validate_outcome_for_fresh_innings(
                                    outcome,
                                    match=match,
                                    innings_number=1,
                                    batting_team=next_bat,
                                    bowling_team=next_bowl,
                                    target_runs=None,
                                )
                            match, _new_innings = await reset_match_cycle(session, match_id)
                            # Publish immediately after reset_match_cycle() commits so a
                            # follow-up delivery failure cannot drop the cycle_started event.
                            self._broker.publish(
                                match_id,
                                build_cycle_started_event(
                                    match_id=match.id,
                                    cycle=match.current_cycle,
                                    innings=match.current_innings_number,
                                    seq=match.current_seq,
                                ),
                            )
                            match, innings, deliveries = await load_active_innings_context(
                                session,
                                match_id,
                                for_update=True,
                            )

                        if match is None or innings is None:
                            raise AppError(
                                code="INNINGS_NOT_FOUND",
                                message=f"No active innings found for match '{match_id}'",
                                status_code=status.HTTP_409_CONFLICT,
                            )

                        batting_squad = get_squad_for_team(
                            innings.batting_team, fallback_prefix="Bat"
                        )
                        bowling_squad = get_squad_for_team(
                            innings.bowling_team, fallback_prefix="Bowl"
                        )
                        play_state = reconstruct_play_state(
                            deliveries,
                            batting_squad,
                            bowling_squad,
                            innings_number=innings.innings_number,
                            overs_per_innings=match.overs_per_innings,
                            target_runs=innings.target_runs,
                        )

                        if outcome is not None:
                            delivery_input = self._build_delivery_input_from_outcome(
                                outcome, play_state
                            )
                        else:
                            delivery_input = generate_next_delivery(
                                play_state,
                                bowling_squad,
                                rng=self._rng,
                            )

                        target_runs = innings.target_runs
                        overs_per_innings = match.overs_per_innings
                        recorded = await record_delivery(
                            session,
                            match_id,
                            delivery_input,
                            expected_cycle=innings.cycle_number,
                            expected_innings=innings.innings_number,
                        )

                        updated_match = await session.scalar(
                            select(Match).where(Match.id == match_id)
                        )
                        assert updated_match is not None
                except AppError as exc:
                    if exc.code == "STALE_MATCH_CONTEXT" and attempt == 0:
                        logger.info(
                            "Retrying simulator step for match_id=%s after stale context",
                            match_id,
                        )
                        continue
                    raise

                # === Publish ball strictly AFTER PostgreSQL commit succeeded ===
                ws_event = build_ball_event(
                    recorded.delivery,
                    target_runs=target_runs,
                    overs_per_innings=overs_per_innings,
                    replayed=False,
                )
                self._broker.publish(match_id, ws_event)
                if recorded.prediction_settlement is not None:
                    settled = recorded.prediction_settlement
                    self._broker.publish(
                        match_id,
                        build_prediction_scored_event(
                            match_id=settled.match_id,
                            cycle=settled.cycle,
                            innings=settled.innings,
                            over=settled.over,
                            actual_runs=settled.actual_runs,
                            winning_bucket=settled.winning_bucket,
                            settlement_reason=settled.settlement_reason,
                            predictions_scored=settled.predictions_scored,
                            settled_at_seq=settled.settled_at_seq,
                            settled_at=settled.settled_at,
                        ),
                    )
                if self._ai_worker is not None and self._ai_commentary_enabled:
                    allow_llm = (
                        self._has_viewers(match_id) if self._has_viewers is not None else True
                    )
                    self._ai_worker.enqueue_commentary(
                        recorded.delivery,
                        target_runs=target_runs,
                        allow_llm=allow_llm,
                    )
                    if recorded.computed.innings_completed:
                        self._ai_worker.enqueue_innings_summary(
                            match_id=match_id,
                            innings_id=recorded.delivery.innings_id,
                        )

                return SimulateResponse(
                    match_id=updated_match.id,
                    action="step",
                    simulator_enabled=updated_match.simulator_enabled,
                    simulator_interval_ms=updated_match.simulator_interval_ms,
                    status=updated_match.status,
                    cycle=updated_match.current_cycle,
                    innings=updated_match.current_innings_number,
                    current_seq=updated_match.current_seq,
                    ball=_build_ball_response(recorded.delivery),
                )

            raise AppError(
                code="STALE_MATCH_CONTEXT",
                message=f"Match '{match_id}' changed concurrently; please retry",
                status_code=status.HTTP_409_CONFLICT,
            )

    async def execute_action(
        self,
        match_id: str,
        *,
        action: str,
        interval_ms: int | None = None,
        outcome: SimulatedOutcomeInput | None = None,
    ) -> SimulateResponse:
        """Dispatch admin simulator control operations.

        Supports `start`, `pause`, `resume`, `step`, `speed`/`set_interval`, and `reset`.
        """
        if action == "step":
            return await self.step_once(match_id, outcome=outcome)

        if action in ("reset", "reset_cycle"):
            async with (
                self._acquire_step_lock(match_id),
                self._db.session_factory() as session,
            ):
                existing = await session.scalar(select(Match).where(Match.id == match_id))
                if existing is None:
                    raise AppError(
                        code="MATCH_NOT_FOUND",
                        message=f"Match '{match_id}' was not found",
                        status_code=status.HTTP_404_NOT_FOUND,
                    )
                if not existing.is_demo:
                    raise AppError(
                        code="RESET_NOT_ALLOWED",
                        message="Cycle reset is only permitted on demo matches",
                        status_code=status.HTTP_409_CONFLICT,
                    )
                match, _new_innings = await reset_match_cycle(session, match_id)
                self._broker.publish(
                    match_id,
                    build_cycle_started_event(
                        match_id=match.id,
                        cycle=match.current_cycle,
                        innings=match.current_innings_number,
                        seq=match.current_seq,
                    ),
                )
                self._get_wake_event(match_id).set()
                return SimulateResponse(
                    match_id=match.id,
                    action=action,
                    simulator_enabled=match.simulator_enabled,
                    simulator_interval_ms=match.simulator_interval_ms,
                    status=match.status,
                    cycle=match.current_cycle,
                    innings=match.current_innings_number,
                    current_seq=match.current_seq,
                )

        async with self._db.session_factory() as session:
            if action in ("start", "resume"):
                match = await set_simulator_state(session, match_id, enabled=True)
                self._get_wake_event(match_id).set()
                return SimulateResponse(
                    match_id=match.id,
                    action=action,
                    simulator_enabled=match.simulator_enabled,
                    simulator_interval_ms=match.simulator_interval_ms,
                    status=match.status,
                    cycle=match.current_cycle,
                    innings=match.current_innings_number,
                    current_seq=match.current_seq,
                )

            if action == "pause":
                match = await set_simulator_state(session, match_id, enabled=False)
                self._get_wake_event(match_id).set()
                return SimulateResponse(
                    match_id=match.id,
                    action=action,
                    simulator_enabled=match.simulator_enabled,
                    simulator_interval_ms=match.simulator_interval_ms,
                    status=match.status,
                    cycle=match.current_cycle,
                    innings=match.current_innings_number,
                    current_seq=match.current_seq,
                )

            if action in ("speed", "set_interval"):
                match = await set_simulator_state(session, match_id, interval_ms=interval_ms)
                self._get_wake_event(match_id).set()
                return SimulateResponse(
                    match_id=match.id,
                    action=action,
                    simulator_enabled=match.simulator_enabled,
                    simulator_interval_ms=match.simulator_interval_ms,
                    status=match.status,
                    cycle=match.current_cycle,
                    innings=match.current_innings_number,
                    current_seq=match.current_seq,
                )

        raise AppError(
            code="INVALID_ACTION",
            message=f"Unsupported simulator action '{action}'",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
