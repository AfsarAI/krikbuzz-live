"""Realistic T10 cricket delivery generator using the pure scoring engine for transitions."""

from __future__ import annotations

import random
from dataclasses import dataclass

from app.matches.models import Delivery
from app.matches.scoring import (
    BALLS_PER_OVER,
    DeliveryInput,
    ExtrasType,
    InningsState,
    WicketType,
    apply_delivery,
)
from app.simulator.roster import TeamSquad


@dataclass(frozen=True, slots=True)
class InningsPlayState:
    """Reconstructed on-field batting pair, bowler, and next available batter."""

    striker: str
    non_striker: str
    bowler: str
    incoming_batter: str | None
    remaining_batters: tuple[str, ...]
    over_number: int


def _pick_next_batter(squad: TeamSquad, excluded: set[str]) -> str | None:
    for player in squad.batters:
        if player not in excluded:
            return player
    return None


def _pick_bowler(squad: TeamSquad, *, over_index: int, previous_bowler: str | None) -> str:
    idx = over_index % len(squad.bowlers)
    candidate = squad.bowlers[idx]
    if previous_bowler is not None and candidate == previous_bowler and len(squad.bowlers) > 1:
        candidate = squad.bowlers[(idx + 1) % len(squad.bowlers)]
    return candidate


def reconstruct_play_state(
    deliveries: list[Delivery],
    batting_squad: TeamSquad,
    bowling_squad: TeamSquad,
    *,
    innings_number: int,
    overs_per_innings: int,
    target_runs: int | None,
) -> InningsPlayState:
    """Derive exact striker, non-striker, bowler, and next batter from persisted deliveries.

    Uses the pure `apply_delivery` function so strike rotation and dismissal
    transitions stay 100% consistent with M2 scoring rules across restarts.
    """
    if not deliveries:
        striker = batting_squad.batters[0]
        non_striker = batting_squad.batters[1]
        remaining = batting_squad.batters[2:]
        bowler = _pick_bowler(bowling_squad, over_index=0, previous_bowler=None)
        return InningsPlayState(
            striker=striker,
            non_striker=non_striker,
            bowler=bowler,
            incoming_batter=remaining[0] if remaining else None,
            remaining_batters=remaining,
            over_number=1,
        )

    seen_batters: set[str] = set()
    state = InningsState(
        innings_number=innings_number,
        overs_per_innings=overs_per_innings,
        target_runs=target_runs,
    )
    next_striker = deliveries[0].batter
    next_non_striker = deliveries[0].non_striker
    last_bowler = deliveries[0].bowler
    over_just_completed = False

    for idx, row in enumerate(deliveries):
        seen_batters.add(row.batter)
        seen_batters.add(row.non_striker)

        # Look ahead for the actual incoming batter stored on the following row when replaying.
        incoming: str | None = None
        if row.is_wicket:
            if idx + 1 < len(deliveries):
                nxt = deliveries[idx + 1]
                for name in (nxt.batter, nxt.non_striker):
                    if name not in seen_batters:
                        incoming = name
                        break
            if incoming is None:
                incoming = _pick_next_batter(batting_squad, seen_batters)

        cmd = DeliveryInput(
            batter=row.batter,
            non_striker=row.non_striker,
            bowler=row.bowler,
            batter_runs=row.batter_runs,
            extra_runs=row.extra_runs,
            extras_type=row.extras_type,  # type: ignore[arg-type]
            is_wicket=row.is_wicket,
            wicket_type=row.wicket_type,  # type: ignore[arg-type]
            dismissed_batter=row.dismissed_batter,
            fielder=row.fielder,
            incoming_batter=incoming,
        )
        computed = apply_delivery(state, cmd, seq=row.seq)
        state = InningsState(
            innings_number=innings_number,
            overs_per_innings=overs_per_innings,
            total_runs=computed.cumulative_runs,
            wickets=computed.cumulative_wickets,
            legal_balls=computed.cumulative_legal_balls,
            last_delivery_in_current_over=0
            if computed.over_completed
            else computed.delivery_in_over,
            target_runs=target_runs,
            is_completed=computed.innings_completed,
        )
        next_striker = computed.next_striker or row.batter
        next_non_striker = computed.next_non_striker or row.non_striker
        last_bowler = row.bowler
        over_just_completed = computed.over_completed
        if incoming is not None:
            seen_batters.add(incoming)

    over_index = state.legal_balls // BALLS_PER_OVER
    active_bowler = (
        _pick_bowler(bowling_squad, over_index=over_index, previous_bowler=last_bowler)
        if over_just_completed
        else last_bowler
    )
    excluded = seen_batters | {next_striker, next_non_striker}
    remaining = tuple(p for p in batting_squad.batters if p not in excluded)
    # Fallback guard if historical custom deliveries had missing incoming names.
    if next_striker == next_non_striker and remaining:
        next_non_striker = remaining[0]
        remaining = remaining[1:]

    return InningsPlayState(
        striker=next_striker,
        non_striker=next_non_striker,
        bowler=active_bowler,
        incoming_batter=remaining[0] if remaining else None,
        remaining_batters=remaining,
        over_number=over_index + 1,
    )


