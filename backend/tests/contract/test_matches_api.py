"""API contract tests for M2 matches, balls replay (`since`), and scoreboard endpoints."""

from __future__ import annotations

import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.config import Settings
from app.main import create_app
from app.matches.models import Delivery, Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)


async def _build_app_or_skip():
    settings = Settings(_env_file=None, environment="test", database_url=_DB_URL)
    app = create_app(settings)
    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return app


@pytest.mark.integration
async def test_matches_balls_since_and_scoreboard_contract() -> None:
    app = await _build_app_or_skip()
    match_id = f"m2-api-{uuid.uuid4().hex[:8]}"
    transport = ASGITransport(app=app)
    try:
        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="IND XI vs AUS XI — Contract Test",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=2,
            )

        # Record 8 deliveries: wide starts over 1, 6 legal balls finish over 1, 1 wide starts over 2
        scripted = [
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", extras_type="wide", extra_runs=1),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=4),
            DeliveryInput("R. Sharma", "V. Kohli", "M. Starc", batter_runs=1),
            DeliveryInput("V. Kohli", "R. Sharma", "M. Starc", extras_type="leg_bye", extra_runs=2),
            DeliveryInput(
                "V. Kohli",
                "R. Sharma",
                "M. Starc",
                batter_runs=0,
                is_wicket=True,
                wicket_type="caught",
                dismissed_batter="V. Kohli",
                fielder="G. Maxwell",
                incoming_batter="S. Gill",
            ),
            DeliveryInput("S. Gill", "R. Sharma", "M. Starc", batter_runs=6),
            DeliveryInput("S. Gill", "R. Sharma", "M. Starc", batter_runs=0),
            DeliveryInput(
                "R. Sharma", "S. Gill", "P. Cummins", extras_type="no_ball", extra_runs=1
            ),
        ]
        async with app.state.db.session_factory() as session:
            for cmd in scripted:
                await record_delivery(session, match_id, cmd)

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. GET /api/matches
            matches_res = await client.get("/api/matches")
            assert matches_res.status_code == 200
            matches_body = matches_res.json()
            assert "matches" in matches_body
            target = next(m for m in matches_body["matches"] if m["id"] == match_id)
            assert target["status"] == "live"
            assert target["current_seq"] == 8
            assert target["current_innings"] == 1
            assert target["open_prediction_over"] is None  # over 2 started in a 2-over match
            sb = target["scoreboard"]
            assert sb["runs"] == 15  # 1+4+1+2+0+6+0+1
            assert sb["wickets"] == 1
            assert sb["legal_balls"] == 6
            assert sb["overs"] == "1.0"
            assert sb["run_rate"] == 15.0

            # 2. GET /api/matches/:id
            detail_res = await client.get(f"/api/matches/{match_id}")
            assert detail_res.status_code == 200
            assert len(detail_res.json()["innings_list"]) == 1

            # 3. GET /api/matches/:id/balls?since=0
            all_balls_res = await client.get(f"/api/matches/{match_id}/balls?since=0")
            assert all_balls_res.status_code == 200
            all_body = all_balls_res.json()
            assert [b["seq"] for b in all_body["balls"]] == [1, 2, 3, 4, 5, 6, 7, 8]
            assert all_body["has_more"] is False
            assert all_body["latest_seq"] == 8
            assert all_body["earliest_available_seq"] == 1
            assert all_body["history_truncated"] is False

            # First wide keeps overs_display at 0.0 and legal_ball_number null
            assert all_body["balls"][0]["is_legal"] is False
            assert all_body["balls"][0]["legal_ball_number"] is None
            assert all_body["balls"][0]["overs_display"] == "0.0"
            assert all_body["balls"][6]["overs_display"] == "1.0"
            assert all_body["balls"][7]["over"] == 2
            assert all_body["balls"][7]["delivery_in_over"] == 1
            assert all_body["balls"][7]["is_legal"] is False

            # 4. `since` filtering + pagination
            since_res = await client.get(f"/api/matches/{match_id}/balls?since=5&limit=2")
            assert since_res.status_code == 200
            since_body = since_res.json()
            assert [b["seq"] for b in since_body["balls"]] == [6, 7]
            assert since_body["has_more"] is True

            tail_res = await client.get(f"/api/matches/{match_id}/balls?since=8")
            assert tail_res.status_code == 200
            assert tail_res.json()["balls"] == []
            assert tail_res.json()["has_more"] is False

            # 5. GET /api/matches/:id/scoreboard
            board_res = await client.get(f"/api/matches/{match_id}/scoreboard")
            assert board_res.status_code == 200
            board = board_res.json()
            assert board["runs"] == 15
            assert board["wickets"] == 1
            assert board["overs"] == "1.0"
            assert board["extras"] == {
                "total": 4,
                "wides": 1,
                "no_balls": 1,
                "byes": 0,
                "leg_byes": 2,
                "penalties": 0,
            }
            assert len(board["overs_summary"]) == 2
            assert board["overs_summary"][0]["over"] == 1
            assert board["overs_summary"][0]["runs"] == 14
            assert board["overs_summary"][0]["is_complete"] is True
            assert board["overs_summary"][1]["over"] == 2
            assert board["overs_summary"][1]["runs"] == 1
            assert board["overs_summary"][1]["is_complete"] is False
            assert board["fall_of_wickets"][0]["batter"] == "V. Kohli"
            assert board["yet_to_bat"] == []  # non-demo match never fabricates squad names
            assert len(board["partnerships"]) == 2
            assert board["partnerships"][0]["is_active"] is False
            assert board["partnerships"][1]["is_active"] is True
            assert board["current_partnership"]["wicket_number"] == 2
            assert board["current_bowler"] == "P. Cummins"

            # 6. Simulate retention pruning -> history_truncated=True
            async with app.state.db.session_factory() as session:
                await session.execute(
                    delete(Delivery).where(Delivery.match_id == match_id, Delivery.seq <= 2)
                )
                await session.commit()
            trunc_res = await client.get(f"/api/matches/{match_id}/balls?since=1")
            assert trunc_res.status_code == 200
            assert trunc_res.json()["history_truncated"] is True
            assert trunc_res.json()["earliest_available_seq"] == 3
            assert [b["seq"] for b in trunc_res.json()["balls"]][:2] == [3, 4]
            trunc_zero = await client.get(f"/api/matches/{match_id}/balls?since=0")
            assert trunc_zero.status_code == 200
            assert trunc_zero.json()["history_truncated"] is True
            trunc_exact = await client.get(f"/api/matches/{match_id}/balls?since=2")
            assert trunc_exact.status_code == 200
            assert trunc_exact.json()["history_truncated"] is False

            # 7. Error contracts
            assert (await client.get("/api/matches/does-not-exist")).status_code == 404
            assert (await client.get("/api/matches/does-not-exist/balls")).status_code == 404
            assert (await client.get("/api/matches/does-not-exist/scoreboard")).status_code == 404
            assert (await client.get(f"/api/matches/{match_id}/balls?since=-1")).status_code == 422
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await app.state.db.dispose()


@pytest.mark.integration
async def test_open_prediction_over_advances_after_wide_starts_over() -> None:
    app = await _build_app_or_skip()
    match_id = f"m2-pred-{uuid.uuid4().hex[:8]}"
    transport = ASGITransport(app=app)
    try:
        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Open Over Test",
                team_a="IND XI",
                team_b="PAK XI",
                overs_per_innings=5,
            )

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            before = await client.get(f"/api/matches/{match_id}")
            assert before.json()["open_prediction_over"] == 1

            async with app.state.db.session_factory() as session:
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput("A", "B", "P", extras_type="wide", extra_runs=1),
                )

            after_wide = await client.get(f"/api/matches/{match_id}")
            assert after_wide.json()["scoreboard"]["legal_balls"] == 0
            assert after_wide.json()["open_prediction_over"] == 2
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.commit()
        await app.state.db.dispose()
