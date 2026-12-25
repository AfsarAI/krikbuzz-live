"""Unit tests for the realistic T10 delivery generator and play-state reconstructor."""

from __future__ import annotations

import random

from app.matches.models import Delivery
from app.matches.scoring import InningsState, apply_delivery
from app.simulator.generator import generate_next_delivery, reconstruct_play_state
from app.simulator.roster import AUS_XI, IND_XI


def test_seeded_generator_produces_valid_cricket_deliveries_and_rotates_bowlers() -> None:
    rng = random.Random(20261225)
    state = InningsState(innings_number=1, overs_per_innings=10)
    history: list[Delivery] = []
    seen_extras: set[str] = set()
    seen_wickets = 0
    bowlers_by_over: dict[int, set[str]] = {}

    for seq in range(1, 200):
        if state.is_completed:
            break
        play_state = reconstruct_play_state(
            history,
            IND_XI,
            AUS_XI,
            innings_number=1,
            overs_per_innings=10,
            target_runs=None,
        )
        cmd = generate_next_delivery(play_state, AUS_XI, rng=rng)
        computed = apply_delivery(state, cmd, seq=seq)
        seen_extras.add(computed.extras_type)
        if computed.is_wicket:
            seen_wickets += 1
        bowlers_by_over.setdefault(computed.over_number, set()).add(computed.bowler)

        history.append(
            Delivery(
                match_id="demo",
                innings_id=None,  # type: ignore[arg-type]
                cycle_number=1,
                innings_number=1,
                seq=computed.seq,
                over_number=computed.over_number,
                delivery_in_over=computed.delivery_in_over,
                legal_ball_number=computed.legal_ball_number,
                batter=computed.batter,
                non_striker=computed.non_striker,
                bowler=computed.bowler,
                batter_runs=computed.batter_runs,
                extra_runs=computed.extra_runs,
                extras_type=computed.extras_type,
                total_runs=computed.total_runs,
                is_legal=computed.is_legal,
                is_wicket=computed.is_wicket,
                wicket_type=computed.wicket_type,
                dismissed_batter=computed.dismissed_batter,
                fielder=computed.fielder,
                cumulative_runs=computed.cumulative_runs,
                cumulative_wickets=computed.cumulative_wickets,
                cumulative_legal_balls=computed.cumulative_legal_balls,
            )
        )
        state = InningsState(
            innings_number=1,
            overs_per_innings=10,
            total_runs=computed.cumulative_runs,
            wickets=computed.cumulative_wickets,
            legal_balls=computed.cumulative_legal_balls,
            last_delivery_in_current_over=0
            if computed.over_completed
            else computed.delivery_in_over,
            is_completed=computed.innings_completed,
        )

    assert state.is_completed is True
    assert {"none", "wide", "no_ball"}.issubset(seen_extras)
    assert seen_wickets >= 1
    # Every over bowled by a single bowler and consecutive overs change bowler.
    ordered_overs = sorted(bowlers_by_over)
    assert len(ordered_overs) >= 2
    for ov in ordered_overs:
        assert len(bowlers_by_over[ov]) == 1
    for prev_ov, curr_ov in zip(ordered_overs, ordered_overs[1:], strict=False):
        assert next(iter(bowlers_by_over[prev_ov])) != next(iter(bowlers_by_over[curr_ov]))
