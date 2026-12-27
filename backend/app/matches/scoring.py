"""Pure, deterministic cricket scoring engine independent of HTTP, DB, and LLM layers.

Cricket invariants enforced here:
- Overs use legal deliveries ONLY (`overs = f"{legal_balls // 6}.{legal_balls % 6}"`).
- Wides (`wide`) and no-balls (`no_ball`) do NOT increment `legal_balls`.
- Byes (`bye`), leg-byes (`leg_bye`), and penalties (`penalty`) ARE legal deliveries:
  they increment `legal_balls` and team runs, never `batter_runs` or bowler's runs conceded.
- Wides are NOT balls faced by the batter; no-balls ARE balls faced by the batter.
- Bowler-credited wickets exclude `run_out`, `obstructing_field`, and `retired_out`.
- Strike rotates on odd physical runs crossed (with MCC 2022 Law 18.11 on catches) and
  at the end of every completed over.
- Note on no-ball + bye/leg-bye combos: under MCC laws, only the 1-run no-ball penalty
  plus `batter_runs` are charged to the bowler; additional `extra_runs - 1` stay in team
  extras (`extras.no_balls` sums raw `extra_runs` to match `SUM(extra_runs)`).
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

ExtrasType = Literal["none", "wide", "no_ball", "bye", "leg_bye", "penalty"]
WicketType = Literal[
    "bowled",
    "caught",
    "lbw",
    "run_out",
    "stumped",
    "hit_wicket",
    "obstructing_field",
    "retired_out",
]
InningsEndReason = Literal["all_out", "overs_completed", "target_chased"]

VALID_EXTRAS_TYPES = frozenset({"none", "wide", "no_ball", "bye", "leg_bye", "penalty"})
ILLEGAL_EXTRAS_TYPES = frozenset({"wide", "no_ball"})
NON_BAT_EXTRAS_TYPES = frozenset({"wide", "bye", "leg_bye"})
BOWLER_EXTRAS_TYPES = frozenset({"wide", "no_ball"})
VALID_WICKET_TYPES = frozenset(
    {
        "bowled",
        "caught",
        "lbw",
        "run_out",
        "stumped",
        "hit_wicket",
        "obstructing_field",
        "retired_out",
    }
)
BOWLER_WICKET_TYPES = frozenset({"bowled", "caught", "lbw", "stumped", "hit_wicket"})
ALLOWED_WICKETS_ON_WIDE = frozenset({"run_out", "stumped", "hit_wicket", "obstructing_field"})
ALLOWED_WICKETS_ON_NO_BALL = frozenset({"run_out", "obstructing_field"})
ALLOWED_WICKETS_ON_BYE_OR_LEG_BYE = frozenset({"run_out", "obstructing_field"})
BALLS_PER_OVER = 6
MAX_WICKETS = 10


class ScoringValidationError(ValueError):
    """Raised when a delivery violates cricket rules or current innings state."""


@dataclass(frozen=True, slots=True)
class DeliveryInput:
    """Domain command describing a single ball to score."""

    batter: str
    non_striker: str
    bowler: str
    batter_runs: int = 0
    extra_runs: int = 0
    extras_type: ExtrasType = "none"
    is_wicket: bool = False
    wicket_type: WicketType | None = None
    dismissed_batter: str | None = None
    fielder: str | None = None
    incoming_batter: str | None = None
    runs_crossed: int | None = None


@dataclass(frozen=True, slots=True)
class InningsState:
    """Snapshot of innings state immediately prior to scoring the next delivery."""

    innings_number: int
    overs_per_innings: int
    total_runs: int = 0
    wickets: int = 0
    legal_balls: int = 0
    last_delivery_in_current_over: int = 0
    target_runs: int | None = None
    is_completed: bool = False


@dataclass(frozen=True, slots=True)
class ComputedDelivery:
    """Pure result of applying one delivery to an `InningsState`."""

    seq: int
    over_number: int
    delivery_in_over: int
    legal_ball_number: int | None
    overs_display: str
    batter: str
    non_striker: str
    bowler: str
    batter_runs: int
    extra_runs: int
    extras_type: ExtrasType
    total_runs: int
    is_legal: bool
    is_wicket: bool
    wicket_type: WicketType | None
    dismissed_batter: str | None
    fielder: str | None
    cumulative_runs: int
    cumulative_wickets: int
    cumulative_legal_balls: int
    run_rate: float
    over_completed: bool
    innings_completed: bool
    innings_end_reason: InningsEndReason | None
    next_striker: str | None
    next_non_striker: str | None
    bowler_credited_wicket: bool
    runs_conceded_by_bowler: int
    event_signature: str


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    """Minimal persisted delivery shape consumed by innings statistics aggregation."""

    seq: int
    over_number: int
    delivery_in_over: int
    legal_ball_number: int | None
    batter: str
    non_striker: str
    bowler: str
    batter_runs: int
    extra_runs: int
    extras_type: str
    total_runs: int
    is_legal: bool
    is_wicket: bool
    wicket_type: str | None
    dismissed_batter: str | None
    cumulative_runs: int
    cumulative_wickets: int
    cumulative_legal_balls: int


@dataclass(frozen=True, slots=True)
class ExtrasBreakdown:
    """Categorized extras totals for an innings."""

    total: int
    wides: int
    no_balls: int
    byes: int
    leg_byes: int
    penalties: int


@dataclass(frozen=True, slots=True)
class ScoreboardSnapshot:
    """Current scoreboard summary derived strictly from delivery accounting."""

    batting_team: str
    bowling_team: str
    innings_number: int
    status: str
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    target_runs: int | None
    required_run_rate: float | None
    extras: ExtrasBreakdown


@dataclass(frozen=True, slots=True)
class BatterStats:
    """Per-batter batting figures for an innings."""

    batter: str
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float
    is_out: bool
    dismissal_type: str | None


@dataclass(frozen=True, slots=True)
class BowlerStats:
    """Per-bowler bowling figures for an innings."""

    bowler: str
    legal_balls: int
    overs: str
    maidens: int
    runs_conceded: int
    wickets: int
    wides: int
    no_balls: int
    economy: float


@dataclass(frozen=True, slots=True)
class OverSummary:
    """Over-wise run, wicket, and legality summary (1-indexed `over_number`)."""

    over_number: int
    runs: int
    batter_runs: int
    extra_runs: int
    wickets: int
    legal_balls: int
    deliveries: int
    is_complete: bool
    is_maiden: bool


@dataclass(frozen=True, slots=True)
class FallOfWicket:
    """Sequential fall-of-wicket entry."""

    wicket_number: int
    runs: int
    overs: str
    batter: str
    wicket_type: str
    seq: int


@dataclass(frozen=True, slots=True)
class PartnershipStats:
    """Runs and balls accumulated by a batting pair between wickets."""

    wicket_number: int
    batter_1: str
    batter_2: str
    runs: int
    balls: int
    batter_1_runs: int
    batter_2_runs: int
    extras: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class InningsStatistics:
    """Complete derived statistics for an innings."""

    scoreboard: ScoreboardSnapshot
    batters: tuple[BatterStats, ...]
    bowlers: tuple[BowlerStats, ...]
    overs_summary: tuple[OverSummary, ...]
    fall_of_wickets: tuple[FallOfWicket, ...]
    partnerships: tuple[PartnershipStats, ...] = ()
    current_striker: str | None = None
    current_non_striker: str | None = None
    current_bowler: str | None = None


def is_legal_delivery(extras_type: str) -> bool:
    """Return True iff the delivery counts toward the 6-ball over."""
    return extras_type not in ILLEGAL_EXTRAS_TYPES


def format_overs(legal_balls: int) -> str:
    """Format legal balls as cricket `completed.balls` string (never float arithmetic)."""
    if legal_balls < 0:
        raise ScoringValidationError("legal_balls cannot be negative")
    return f"{legal_balls // BALLS_PER_OVER}.{legal_balls % BALLS_PER_OVER}"


def calculate_run_rate(total_runs: int, legal_balls: int) -> float:
    """Calculate current run rate (runs per 6 legal balls), rounded to 2 decimal places."""
    if legal_balls <= 0:
        return 0.0
    return round((total_runs * float(BALLS_PER_OVER)) / legal_balls, 2)


def calculate_required_run_rate(
    *,
    target_runs: int | None,
    total_runs: int,
    legal_balls: int,
    overs_per_innings: int,
) -> float | None:
    """Calculate required run rate during a chase, or None when not applicable."""
    if target_runs is None:
        return None
    runs_needed = max(0, target_runs - total_runs)
    balls_remaining = (overs_per_innings * BALLS_PER_OVER) - legal_balls
    if balls_remaining <= 0:
        return None
    return round((runs_needed * float(BALLS_PER_OVER)) / balls_remaining, 2)


def _bowler_runs_for_delivery(*, batter_runs: int, extra_runs: int, extras_type: str) -> int:
    if extras_type == "wide":
        return extra_runs
    if extras_type == "no_ball":
        # MCC laws: bowler concedes the 1-run no-ball penalty plus runs off the bat;
        # any extra_runs beyond 1 represent byes/leg-byes off the no-ball.
        return batter_runs + 1
    return batter_runs


def _build_event_signature(
    *,
    over_number: int,
    overs_per_innings: int,
    batter_runs: int,
    extra_runs: int,
    extras_type: str,
    is_wicket: bool,
    wicket_type: str | None,
) -> str:
    """Build deterministic cache key signature for delivery attributes."""
    if over_number <= max(1, overs_per_innings // 4):
        phase = "powerplay"
    elif over_number > max(1, overs_per_innings - 2):
        phase = "death"
    else:
        phase = "middle"
    payload = {
        "phase": phase,
        "batter_runs": batter_runs,
        "extra_runs": extra_runs,
        "extras_type": extras_type,
        "is_wicket": is_wicket,
        "wicket_type": wicket_type,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _infer_runs_crossed(delivery: DeliveryInput) -> int:
    if delivery.runs_crossed is not None:
        return delivery.runs_crossed
    if delivery.extras_type == "wide":
        # A 5-wide is normally a wide boundary (1 penalty + 4 boundary byes, no crossing).
        if delivery.extra_runs == 5:
            return 0
        return max(0, delivery.extra_runs - 1)
    if delivery.extras_type in ("bye", "leg_bye"):
        return delivery.extra_runs
    if delivery.extras_type == "no_ball":
        if delivery.batter_runs > 0:
            return delivery.batter_runs
        if delivery.extra_runs == 5:
            return 0
        return max(0, delivery.extra_runs - 1)
    if delivery.extras_type == "penalty":
        return 0
    return delivery.batter_runs


def validate_delivery_input(delivery: DeliveryInput, state: InningsState) -> None:
    """Validate cricket rules and innings lifecycle preconditions before scoring."""
    if state.innings_number not in (1, 2):
        raise ScoringValidationError("innings_number must be 1 or 2")
    if state.overs_per_innings < 1 or state.overs_per_innings > 50:
        raise ScoringValidationError("overs_per_innings must be between 1 and 50")
    if state.is_completed:
        raise ScoringValidationError("Cannot record a delivery after the innings has completed")
    if state.wickets >= MAX_WICKETS:
        raise ScoringValidationError("Innings is already all out")
    if state.legal_balls >= state.overs_per_innings * BALLS_PER_OVER:
        raise ScoringValidationError("Scheduled overs for this innings are already completed")
    if state.target_runs is not None and state.total_runs >= state.target_runs:
        raise ScoringValidationError("Target has already been achieved")

    batter = delivery.batter.strip()
    non_striker = delivery.non_striker.strip()
    bowler = delivery.bowler.strip()
    if not batter or not non_striker or not bowler:
        raise ScoringValidationError("batter, non_striker, and bowler must be non-empty")
    if batter == non_striker:
        raise ScoringValidationError("batter and non_striker must be distinct players")

    if delivery.extras_type not in VALID_EXTRAS_TYPES:
        raise ScoringValidationError(f"Unsupported extras_type: {delivery.extras_type}")
    if not (0 <= delivery.batter_runs <= 6):
        raise ScoringValidationError("batter_runs must be between 0 and 6")
    if delivery.extra_runs < 0:
        raise ScoringValidationError("extra_runs must be non-negative")
    if delivery.extras_type == "none" and delivery.extra_runs != 0:
        raise ScoringValidationError("extra_runs must be 0 when extras_type is 'none'")
    if delivery.extras_type != "none" and delivery.extra_runs < 1:
        raise ScoringValidationError(
            f"extra_runs must be at least 1 when extras_type is '{delivery.extras_type}'"
        )
    if delivery.extras_type in NON_BAT_EXTRAS_TYPES and delivery.batter_runs != 0:
        raise ScoringValidationError(
            f"batter_runs must be 0 when extras_type is '{delivery.extras_type}'"
        )
    if delivery.runs_crossed is not None and delivery.runs_crossed < 0:
        raise ScoringValidationError("runs_crossed cannot be negative")

    if delivery.is_wicket:
        if delivery.wicket_type not in VALID_WICKET_TYPES:
            raise ScoringValidationError(f"Invalid or missing wicket_type: {delivery.wicket_type}")
        if delivery.dismissed_batter is None:
            raise ScoringValidationError("dismissed_batter is required on a wicket")
        dismissed = delivery.dismissed_batter.strip()
        if dismissed not in (batter, non_striker):
            raise ScoringValidationError("dismissed_batter must match batter or non_striker")
        if delivery.extras_type == "wide" and delivery.wicket_type not in ALLOWED_WICKETS_ON_WIDE:
            raise ScoringValidationError(f"'{delivery.wicket_type}' cannot occur on a wide")
        if (
            delivery.extras_type == "no_ball"
            and delivery.wicket_type not in ALLOWED_WICKETS_ON_NO_BALL
        ):
            raise ScoringValidationError(f"'{delivery.wicket_type}' cannot occur on a no-ball")
        if (
            delivery.extras_type in ("bye", "leg_bye")
            and delivery.wicket_type not in ALLOWED_WICKETS_ON_BYE_OR_LEG_BYE
        ):
            raise ScoringValidationError(
                f"'{delivery.wicket_type}' cannot occur on a {delivery.extras_type}"
            )
    elif (
        delivery.wicket_type is not None
        or delivery.dismissed_batter is not None
        or delivery.fielder is not None
    ):
        raise ScoringValidationError(
            "wicket_type, dismissed_batter, and fielder must be None when is_wicket is False"
        )


def apply_delivery(state: InningsState, delivery: DeliveryInput, *, seq: int) -> ComputedDelivery:
    """Apply one delivery to `state` and return a complete deterministic outcome."""
    if seq < 1:
        raise ScoringValidationError("seq must be a positive integer")
    validate_delivery_input(delivery, state)

    batter = delivery.batter.strip()
    non_striker = delivery.non_striker.strip()
    bowler = delivery.bowler.strip()
    dismissed = delivery.dismissed_batter.strip() if delivery.dismissed_batter else None
    fielder = delivery.fielder.strip() if delivery.fielder else None
    incoming = delivery.incoming_batter.strip() if delivery.incoming_batter else None

    legal = is_legal_delivery(delivery.extras_type)
    over_number = (state.legal_balls // BALLS_PER_OVER) + 1
    delivery_in_over = state.last_delivery_in_current_over + 1
    legal_ball_number = (state.legal_balls % BALLS_PER_OVER) + 1 if legal else None

    total_runs = delivery.batter_runs + delivery.extra_runs
    cumulative_runs = state.total_runs + total_runs
    cumulative_wickets = state.wickets + (1 if delivery.is_wicket else 0)
    cumulative_legal_balls = state.legal_balls + (1 if legal else 0)

    over_completed = legal and legal_ball_number == BALLS_PER_OVER
    max_legal_balls = state.overs_per_innings * BALLS_PER_OVER

    innings_end_reason: InningsEndReason | None = None
    if state.target_runs is not None and cumulative_runs >= state.target_runs:
        innings_end_reason = "target_chased"
    elif cumulative_wickets >= MAX_WICKETS:
        innings_end_reason = "all_out"
    elif cumulative_legal_balls >= max_legal_balls:
        innings_end_reason = "overs_completed"

    innings_completed = innings_end_reason is not None

    # Strike rotation:
    # 1. Under MCC 2022 Law 18.11, batters do not swap ends on a catch.
    # 2. Otherwise odd physical runs crossed rotate strike.
    # 3. Incoming batter replaces the dismissed player's slot.
    # 4. Completing the 6th legal ball swaps ends unless the innings just ended.
    next_striker: str | None = batter
    next_non_striker: str | None = non_striker
    if innings_completed:
        next_striker = None
        next_non_striker = None
    else:
        swap_for_runs = False
        if not (delivery.is_wicket and delivery.wicket_type == "caught"):
            swap_for_runs = (_infer_runs_crossed(delivery) % 2) == 1
        if swap_for_runs:
            next_striker, next_non_striker = next_non_striker, next_striker

        if delivery.is_wicket and dismissed is not None:
            if next_striker == dismissed:
                next_striker = incoming
            elif next_non_striker == dismissed:
                next_non_striker = incoming

        if over_completed:
            next_striker, next_non_striker = next_non_striker, next_striker

    bowler_credited_wicket = (
        delivery.is_wicket
        and delivery.wicket_type is not None
        and delivery.wicket_type in BOWLER_WICKET_TYPES
    )
    runs_conceded_by_bowler = _bowler_runs_for_delivery(
        batter_runs=delivery.batter_runs,
        extra_runs=delivery.extra_runs,
        extras_type=delivery.extras_type,
    )

    return ComputedDelivery(
        seq=seq,
        over_number=over_number,
        delivery_in_over=delivery_in_over,
        legal_ball_number=legal_ball_number,
        overs_display=format_overs(cumulative_legal_balls),
        batter=batter,
        non_striker=non_striker,
        bowler=bowler,
        batter_runs=delivery.batter_runs,
        extra_runs=delivery.extra_runs,
        extras_type=delivery.extras_type,
        total_runs=total_runs,
        is_legal=legal,
        is_wicket=delivery.is_wicket,
        wicket_type=delivery.wicket_type,
        dismissed_batter=dismissed,
        fielder=fielder,
        cumulative_runs=cumulative_runs,
        cumulative_wickets=cumulative_wickets,
        cumulative_legal_balls=cumulative_legal_balls,
        run_rate=calculate_run_rate(cumulative_runs, cumulative_legal_balls),
        over_completed=over_completed,
        innings_completed=innings_completed,
        innings_end_reason=innings_end_reason,
        next_striker=next_striker,
        next_non_striker=next_non_striker,
        bowler_credited_wicket=bowler_credited_wicket,
        runs_conceded_by_bowler=runs_conceded_by_bowler,
        event_signature=_build_event_signature(
            over_number=over_number,
            overs_per_innings=state.overs_per_innings,
            batter_runs=delivery.batter_runs,
            extra_runs=delivery.extra_runs,
            extras_type=delivery.extras_type,
            is_wicket=delivery.is_wicket,
            wicket_type=delivery.wicket_type,
        ),
    )


def compute_innings_statistics(
    deliveries: Sequence[DeliveryRecord] | Iterable[DeliveryRecord],
    *,
    batting_team: str,
    bowling_team: str,
    innings_number: int,
    overs_per_innings: int,
    target_runs: int | None = None,
    status: str = "live",
) -> InningsStatistics:
    """Derive complete scoreboard, batting, bowling, over-wise, and FoW stats from deliveries."""
    ordered = sorted(deliveries, key=lambda d: d.seq)

    total_runs = 0
    wickets = 0
    legal_balls = 0
    wides = 0
    no_balls = 0
    byes = 0
    leg_byes = 0
    penalties = 0

    batter_order: list[str] = []
    batter_acc: dict[str, dict[str, object]] = {}

    bowler_order: list[str] = []
    bowler_acc: dict[str, dict[str, int]] = {}
    bowler_over_runs: dict[tuple[str, int], dict[str, int]] = defaultdict(
        lambda: {"legal_balls": 0, "bowler_runs": 0}
    )

    over_acc: dict[int, dict[str, int]] = {}
    fall_of_wickets: list[FallOfWicket] = []
    partnerships: list[PartnershipStats] = []
    p_wicket_num = 1
    p_b1: str | None = None
    p_b2: str | None = None
    p_runs = 0
    p_balls = 0
    p_b1_runs = 0
    p_b2_runs = 0
    p_extras = 0

    def _ensure_batter(name: str) -> dict[str, object]:
        if name not in batter_acc:
            batter_order.append(name)
            batter_acc[name] = {
                "runs": 0,
                "balls_faced": 0,
                "fours": 0,
                "sixes": 0,
                "is_out": False,
                "dismissal_type": None,
            }
        return batter_acc[name]

    def _ensure_bowler(name: str) -> dict[str, int]:
        if name not in bowler_acc:
            bowler_order.append(name)
            bowler_acc[name] = {
                "legal_balls": 0,
                "runs_conceded": 0,
                "wickets": 0,
                "wides": 0,
                "no_balls": 0,
            }
        return bowler_acc[name]

    for ball in ordered:
        total_runs += ball.total_runs
        if ball.is_legal:
            legal_balls += 1
        if ball.is_wicket:
            wickets += 1

        if ball.extras_type == "wide":
            wides += ball.extra_runs
        elif ball.extras_type == "no_ball":
            no_balls += ball.extra_runs
        elif ball.extras_type == "bye":
            byes += ball.extra_runs
        elif ball.extras_type == "leg_bye":
            leg_byes += ball.extra_runs
        elif ball.extras_type == "penalty":
            penalties += ball.extra_runs

        b_entry = _ensure_batter(ball.batter)
        _ensure_batter(ball.non_striker)
        b_entry["runs"] = int(b_entry["runs"]) + ball.batter_runs
        if ball.extras_type != "wide":
            b_entry["balls_faced"] = int(b_entry["balls_faced"]) + 1
        if ball.extras_type in ("none", "no_ball"):
            if ball.batter_runs == 4:
                b_entry["fours"] = int(b_entry["fours"]) + 1
            elif ball.batter_runs == 6:
                b_entry["sixes"] = int(b_entry["sixes"]) + 1

        if p_b1 is None or p_b2 is None:
            p_b1 = ball.batter
            p_b2 = ball.non_striker
        p_runs += ball.total_runs
        p_extras += ball.extra_runs
        if ball.extras_type != "wide":
            p_balls += 1
        if ball.batter == p_b1:
            p_b1_runs += ball.batter_runs
        elif ball.batter == p_b2:
            p_b2_runs += ball.batter_runs

        if ball.is_wicket and ball.dismissed_batter is not None:
            dismissed_entry = _ensure_batter(ball.dismissed_batter)
            dismissed_entry["is_out"] = True
            dismissed_entry["dismissal_type"] = ball.wicket_type
            fall_of_wickets.append(
                FallOfWicket(
                    wicket_number=wickets,
                    runs=total_runs,
                    overs=format_overs(legal_balls),
                    batter=ball.dismissed_batter,
                    wicket_type=ball.wicket_type or "unknown",
                    seq=ball.seq,
                )
            )
            partnerships.append(
                PartnershipStats(
                    wicket_number=p_wicket_num,
                    batter_1=p_b1,
                    batter_2=p_b2,
                    runs=p_runs,
                    balls=p_balls,
                    batter_1_runs=p_b1_runs,
                    batter_2_runs=p_b2_runs,
                    extras=p_extras,
                    is_active=False,
                )
            )
            p_wicket_num += 1
            p_b1 = None
            p_b2 = None
            p_runs = 0
            p_balls = 0
            p_b1_runs = 0
            p_b2_runs = 0
            p_extras = 0

        conceded = _bowler_runs_for_delivery(
            batter_runs=ball.batter_runs,
            extra_runs=ball.extra_runs,
            extras_type=ball.extras_type,
        )
        bw_entry = _ensure_bowler(ball.bowler)
        bw_entry["runs_conceded"] += conceded
        if ball.is_legal:
            bw_entry["legal_balls"] += 1
        if ball.extras_type == "wide":
            bw_entry["wides"] += ball.extra_runs
        elif ball.extras_type == "no_ball":
            bw_entry["no_balls"] += 1
        if ball.is_wicket and ball.wicket_type in BOWLER_WICKET_TYPES:
            bw_entry["wickets"] += 1

        bw_over = bowler_over_runs[(ball.bowler, ball.over_number)]
        bw_over["bowler_runs"] += conceded
        if ball.is_legal:
            bw_over["legal_balls"] += 1

        ov = over_acc.setdefault(
            ball.over_number,
            {
                "runs": 0,
                "batter_runs": 0,
                "extra_runs": 0,
                "wickets": 0,
                "legal_balls": 0,
                "deliveries": 0,
                "bowler_runs": 0,
            },
        )
        ov["runs"] += ball.total_runs
        ov["batter_runs"] += ball.batter_runs
        ov["extra_runs"] += ball.extra_runs
        ov["bowler_runs"] += conceded
        ov["deliveries"] += 1
        if ball.is_legal:
            ov["legal_balls"] += 1
        if ball.is_wicket:
            ov["wickets"] += 1

    maidens_by_bowler: dict[str, int] = defaultdict(int)
    for (bowler_name, _over_num), stats in bowler_over_runs.items():
        if stats["legal_balls"] == BALLS_PER_OVER and stats["bowler_runs"] == 0:
            maidens_by_bowler[bowler_name] += 1

    batters = tuple(
        BatterStats(
            batter=name,
            runs=int(batter_acc[name]["runs"]),
            balls_faced=int(batter_acc[name]["balls_faced"]),
            fours=int(batter_acc[name]["fours"]),
            sixes=int(batter_acc[name]["sixes"]),
            strike_rate=(
                round(
                    (int(batter_acc[name]["runs"]) * 100.0) / int(batter_acc[name]["balls_faced"]),
                    2,
                )
                if int(batter_acc[name]["balls_faced"]) > 0
                else 0.0
            ),
            is_out=bool(batter_acc[name]["is_out"]),
            dismissal_type=(
                str(batter_acc[name]["dismissal_type"])
                if batter_acc[name]["dismissal_type"] is not None
                else None
            ),
        )
        for name in batter_order
    )

    bowlers = tuple(
        BowlerStats(
            bowler=name,
            legal_balls=bowler_acc[name]["legal_balls"],
            overs=format_overs(bowler_acc[name]["legal_balls"]),
            maidens=maidens_by_bowler.get(name, 0),
            runs_conceded=bowler_acc[name]["runs_conceded"],
            wickets=bowler_acc[name]["wickets"],
            wides=bowler_acc[name]["wides"],
            no_balls=bowler_acc[name]["no_balls"],
            economy=calculate_run_rate(
                bowler_acc[name]["runs_conceded"],
                bowler_acc[name]["legal_balls"],
            ),
        )
        for name in bowler_order
    )

    overs_summary = tuple(
        OverSummary(
            over_number=over_num,
            runs=ov["runs"],
            batter_runs=ov["batter_runs"],
            extra_runs=ov["extra_runs"],
            wickets=ov["wickets"],
            legal_balls=ov["legal_balls"],
            deliveries=ov["deliveries"],
            is_complete=ov["legal_balls"] == BALLS_PER_OVER,
            is_maiden=ov["legal_balls"] == BALLS_PER_OVER and ov["bowler_runs"] == 0,
        )
        for over_num, ov in sorted(over_acc.items())
    )

    extras_total = wides + no_balls + byes + leg_byes + penalties
    scoreboard = ScoreboardSnapshot(
        batting_team=batting_team,
        bowling_team=bowling_team,
        innings_number=innings_number,
        status=status,
        runs=total_runs,
        wickets=wickets,
        legal_balls=legal_balls,
        overs=format_overs(legal_balls),
        run_rate=calculate_run_rate(total_runs, legal_balls),
        target_runs=target_runs,
        required_run_rate=calculate_required_run_rate(
            target_runs=target_runs,
            total_runs=total_runs,
            legal_balls=legal_balls,
            overs_per_innings=overs_per_innings,
        ),
        extras=ExtrasBreakdown(
            total=extras_total,
            wides=wides,
            no_balls=no_balls,
            byes=byes,
            leg_byes=leg_byes,
            penalties=penalties,
        ),
    )

    if p_b1 is not None and p_b2 is not None:
        partnerships.append(
            PartnershipStats(
                wicket_number=p_wicket_num,
                batter_1=p_b1,
                batter_2=p_b2,
                runs=p_runs,
                balls=p_balls,
                batter_1_runs=p_b1_runs,
                batter_2_runs=p_b2_runs,
                extras=p_extras,
                is_active=(status != "completed" and wickets < MAX_WICKETS),
            )
        )

    current_striker: str | None = None
    current_non_striker: str | None = None
    current_bowler: str | None = None
    if status != "completed" and ordered:
        last = ordered[-1]
        current_striker = last.batter
        current_non_striker = last.non_striker
        extras_lit: ExtrasType = (
            last.extras_type  # type: ignore[assignment]
            if last.extras_type in VALID_EXTRAS_TYPES
            else "none"
        )
        crossed = _infer_runs_crossed(
            DeliveryInput(
                batter=last.batter,
                non_striker=last.non_striker,
                bowler=last.bowler,
                batter_runs=last.batter_runs,
                extra_runs=last.extra_runs,
                extras_type=extras_lit,
            )
        )
        if not (last.is_wicket and last.wicket_type == "caught") and (crossed % 2) == 1:
            current_striker, current_non_striker = current_non_striker, current_striker
        if last.is_wicket and last.dismissed_batter is not None:
            if current_striker == last.dismissed_batter:
                current_striker = None
            elif current_non_striker == last.dismissed_batter:
                current_non_striker = None
        if last.is_legal and last.legal_ball_number == BALLS_PER_OVER:
            current_striker, current_non_striker = current_non_striker, current_striker
        current_bowler = last.bowler

    return InningsStatistics(
        scoreboard=scoreboard,
        batters=batters,
        bowlers=bowlers,
        overs_summary=overs_summary,
        fall_of_wickets=tuple(fall_of_wickets),
        partnerships=tuple(partnerships),
        current_striker=current_striker,
        current_non_striker=current_non_striker,
        current_bowler=current_bowler,
    )
