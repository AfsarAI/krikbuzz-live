"""Comprehensive unit tests for the pure deterministic cricket scoring engine."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.matches.scoring import (
    DeliveryInput,
    DeliveryRecord,
    InningsState,
    ScoringValidationError,
    apply_delivery,
    calculate_required_run_rate,
    calculate_run_rate,
    compute_innings_statistics,
    format_overs,
    is_legal_delivery,
)


def _to_record(computed) -> DeliveryRecord:
    return DeliveryRecord(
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
        cumulative_runs=computed.cumulative_runs,
        cumulative_wickets=computed.cumulative_wickets,
        cumulative_legal_balls=computed.cumulative_legal_balls,
    )


def _advance_state(state: InningsState, computed) -> InningsState:
    return InningsState(
        innings_number=state.innings_number,
        overs_per_innings=state.overs_per_innings,
        total_runs=computed.cumulative_runs,
        wickets=computed.cumulative_wickets,
        legal_balls=computed.cumulative_legal_balls,
        last_delivery_in_current_over=0 if computed.over_completed else computed.delivery_in_over,
        target_runs=state.target_runs,
        is_completed=computed.innings_completed,
    )


def test_scoring_engine_has_no_http_db_or_llm_imports() -> None:
    scoring_path = Path(__file__).resolve().parents[2] / "app" / "matches" / "scoring.py"
    tree = ast.parse(scoring_path.read_text(encoding="utf-8"))
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])

    forbidden = {"fastapi", "starlette", "sqlalchemy", "httpx", "openai", "google", "groq", "redis"}
    assert imported_roots.isdisjoint(forbidden)


def test_legal_ball_overs_formatting_and_run_rate() -> None:
    assert [format_overs(n) for n in range(13)] == [
        "0.0",
        "0.1",
        "0.2",
        "0.3",
        "0.4",
        "0.5",
        "1.0",
        "1.1",
        "1.2",
        "1.3",
        "1.4",
        "1.5",
        "2.0",
    ]
    assert calculate_run_rate(0, 0) == 0.0
    assert calculate_run_rate(18, 11) == 9.82
    assert calculate_run_rate(60, 36) == 10.0

    assert (
        calculate_required_run_rate(
            target_runs=None, total_runs=50, legal_balls=12, overs_per_innings=10
        )
        is None
    )
    assert (
        calculate_required_run_rate(
            target_runs=101, total_runs=65, legal_balls=36, overs_per_innings=10
        )
        == 9.0
    )
    assert (
        calculate_required_run_rate(
            target_runs=101, total_runs=101, legal_balls=54, overs_per_innings=10
        )
        == 0.0
    )
    assert (
        calculate_required_run_rate(
            target_runs=101, total_runs=95, legal_balls=60, overs_per_innings=10
        )
        is None
    )

    assert is_legal_delivery("none") is True
    assert is_legal_delivery("bye") is True
    assert is_legal_delivery("leg_bye") is True
    assert is_legal_delivery("penalty") is True
    assert is_legal_delivery("wide") is False
    assert is_legal_delivery("no_ball") is False


def test_full_over_with_dot_single_two_three_four_six_and_strike_rotation() -> None:
    state = InningsState(innings_number=1, overs_per_innings=2)
    striker, non_striker, bowler = "R. Sharma", "V. Kohli", "M. Starc"
    records: list[DeliveryRecord] = []

    scripted = [
        (0, "none", 0),  # 0.1 -> dot (no swap)
        (1, "none", 0),  # 0.2 -> single (swap -> Kohli)
        (2, "none", 0),  # 0.3 -> two (no swap -> Kohli)
        (3, "none", 0),  # 0.4 -> three (swap -> Sharma)
        (4, "none", 0),  # 0.5 -> four (no swap -> Sharma)
        (6, "none", 0),  # 0.6 -> six (end of over swap -> Kohli)
    ]
    expected_next = [
        ("R. Sharma", "V. Kohli"),
        ("V. Kohli", "R. Sharma"),
        ("V. Kohli", "R. Sharma"),
        ("R. Sharma", "V. Kohli"),
        ("R. Sharma", "V. Kohli"),
        ("V. Kohli", "R. Sharma"),
    ]

    for idx, (bat_runs, ex_type, ex_runs) in enumerate(scripted, start=1):
        computed = apply_delivery(
            state,
            DeliveryInput(
                batter=striker,
                non_striker=non_striker,
                bowler=bowler,
                batter_runs=bat_runs,
                extras_type=ex_type,  # type: ignore[arg-type]
                extra_runs=ex_runs,
            ),
            seq=idx,
        )
        assert computed.is_legal is True
        assert computed.over_number == 1
        assert computed.delivery_in_over == idx
        assert computed.legal_ball_number == idx
        assert (computed.next_striker, computed.next_non_striker) == expected_next[idx - 1]
        assert computed.over_completed is (idx == 6)
        assert computed.innings_completed is False
        records.append(_to_record(computed))
        striker, non_striker = computed.next_striker, computed.next_non_striker
        state = _advance_state(state, computed)

    stats = compute_innings_statistics(
        records,
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert stats.scoreboard.runs == 16
    assert stats.scoreboard.wickets == 0
    assert stats.scoreboard.legal_balls == 6
    assert stats.scoreboard.overs == "1.0"
    assert stats.scoreboard.run_rate == 16.0
    assert len(stats.overs_summary) == 1
    assert stats.overs_summary[0].is_complete is True
    assert stats.overs_summary[0].is_maiden is False

    by_batter = {b.batter: b for b in stats.batters}
    assert by_batter["R. Sharma"].runs == 11  # 0 + 1 + 4 + 6
    assert by_batter["R. Sharma"].balls_faced == 4
    assert by_batter["R. Sharma"].fours == 1
    assert by_batter["R. Sharma"].sixes == 1
    assert by_batter["V. Kohli"].runs == 5  # 2 + 3
    assert by_batter["V. Kohli"].balls_faced == 2


def test_wides_noballs_byes_legbyes_and_penalty_accounting() -> None:
    state = InningsState(innings_number=1, overs_per_innings=2)
    records: list[DeliveryRecord] = []

    deliveries = [
        # Wide (1 extra) — illegal, no strike swap
        DeliveryInput("A", "B", "P1", extras_type="wide", extra_runs=1),
        # Wide + 1 run (2 extras) — illegal, swaps strike to B
        DeliveryInput("A", "B", "P1", extras_type="wide", extra_runs=2),
        # No-ball + 4 off bat — illegal, counts ball faced & four, no swap (B stays)
        DeliveryInput("B", "A", "P1", batter_runs=4, extras_type="no_ball", extra_runs=1),
        # Bye (1) — legal #1, swaps strike to A, NOT bowler runs
        DeliveryInput("B", "A", "P1", extras_type="bye", extra_runs=1),
        # Leg-bye (2) — legal #2, no swap (A stays), NOT bowler runs
        DeliveryInput("A", "B", "P1", extras_type="leg_bye", extra_runs=2),
        # Penalty (5) — legal #3, NOT bowler runs
        DeliveryInput("A", "B", "P1", extras_type="penalty", extra_runs=5),
    ]

    for idx, cmd in enumerate(deliveries, start=1):
        out = apply_delivery(state, cmd, seq=idx)
        records.append(_to_record(out))
        state = _advance_state(state, out)

    stats = compute_innings_statistics(
        records,
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert stats.scoreboard.runs == 16  # 1 + 2 + 5 + 1 + 2 + 5
    assert stats.scoreboard.legal_balls == 3
    assert stats.scoreboard.overs == "0.3"
    assert stats.scoreboard.run_rate == 32.0
    assert stats.scoreboard.extras.total == 12  # 1 + 2 + 1 + 1 + 2 + 5
    assert stats.scoreboard.extras.wides == 3
    assert stats.scoreboard.extras.no_balls == 1
    assert stats.scoreboard.extras.byes == 1
    assert stats.scoreboard.extras.leg_byes == 2
    assert stats.scoreboard.extras.penalties == 5

    by_batter = {b.batter: b for b in stats.batters}
    assert by_batter["A"].balls_faced == 2  # wides excluded; leg_bye + penalty included
    assert by_batter["A"].runs == 0
    assert by_batter["B"].balls_faced == 2  # no_ball + bye included
    assert by_batter["B"].runs == 4
    assert by_batter["B"].fours == 1

    bw = stats.bowlers[0]
    assert bw.legal_balls == 3
    assert bw.overs == "0.3"
    assert bw.runs_conceded == 8  # wides (3) + no-ball (1+4); byes/leg-byes/penalty excluded!
    assert bw.wides == 3
    assert bw.no_balls == 1


def test_single_on_sixth_legal_ball_keeps_strike_for_next_over() -> None:
    state = InningsState(
        innings_number=1,
        overs_per_innings=2,
        total_runs=0,
        wickets=0,
        legal_balls=5,
        last_delivery_in_current_over=5,
    )
    out = apply_delivery(
        state,
        DeliveryInput("Striker", "Partner", "Bowler", batter_runs=1),
        seq=6,
    )
    assert out.over_completed is True
    assert out.overs_display == "1.0"
    assert out.next_striker == "Striker"
    assert out.next_non_striker == "Partner"


def test_maiden_over_ignores_leg_byes_and_checks_all_six_balls() -> None:
    state = InningsState(innings_number=1, overs_per_innings=2)
    records: list[DeliveryRecord] = []
    # Over 1: 5 dots + 1 leg-bye -> still a maiden!
    for idx in range(1, 6):
        out = apply_delivery(state, DeliveryInput("A", "B", "Bumrah"), seq=idx)
        records.append(_to_record(out))
        state = _advance_state(state, out)
    out = apply_delivery(
        state,
        DeliveryInput("A", "B", "Bumrah", extras_type="leg_bye", extra_runs=2),
        seq=6,
    )
    records.append(_to_record(out))
    state = _advance_state(state, out)

    stats = compute_innings_statistics(
        records,
        batting_team="AUS XI",
        bowling_team="IND XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert stats.overs_summary[0].runs == 2
    assert stats.overs_summary[0].is_maiden is True
    assert stats.bowlers[0].maidens == 1
    assert stats.bowlers[0].runs_conceded == 0


def test_wickets_catch_law_run_out_all_out_and_target_chase_on_wide() -> None:
    # 1. Caught mid-over: incoming batter takes strike (MCC 2022 Law 18.11)
    state = InningsState(innings_number=1, overs_per_innings=2)
    caught_mid = apply_delivery(
        state,
        DeliveryInput(
            "A",
            "B",
            "Bowler",
            is_wicket=True,
            wicket_type="caught",
            dismissed_batter="A",
            fielder="Slip",
            incoming_batter="C",
            runs_crossed=1,
        ),
        seq=1,
    )
    assert caught_mid.bowler_credited_wicket is True
    assert caught_mid.next_striker == "C"
    assert caught_mid.next_non_striker == "B"

    # 2. Caught on ball 6: incoming batter goes to non-striker end after over swap
    state_b6 = InningsState(
        innings_number=1,
        overs_per_innings=2,
        legal_balls=5,
        last_delivery_in_current_over=5,
    )
    caught_b6 = apply_delivery(
        state_b6,
        DeliveryInput(
            "A",
            "B",
            "Bowler",
            is_wicket=True,
            wicket_type="caught",
            dismissed_batter="A",
            incoming_batter="C",
        ),
        seq=6,
    )
    assert caught_b6.over_completed is True
    assert caught_b6.next_striker == "B"
    assert caught_b6.next_non_striker == "C"

    # 3. Run-out of non-striker is NOT credited to bowler
    run_out = apply_delivery(
        state,
        DeliveryInput(
            "A",
            "B",
            "Bowler",
            batter_runs=1,
            is_wicket=True,
            wicket_type="run_out",
            dismissed_batter="B",
            fielder="Cover",
            incoming_batter="C",
        ),
        seq=1,
    )
    assert run_out.bowler_credited_wicket is False
    assert run_out.cumulative_wickets == 1
    assert run_out.next_striker == "C"
    assert run_out.next_non_striker == "A"

    # 4. Stumped off a wide is valid & credited to bowler
    stumped_wide = apply_delivery(
        state,
        DeliveryInput(
            "A",
            "B",
            "Spinner",
            extras_type="wide",
            extra_runs=1,
            is_wicket=True,
            wicket_type="stumped",
            dismissed_batter="A",
            fielder="Keeper",
            incoming_batter="C",
        ),
        seq=1,
    )
    assert stumped_wide.is_legal is False
    assert stumped_wide.bowler_credited_wicket is True
    assert stumped_wide.next_striker == "C"

    # 5. All out on 10th wicket ends innings immediately
    state_nine = InningsState(innings_number=1, overs_per_innings=10, total_runs=88, wickets=9)
    all_out = apply_delivery(
        state_nine,
        DeliveryInput(
            "T1",
            "T2",
            "Pacer",
            is_wicket=True,
            wicket_type="bowled",
            dismissed_batter="T1",
        ),
        seq=40,
    )
    assert all_out.innings_completed is True
    assert all_out.innings_end_reason == "all_out"
    assert all_out.next_striker is None

    # 6. Target chased on a wide in innings 2 ends innings immediately
    chase_state = InningsState(
        innings_number=2,
        overs_per_innings=10,
        total_runs=99,
        target_runs=100,
        legal_balls=20,
    )
    win_on_wide = apply_delivery(
        chase_state,
        DeliveryInput("Finisher", "Partner", "Pacer", extras_type="wide", extra_runs=1),
        seq=21,
    )
    assert win_on_wide.is_legal is False
    assert win_on_wide.cumulative_runs == 100
    assert win_on_wide.innings_completed is True
    assert win_on_wide.innings_end_reason == "target_chased"


@pytest.mark.parametrize(
    "bad_input",
    [
        DeliveryInput("A", "B", "P", batter_runs=7),
        DeliveryInput("A", "B", "P", batter_runs=-1),
        DeliveryInput("A", "B", "P", extras_type="wide", extra_runs=0),
        DeliveryInput("A", "B", "P", extras_type="wide", batter_runs=1, extra_runs=1),
        DeliveryInput("A", "B", "P", extras_type="bye", batter_runs=1, extra_runs=1),
        DeliveryInput("A", "B", "P", extras_type="none", extra_runs=1),
        DeliveryInput("A", "A", "P"),
        DeliveryInput("A", "B", "P", is_wicket=True),
        DeliveryInput(
            "A",
            "B",
            "P",
            is_wicket=True,
            wicket_type="bowled",
            dismissed_batter="Nobody",
        ),
        DeliveryInput(
            "A",
            "B",
            "P",
            extras_type="wide",
            extra_runs=1,
            is_wicket=True,
            wicket_type="lbw",
            dismissed_batter="A",
        ),
        DeliveryInput(
            "A",
            "B",
            "P",
            extras_type="no_ball",
            extra_runs=1,
            is_wicket=True,
            wicket_type="caught",
            dismissed_batter="A",
        ),
        DeliveryInput(
            "A",
            "B",
            "P",
            is_wicket=False,
            wicket_type="bowled",
        ),
    ],
)
def test_invalid_deliveries_raise_validation_error(bad_input: DeliveryInput) -> None:
    state = InningsState(innings_number=1, overs_per_innings=10)
    with pytest.raises(ScoringValidationError):
        apply_delivery(state, bad_input, seq=1)


def test_delivery_after_innings_completed_is_rejected() -> None:
    state = InningsState(innings_number=1, overs_per_innings=1, legal_balls=6)
    with pytest.raises(ScoringValidationError):
        apply_delivery(state, DeliveryInput("A", "B", "P"), seq=7)


def test_no_ball_with_byes_charges_only_one_penalty_run_to_bowler() -> None:
    state = InningsState(innings_number=1, overs_per_innings=2)
    nb_byes = apply_delivery(
        state,
        DeliveryInput("A", "B", "Pacer", batter_runs=0, extras_type="no_ball", extra_runs=5),
        seq=1,
    )
    assert nb_byes.is_legal is False
    assert nb_byes.total_runs == 5
    assert nb_byes.runs_conceded_by_bowler == 1
    assert nb_byes.next_striker == "A"  # boundary bye off no-ball does not cross

    stats = compute_innings_statistics(
        [_to_record(nb_byes)],
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert stats.scoreboard.runs == 5
    assert stats.scoreboard.extras.total == 5
    assert stats.scoreboard.extras.no_balls == 5
    assert stats.bowlers[0].runs_conceded == 1
    assert stats.bowlers[0].no_balls == 1
    assert stats.batters[0].balls_faced == 1
    assert stats.batters[0].runs == 0


def test_partnerships_and_current_crease_pair_derivation() -> None:
    state = InningsState(innings_number=1, overs_per_innings=2)
    records: list[DeliveryRecord] = []

    b1 = apply_delivery(
        state, DeliveryInput("R. Sharma", "Y. Jaiswal", "M. Starc", batter_runs=4), seq=1
    )
    records.append(_to_record(b1))
    state = _advance_state(state, b1)

    b2 = apply_delivery(
        state,
        DeliveryInput("R. Sharma", "Y. Jaiswal", "M. Starc", extras_type="wide", extra_runs=1),
        seq=2,
    )
    records.append(_to_record(b2))
    state = _advance_state(state, b2)

    b3 = apply_delivery(
        state,
        DeliveryInput("R. Sharma", "Y. Jaiswal", "M. Starc", batter_runs=1),
        seq=3,
    )
    records.append(_to_record(b3))
    state = _advance_state(state, b3)

    # After single on ball 2, Y. Jaiswal should now be on strike
    mid_stats = compute_innings_statistics(
        records,
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert mid_stats.current_striker == "Y. Jaiswal"
    assert mid_stats.current_non_striker == "R. Sharma"
    assert mid_stats.current_bowler == "M. Starc"
    assert len(mid_stats.partnerships) == 1
    p1_live = mid_stats.partnerships[0]
    assert p1_live.is_active is True
    assert p1_live.runs == 6
    assert p1_live.balls == 2  # wide excluded from balls faced
    assert p1_live.batter_1_runs == 5
    assert p1_live.batter_2_runs == 0
    assert p1_live.extras == 1

    # Wicket falls on Y. Jaiswal -> partnership 1 closes, dismissed slot is None
    b4 = apply_delivery(
        state,
        DeliveryInput(
            "Y. Jaiswal",
            "R. Sharma",
            "M. Starc",
            is_wicket=True,
            wicket_type="caught",
            dismissed_batter="Y. Jaiswal",
            incoming_batter="V. Kohli",
        ),
        seq=4,
    )
    records.append(_to_record(b4))
    state = _advance_state(state, b4)

    wkt_stats = compute_innings_statistics(
        records,
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert len(wkt_stats.partnerships) == 1
    assert wkt_stats.partnerships[0].is_active is False
    assert wkt_stats.partnerships[0].balls == 3
    assert wkt_stats.current_striker is None
    assert wkt_stats.current_non_striker == "R. Sharma"

    # Incoming batter V. Kohli scores 6 -> new unbroken partnership starts
    b5 = apply_delivery(
        state, DeliveryInput("V. Kohli", "R. Sharma", "M. Starc", batter_runs=6), seq=5
    )
    records.append(_to_record(b5))
    after_stats = compute_innings_statistics(
        records,
        batting_team="IND XI",
        bowling_team="AUS XI",
        innings_number=1,
        overs_per_innings=2,
    )
    assert len(after_stats.partnerships) == 2
    p2 = after_stats.partnerships[1]
    assert p2.wicket_number == 2
    assert p2.is_active is True
    assert p2.batter_1 == "V. Kohli"
    assert p2.runs == 6
    assert p2.balls == 1
    assert after_stats.current_striker == "V. Kohli"
    assert after_stats.current_non_striker == "R. Sharma"
