"""Idempotent CLI script to seed the canonical always-live `demo` T10 match.

Safe to run repeatedly (including from container startup):
- Creates the `demo` match and opening innings only if missing.
- Never resets, deletes, or overwrites an already-running match or its `seq`.
- Pass `--reset-cycle` explicitly to advance `current_cycle` while preserving
  globally monotonic `seq`.

Usage:
    uv run python scripts/seed_demo.py
    uv run python scripts/seed_demo.py --enable
    uv run python scripts/seed_demo.py --reset-cycle
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

# Ensure `app` package is importable when executed directly as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.database import DatabaseManager  # noqa: E402
from app.matches.models import Innings, Match  # noqa: E402
from app.matches.service import reset_match_cycle  # noqa: E402
from app.simulator.roster import (  # noqa: E402
    DEMO_MATCH_ID,
    DEMO_MATCH_TITLE,
    DEMO_TEAM_A,
    DEMO_TEAM_B,
)


async def ensure_demo_match(
    session,
    *,
    match_id: str = DEMO_MATCH_ID,
    title: str = DEMO_MATCH_TITLE,
    team_a: str = DEMO_TEAM_A,
    team_b: str = DEMO_TEAM_B,
    overs_per_innings: int = 10,
    interval_ms: int = 3000,
    enable_simulator: bool = False,
) -> tuple[Match, bool]:
    """Ensure the canonical demo match exists without disturbing running state.

    Returns `(match, created)`.
    """
    existing = await session.scalar(select(Match).where(Match.id == match_id))
    if existing is not None:
        # Ensure current cycle has an opening innings row if somehow missing.
        has_innings = await session.scalar(
            select(Innings.id).where(
                Innings.match_id == existing.id,
                Innings.cycle_number == existing.current_cycle,
                Innings.innings_number == existing.current_innings_number,
            )
        )
        if has_innings is None:
            if existing.current_cycle % 2 == 1:
                cycle_bat, cycle_bowl = existing.team_a, existing.team_b
            else:
                cycle_bat, cycle_bowl = existing.team_b, existing.team_a
            if existing.current_innings_number == 2:
                batting_team, bowling_team = cycle_bowl, cycle_bat
            else:
                batting_team, bowling_team = cycle_bat, cycle_bowl
            innings_status = (
                "completed"
                if existing.status == "completed"
                or (existing.status == "innings_break" and existing.current_innings_number == 1)
                else "live"
            )
            target_runs = None
            if existing.current_innings_number == 2:
                first_innings_runs = await session.scalar(
                    select(Innings.total_runs).where(
                        Innings.match_id == existing.id,
                        Innings.cycle_number == existing.current_cycle,
                        Innings.innings_number == 1,
                    )
                )
                if first_innings_runs is not None:
                    target_runs = int(first_innings_runs) + 1
            session.add(
                Innings(
                    match_id=existing.id,
                    cycle_number=existing.current_cycle,
                    innings_number=existing.current_innings_number,
                    batting_team=batting_team,
                    bowling_team=bowling_team,
                    target_runs=target_runs,
                    status=innings_status,
                )
            )
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                orig = exc.orig
                sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
                if sqlstate != "23505":
                    raise
                existing_after_race = await session.scalar(
                    select(Match).where(Match.id == match_id)
                )
                if existing_after_race is not None:
                    return existing_after_race, False
                raise
            await session.refresh(existing)
        return existing, False

    match = Match(
        id=match_id,
        title=title,
        team_a=team_a,
        team_b=team_b,
        overs_per_innings=overs_per_innings,
        status="live",
        current_cycle=1,
        current_innings_number=1,
        current_seq=0,
        is_demo=True,
        simulator_enabled=enable_simulator,
        simulator_interval_ms=interval_ms,
    )
    opening_innings = Innings(
        match_id=match_id,
        cycle_number=1,
        innings_number=1,
        batting_team=team_a,
        bowling_team=team_b,
        status="live",
    )
    session.add(match)
    session.add(opening_innings)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        orig = exc.orig
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if sqlstate == "23505":
            existing_after_race = await session.scalar(select(Match).where(Match.id == match_id))
            if existing_after_race is not None:
                return existing_after_race, False
        raise

    await session.refresh(match)
    return match, True


async def _run_cli(*, enable: bool, reset_cycle: bool) -> int:
    settings = get_settings()
    db = DatabaseManager(settings)
    try:
        async with db.session_factory() as session:
            match, created = await ensure_demo_match(
                session,
                match_id=settings.demo_match_id,
                overs_per_innings=settings.demo_overs_per_innings,
                interval_ms=settings.demo_simulator_interval_ms,
                enable_simulator=enable or settings.demo_simulator_enabled,
            )
            if created:
                print(
                    f"Seeded demo match '{match.id}' "
                    f"(overs={match.overs_per_innings}, "
                    f"simulator_enabled={match.simulator_enabled}, "
                    f"interval_ms={match.simulator_interval_ms})."
                )
            else:
                print(
                    f"Demo match '{match.id}' already exists "
                    f"(cycle={match.current_cycle}, innings={match.current_innings_number}, "
                    f"seq={match.current_seq}, simulator_enabled={match.simulator_enabled}); "
                    "no state overwritten."
                )

            if reset_cycle:
                reset_match, new_innings = await reset_match_cycle(session, match.id)
                print(
                    f"Explicitly rolled over '{reset_match.id}' to "
                    f"cycle={reset_match.current_cycle} "
                    f"(batting_first='{new_innings.batting_team}', "
                    f"preserved seq={reset_match.current_seq})."
                )
        return 0
    finally:
        await db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently seed the canonical Krikbuzz demo match."
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Enable simulator_enabled=true when creating a new demo match.",
    )
    parser.add_argument(
        "--reset-cycle",
        action="store_true",
        help="Explicitly advance the demo match to the next cycle while preserving monotonic seq.",
    )
    args = parser.parse_args()
    return asyncio.run(_run_cli(enable=args.enable, reset_cycle=args.reset_cycle))


if __name__ == "__main__":
    raise SystemExit(main())