def generate_next_delivery(
    play_state: InningsPlayState,
    bowling_squad: TeamSquad,
    *,
    rng: random.Random | None = None,
) -> DeliveryInput:
    """Sample a realistic T10 delivery obeying cricket legality and dismissal rules."""
    r = rng or random
    roll = r.random()

    batter_runs = 0
    extra_runs = 0
    extras_type: ExtrasType = "none"
    is_wicket = False
    wicket_type: WicketType | None = None
    dismissed_batter: str | None = None
    fielder: str | None = None
    incoming_batter: str | None = None

    if roll < 0.24:
        batter_runs = 0
    elif roll < 0.52:
        batter_runs = 1
    elif roll < 0.62:
        batter_runs = 2
    elif roll < 0.64:
        batter_runs = 3
    elif roll < 0.79:
        batter_runs = 4
    elif roll < 0.87:
        batter_runs = 6
    elif roll < 0.91:
        extras_type = "wide"
        extra_runs = 2 if r.random() < 0.15 else 1
    elif roll < 0.93:
        extras_type = "no_ball"
        extra_runs = 1
        batter_runs = r.choice((0, 1, 4))
    elif roll < 0.95:
        extras_type = r.choice(("bye", "leg_bye"))
        extra_runs = r.choice((1, 2))
    else:
        is_wicket = True
        w_roll = r.random()
        fielders = bowling_squad.batters
        if w_roll < 0.55:
            wicket_type = "caught"
            dismissed_batter = play_state.striker
            fielder = r.choice(fielders)
        elif w_roll < 0.75:
            wicket_type = "bowled"
            dismissed_batter = play_state.striker
        elif w_roll < 0.85:
            wicket_type = "lbw"
            dismissed_batter = play_state.striker
        elif w_roll < 0.95:
            wicket_type = "run_out"
            dismissed_batter = r.choice((play_state.striker, play_state.non_striker))
            fielder = r.choice(fielders)
        elif w_roll < 0.99:
            wicket_type = "stumped"
            dismissed_batter = play_state.striker
            fielder = bowling_squad.wicketkeeper
        else:
            wicket_type = "hit_wicket"
            dismissed_batter = play_state.striker
        incoming_batter = play_state.incoming_batter

    return DeliveryInput(
        batter=play_state.striker,
        non_striker=play_state.non_striker,
        bowler=play_state.bowler,
        batter_runs=batter_runs,
        extra_runs=extra_runs,
        extras_type=extras_type,
        is_wicket=is_wicket,
        wicket_type=wicket_type,
        dismissed_batter=dismissed_batter,
        fielder=fielder,
        incoming_batter=incoming_batter,
    )
