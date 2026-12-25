"""API contract tests for admin-only POST /api/matches/{id}/simulate."""

from __future__ import annotations

import json
import logging
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.auth.models import User
from app.core.config import Settings
from app.core.security import PasswordService
from app.main import create_app
from app.matches.models import Match
from app.matches.service import create_match

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_TEST_SECRET = "simulate-api-test-secret-with-plenty-of-entropy-99"


async def _build_app_or_skip():
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_SECRET,
        argon2_memory_cost_kib=16384,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return app


@pytest.mark.integration
async def test_simulate_rbac_and_all_control_actions(caplog: pytest.LogCaptureFixture) -> None:
    root_logger = logging.getLogger()
    saved_handlers = list(root_logger.handlers)
    saved_level = root_logger.level
    app = await _build_app_or_skip()
    if caplog.handler not in root_logger.handlers:
        root_logger.addHandler(caplog.handler)
    tag = uuid.uuid4().hex[:8]
    demo_id = f"sim-api-{tag}"
    non_demo_id = f"sim-fixed-{tag}"
    fan_email = f"fan-{tag}@example.com"
    admin_email = f"admin-{tag}@example.com"
    published: list[tuple[int | None, str]] = []
    app.state.broker.subscribe(demo_id, lambda seq, raw: published.append((seq, raw)))

    transport = ASGITransport(app=app)
    try:
        pwd_hash = await PasswordService(memory_cost_kib=16384).hash_password("AdminPass!123")
        async with app.state.db.session_factory() as session:
            admin_user = User(
                email=admin_email,
                name="Admin User",
                password_hash=pwd_hash,
                role="admin",
                is_active=True,
            )
            session.add(admin_user)
            await session.commit()
            await session.refresh(admin_user)
            admin_user_id = str(admin_user.id)
            await create_match(
                session,
                match_id=demo_id,
                title="Demo Control Test",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=2,
                is_demo=True,
            )
            await create_match(
                session,
                match_id=non_demo_id,
                title="Non-Demo Match",
                team_a="IND XI",
                team_b="ENG XI",
                overs_per_innings=2,
                is_demo=False,
            )

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Anonymous caller -> 401
            assert (await client.post(f"/api/matches/{demo_id}/simulate")).status_code == 401

            # 2. Fan caller -> 403
            fan_signup = await client.post(
                "/api/auth/signup",
                json={"email": fan_email, "password": "FanPassword!123", "name": "Fan"},
            )
            fan_token = fan_signup.json()["token"]
            assert (
                await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers={"Authorization": f"Bearer {fan_token}"},
                )
            ).status_code == 403

            # 3. Admin login
            admin_login = await client.post(
                "/api/auth/login",
                json={"email": admin_email, "password": "AdminPass!123"},
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

            with caplog.at_level(logging.INFO, logger="app.simulator.router"):
                # 4. Empty body defaults to step
                step1 = await client.post(f"/api/matches/{demo_id}/simulate", headers=admin_headers)
                assert step1.status_code == 200
                assert step1.json()["action"] == "step"
                assert step1.json()["current_seq"] == 1
                assert step1.json()["ball"]["seq"] == 1
                assert len(published) == 1

                # 5. Deterministic outcome step (wide)
                step2 = await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "step", "outcome": {"extras_type": "wide", "extra_runs": 1}},
                )
                assert step2.status_code == 200
                assert step2.json()["ball"]["is_legal"] is False
                assert step2.json()["current_seq"] == 2

                # 6. start / pause / resume / speed
                res_start = await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "start"},
                )
                assert res_start.status_code == 200
                assert res_start.json()["simulator_enabled"] is True

                res_pause = await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "pause"},
                )
                assert res_pause.status_code == 200
                assert res_pause.json()["simulator_enabled"] is False

                res_resume = await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "resume"},
                )
                assert res_resume.status_code == 200
                assert res_resume.json()["simulator_enabled"] is True

                res_speed = await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "speed", "interval_ms": 1500},
                )
                assert res_speed.status_code == 200
                assert res_speed.json()["simulator_interval_ms"] == 1500

            audit_entries = [
                json.loads(record.getMessage().removeprefix("admin_simulate_action "))
                for record in caplog.records
                if record.name == "app.simulator.router"
                and record.getMessage().startswith("admin_simulate_action ")
            ]
            assert any(
                entry["admin_user_id"] == admin_user_id
                and entry["match_id"] == demo_id
                and entry["action"] == "speed"
                and entry["interval_ms"] == 1500
                and entry["cycle"] == 1
                and entry["current_seq"] == 2
                for entry in audit_entries
            )

            # Invalid speed requests -> 422
            assert (
                await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "speed"},
                )
            ).status_code == 422
            assert (
                await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "speed", "interval_ms": 100},
                )
            ).status_code == 422

            # Overlong fielder (>100 chars) and overlong match_id (>64 chars) -> 422
            assert (
                await client.post(
                    f"/api/matches/{demo_id}/simulate",
                    headers=admin_headers,
                    json={
                        "action": "step",
                        "outcome": {
                            "is_wicket": True,
                            "wicket_type": "caught",
                            "fielder": "F" * 101,
                        },
                    },
                )
            ).status_code == 422
            assert (
                await client.post(
                    f"/api/matches/{'m' * 65}/simulate",
                    headers=admin_headers,
                )
            ).status_code == 422

            # 7. reset on demo advances cycle and preserves monotonic seq
            res_reset = await client.post(
                f"/api/matches/{demo_id}/simulate",
                headers=admin_headers,
                json={"action": "reset"},
            )
            assert res_reset.status_code == 200
            assert res_reset.json()["cycle"] == 2
            assert res_reset.json()["current_seq"] == 2

            # reset on non-demo -> 409; unknown match -> 404 without leaking _step_locks
            assert (
                await client.post(
                    f"/api/matches/{non_demo_id}/simulate",
                    headers=admin_headers,
                    json={"action": "reset"},
                )
            ).status_code == 409
            assert (
                await client.post(
                    "/api/matches/missing-match/simulate",
                    headers=admin_headers,
                )
            ).status_code == 404
            assert (
                await client.post(
                    "/api/matches/missing-match-reset/simulate",
                    headers=admin_headers,
                    json={"action": "reset"},
                )
            ).status_code == 404
            assert "missing-match" not in app.state.simulator._step_locks
            assert "missing-match-reset" not in app.state.simulator._step_locks
            assert demo_id not in app.state.simulator._step_locks
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(Match).where(Match.id.in_([demo_id, non_demo_id])))
            await session.execute(delete(User).where(User.email.in_([fan_email, admin_email])))
            await session.commit()
        await app.state.db.dispose()
        root_logger.handlers[:] = saved_handlers
        root_logger.setLevel(saved_level)
