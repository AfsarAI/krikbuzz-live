"""Canonical demo match configuration and team squads shared by seeding and simulator."""

from __future__ import annotations

from dataclasses import dataclass

DEMO_MATCH_ID = "demo"
DEMO_MATCH_TITLE = "IND XI vs AUS XI — Demo T10"
DEMO_TEAM_A = "IND XI"
DEMO_TEAM_B = "AUS XI"


@dataclass(frozen=True, slots=True)
class TeamSquad:
    """Batting order, bowling rotation, and fielding roster for a simulated team."""

    name: str
    batters: tuple[str, ...]
    bowlers: tuple[str, ...]
    wicketkeeper: str


IND_XI = TeamSquad(
    name=DEMO_TEAM_A,
    batters=(
        "R. Sharma",
        "Y. Jaiswal",
        "V. Kohli",
        "S. Yadav",
        "H. Pandya",
        "R. Pant",
        "R. Jadeja",
        "A. Patel",
        "J. Bumrah",
        "M. Shami",
        "A. Singh",
    ),
    bowlers=("J. Bumrah", "M. Shami", "A. Singh", "H. Pandya", "R. Jadeja", "A. Patel"),
    wicketkeeper="R. Pant",
)

AUS_XI = TeamSquad(
    name=DEMO_TEAM_B,
    batters=(
        "T. Head",
        "M. Marsh",
        "S. Smith",
        "G. Maxwell",
        "M. Stoinis",
        "J. Inglis",
        "T. David",
        "P. Cummins",
        "M. Starc",
        "A. Zampa",
        "J. Hazlewood",
    ),
    bowlers=("M. Starc", "J. Hazlewood", "P. Cummins", "G. Maxwell", "A. Zampa", "M. Stoinis"),
    wicketkeeper="J. Inglis",
)

DEFAULT_SQUADS: dict[str, TeamSquad] = {
    IND_XI.name: IND_XI,
    AUS_XI.name: AUS_XI,
}


def get_squad_for_team(team_name: str, *, fallback_prefix: str = "Player") -> TeamSquad:
    """Return canonical squad for a known team or synthesize a deterministic 11-player XI."""
    existing = DEFAULT_SQUADS.get(team_name)
    if existing is not None:
        return existing
    tag = team_name.strip() or fallback_prefix
    batters = tuple(f"{tag} Batter {i}" for i in range(1, 12))
    bowlers = batters[6:11] + (batters[5],)
    return TeamSquad(name=tag, batters=batters, bowlers=bowlers, wicketkeeper=batters[5])
