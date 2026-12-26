"""API contract, auth, validation, rate-limit, IDOR, and privacy tests for M4 routes."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.auth.models import User
from app.core.config import Settings
from app.core.security import JWT_ALGORITHM, create_access_token
from app.main import create_app
from app.matches.models import Match
from app.matches.scoring import DeliveryInput
from app.matches.service import create_match, record_delivery, reset_match_cycle
from app.predictions.models import Prediction

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_TEST_JWT_KEY = "m4-api-contract-signing-key-with-plenty-entropy-987654"
_DUMMY_HASH = "$argon2id$v=19$m=65536,t=3,p=4$dGVzdHNhbHQ$dGVzdGhhc2g"
_FORBIDDEN_PUBLIC_KEYS = {"email", "password_hash", "role", "is_active", "bucket"}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_expired_token(user_id: uuid.UUID, role: str = "fan") -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "role": role,
        "iat": int((now - timedelta(hours=2)).timestamp()),
        "exp": int((now - timedelta(hours=1)).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, _TEST_JWT_KEY, algorithm=JWT_ALGORITHM)


def _assert_no_forbidden_keys(payload: Any) -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            assert key not in _FORBIDDEN_PUBLIC_KEYS, f"Forbidden key leaked: {key}"
            _assert_no_forbidden_keys(value)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_forbidden_keys(item)


async def _build_app_or_skip(*, rate_limit_enabled: bool = True):
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_JWT_KEY,
        rate_limit_enabled=rate_limit_enabled,
        demo_simulator_enabled=False,
    )
    app = create_app(settings)
    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return app


async def _seed_user(app, *, email: str, name: str, role: str = "fan", is_active: bool = True):
    async with app.state.db.session_factory() as session:
        user = User(
            email=email,
            name=name,
            password_hash=_DUMMY_HASH,
            role=role,
            is_active=is_active,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def _cleanup(app, match_ids: list[str], user_ids: list[uuid.UUID]) -> None:
    async with app.state.db.session_factory() as session:
        if match_ids:
            await session.execute(delete(Match).where(Match.id.in_(match_ids)))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()
    await app.state.db.dispose()


@pytest.mark.integration
async def test_predictions_validation_auth_idor_and_privacy_contracts() -> None:
    app = await _build_app_or_skip(rate_limit_enabled=False)
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-api-{tag}"
    user_ids: list[uuid.UUID] = []
    transport = ASGITransport(app=app)
    try:
        fan1 = await _seed_user(app, email=f"fan1-{tag}@example.invalid", name="Fan One")
        fan2 = await _seed_user(app, email=f"fan2-{tag}@example.invalid", name="Fan Two")
        pending_fan = await _seed_user(
            app, email=f"pend-{tag}@example.invalid", name="Pending Only"
        )
        admin = await _seed_user(
            app, email=f"adm-{tag}@example.invalid", name="Admin Predictor", role="admin"
        )
        disabled = await _seed_user(
            app, email=f"off-{tag}@example.invalid", name="Disabled Fan", is_active=False
        )
        user_ids = [fan1.id, fan2.id, pending_fan.id, admin.id, disabled.id]

        fan1_tok = create_access_token(
            user_id=fan1.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        fan2_tok = create_access_token(
            user_id=fan2.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        pending_tok = create_access_token(
            user_id=pending_fan.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        admin_tok = create_access_token(
            user_id=admin.id, role="admin", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        disabled_tok = create_access_token(
            user_id=disabled.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        expired_tok = _make_expired_token(fan1.id, role="fan")

        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="M4 API Contract Match",
                team_a="IND XI",
                team_b="AUS XI",
                overs_per_innings=10,
                is_demo=True,
            )

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Auth failures -> 401 on POST & /predictions/me; anonymous /leaderboard -> 200.
            bad_auth_headers: list[dict[str, str]] = [
                {},
                {"Authorization": "Basic abc123"},
                _bearer("not.a.jwt"),
                _bearer(expired_tok),
                _bearer(disabled_tok),
            ]
            for headers in bad_auth_headers:
                post_res = await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=headers,
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                )
                assert post_res.status_code == 401
                me_res = await client.get(
                    f"/api/matches/{match_id}/predictions/me",
                    headers=headers,
                )
                assert me_res.status_code == 401

            anon_lb = await client.get(f"/api/matches/{match_id}/leaderboard")
            assert anon_lb.status_code == 200
            assert anon_lb.json() == {
                "match_id": match_id,
                "scope": "cumulative",
                "cycle": None,
                "total_ranked": 0,
                "limit": 50,
                "offset": 0,
                "leaderboard": [],
            }

            # 2. Validation -> 422
            bad_payloads: list[dict[str, Any]] = [
                {"innings": 1, "over": 1, "bucket": "0-6"},
                {"innings": 1, "over": 1, "bucket": "12+"},
                {"innings": 1, "over": 0, "bucket": "0-5"},
                {"innings": 1, "over": 11, "bucket": "0-5"},  # exceeds overs_per_innings=10
                {"innings": 1, "over": 51, "bucket": "0-5"},
                {"innings": 1, "over": True, "bucket": "0-5"},
                {"innings": 1, "over": 1.5, "bucket": "0-5"},
                {"innings": 1, "over": "1", "bucket": "0-5"},
                {"innings": 3, "over": 1, "bucket": "0-5"},
                {"innings": 0, "over": 1, "bucket": "0-5"},
                {"innings": True, "over": 1, "bucket": "0-5"},
                {"innings": 1, "over": 1, "bucket": "0-5", "cycle": 0},
                {"innings": 1, "over": 1, "bucket": "0-5", "cycle": True},
                {"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1.5},
            ]
            for payload in bad_payloads:
                res = await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=_bearer(fan1_tok),
                    json=payload,
                )
                assert res.status_code == 422, f"Expected 422 for {payload}, got {res.status_code}"

            long_match_id = "m" * 65
            assert (
                await client.post(
                    f"/api/matches/{long_match_id}/predictions",
                    headers=_bearer(fan1_tok),
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                )
            ).status_code == 422
            assert (
                await client.get(
                    f"/api/matches/{long_match_id}/predictions/me",
                    headers=_bearer(fan1_tok),
                )
            ).status_code == 422
            assert (
                await client.get(f"/api/matches/{long_match_id}/leaderboard")
            ).status_code == 422

            # Bounded limit/offset/query validation.
            for qs in ("limit=0", "limit=101", "offset=-1", "offset=1001", "cycle=0"):
                assert (
                    await client.get(f"/api/matches/{match_id}/leaderboard?{qs}")
                ).status_code == 422
            for qs in ("limit=0", "limit=101", "innings=3", "cycle=0", "status=invalid"):
                assert (
                    await client.get(
                        f"/api/matches/{match_id}/predictions/me?{qs}",
                        headers=_bearer(fan1_tok),
                    )
                ).status_code == 422

            # 3. IDOR: user_id in body is ignored; fan & admin can both predict.
            idor_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(fan1_tok),
                json={"innings": 1, "over": 1, "bucket": "6-10", "user_id": str(fan2.id)},
            )
            assert idor_res.status_code == 201
            pred_id = uuid.UUID(idor_res.json()["prediction"]["id"])
            async with app.state.db.session_factory() as session:
                row = await session.scalar(select(Prediction).where(Prediction.id == pred_id))
                assert row is not None
                assert row.user_id == fan1.id

            assert (
                await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=_bearer(fan2_tok),
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                )
            ).status_code == 201
            assert (
                await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=_bearer(admin_tok),
                    json={"innings": 1, "over": 1, "bucket": "11+"},
                )
            ).status_code == 201
            # pending_fan predicts Over 2 (remains pending when Over 1 settles).
            assert (
                await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=_bearer(pending_tok),
                    json={"innings": 1, "over": 2, "bucket": "0-5"},
                )
            ).status_code == 201

            # /predictions/me strictly scoped to caller even with spoofed user_id query param.
            fan2_me = await client.get(
                f"/api/matches/{match_id}/predictions/me?user_id={fan1.id}",
                headers=_bearer(fan2_tok),
            )
            assert fan2_me.status_code == 200
            assert len(fan2_me.json()["predictions"]) == 1
            assert fan2_me.json()["predictions"][0]["bucket"] == "0-5"
            assert fan2_me.json()["predictions"][0]["over"] == 1

            # Complete Over 1 (6 legal balls, 7 runs -> "6-10").
            for runs in (1, 1, 2, 1, 1, 1):
                async with app.state.db.session_factory() as session:
                    await record_delivery(
                        session,
                        match_id,
                        DeliveryInput("A", "B", "P", batter_runs=runs),
                    )

            # 4. Leaderboard privacy & bounded pagination.
            lb_res = await client.get(f"/api/matches/{match_id}/leaderboard?limit=2&offset=0")
            assert lb_res.status_code == 200
            lb_body = lb_res.json()
            _assert_no_forbidden_keys(lb_body)
            raw_text = lb_res.text
            assert "example.invalid" not in raw_text
            assert _DUMMY_HASH not in raw_text
            assert "Pending Only" not in raw_text
            assert lb_body["total_ranked"] == 3
            assert len(lb_body["leaderboard"]) == 2
            expected_entry_keys = {
                "rank",
                "user_id",
                "name",
                "points",
                "exact_hits",
                "adjacent_hits",
                "predictions_scored",
            }
            for entry in lb_body["leaderboard"]:
                assert set(entry.keys()) == expected_entry_keys
            assert lb_body["leaderboard"][0]["user_id"] == str(fan1.id)
            assert lb_body["leaderboard"][0]["points"] == 10

            lb_page2 = await client.get(f"/api/matches/{match_id}/leaderboard?limit=2&offset=2")
            assert lb_page2.status_code == 200
            assert lb_page2.json()["total_ranked"] == 3
            assert len(lb_page2.json()["leaderboard"]) == 1
            assert lb_page2.json()["leaderboard"][0]["rank"] == 3

            # 5. 404 for unknown match on all three routes.
            assert (
                await client.post(
                    "/api/matches/missing-m4/predictions",
                    headers=_bearer(fan1_tok),
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    "/api/matches/missing-m4/predictions/me",
                    headers=_bearer(fan1_tok),
                )
            ).status_code == 404
            assert (await client.get("/api/matches/missing-m4/leaderboard")).status_code == 404
    finally:
        await _cleanup(app, [match_id], user_ids)


@pytest.mark.integration
async def test_predictions_conflict_codes_and_cycle_guard() -> None:
    app = await _build_app_or_skip(rate_limit_enabled=False)
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-err-{tag}"
    user_ids: list[uuid.UUID] = []
    transport = ASGITransport(app=app)
    try:
        fan = await _seed_user(app, email=f"errfan-{tag}@example.invalid", name="Conflict Fan")
        user_ids = [fan.id]
        token = create_access_token(
            user_id=fan.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )

        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Conflict Matrix Match",
                team_a="IND XI",
                team_b="ENG XI",
                overs_per_innings=1,
                is_demo=True,
            )

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # CYCLE_CHANGED
            res_cycle = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 99},
            )
            assert res_cycle.status_code == 409
            assert res_cycle.json()["error"]["code"] == "CYCLE_CHANGED"

            # INNINGS_NOT_STARTED
            res_inn2 = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 2, "over": 1, "bucket": "0-5"},
            )
            assert res_inn2.status_code == 409
            assert res_inn2.json()["error"]["code"] == "INNINGS_NOT_STARTED"

            # First valid submission -> 201
            ok_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
            )
            assert ok_res.status_code == 201

            # DUPLICATE_PREDICTION
            dup_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "6-10", "cycle": 1},
            )
            assert dup_res.status_code == 409
            assert dup_res.json()["error"]["code"] == "DUPLICATE_PREDICTION"

            # Bowl a wide -> PREDICTION_LOCKED
            async with app.state.db.session_factory() as session:
                await record_delivery(
                    session,
                    match_id,
                    DeliveryInput("A", "B", "P", extras_type="wide", extra_runs=1),
                )
            locked_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "6-10"},
            )
            assert locked_res.status_code == 409
            assert locked_res.json()["error"]["code"] == "PREDICTION_LOCKED"

            # Finish innings 1 (6 legal balls) -> innings_break -> MATCH_NOT_LIVE
            for _ in range(6):
                async with app.state.db.session_factory() as session:
                    await record_delivery(
                        session, match_id, DeliveryInput("A", "B", "P", batter_runs=0)
                    )
            break_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 2, "over": 1, "bucket": "0-5"},
            )
            assert break_res.status_code == 409
            assert break_res.json()["error"]["code"] == "MATCH_NOT_LIVE"

            # Start innings 2 -> INNINGS_CLOSED for innings=1
            async with app.state.db.session_factory() as session:
                from app.matches.service import start_second_innings

                await start_second_innings(session, match_id)
            closed_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "0-5"},
            )
            assert closed_res.status_code == 409
            assert closed_res.json()["error"]["code"] == "INNINGS_CLOSED"

            # Reset cycle -> Cycle 1 token guard returns CYCLE_CHANGED.
            async with app.state.db.session_factory() as session:
                await reset_match_cycle(session, match_id)
            stale_cycle = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(token),
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
            )
            assert stale_cycle.status_code == 409
            assert stale_cycle.json()["error"]["code"] == "CYCLE_CHANGED"
    finally:
        await _cleanup(app, [match_id], user_ids)


@pytest.mark.integration
async def test_predictions_rate_limit_21st_post_returns_429_per_user() -> None:
    app = await _build_app_or_skip(rate_limit_enabled=True)
    tag = uuid.uuid4().hex[:8]
    match_id = f"m4-rl-{tag}"
    user_ids: list[uuid.UUID] = []
    transport = ASGITransport(app=app)
    try:
        fan1 = await _seed_user(app, email=f"rl1-{tag}@example.invalid", name="RL Fan 1")
        fan2 = await _seed_user(app, email=f"rl2-{tag}@example.invalid", name="RL Fan 2")
        user_ids = [fan1.id, fan2.id]
        tok1 = create_access_token(
            user_id=fan1.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )
        tok2 = create_access_token(
            user_id=fan2.id, role="fan", secret=_TEST_JWT_KEY, expires_minutes=15
        )

        async with app.state.db.session_factory() as session:
            await create_match(
                session,
                match_id=match_id,
                title="Rate Limit Match",
                team_a="IND XI",
                team_b="PAK XI",
                overs_per_innings=10,
            )

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            first = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(tok1),
                json={"innings": 1, "over": 1, "bucket": "0-5"},
            )
            assert first.status_code == 201

            # Remaining 19 attempts (duplicate 409s still count toward per-user 20/60s window).
            for _ in range(19):
                res = await client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=_bearer(tok1),
                    json={"innings": 1, "over": 1, "bucket": "0-5"},
                )
                assert res.status_code == 409

            blocked = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(tok1),
                json={"innings": 1, "over": 2, "bucket": "6-10"},
            )
            assert blocked.status_code == 429
            assert blocked.json()["error"]["code"] == "RATE_LIMITED"
            assert "retry-after" in {k.lower() for k in blocked.headers}
            assert int(blocked.headers["Retry-After"]) >= 1

            # Distinct user is unaffected.
            other_user_res = await client.post(
                f"/api/matches/{match_id}/predictions",
                headers=_bearer(tok2),
                json={"innings": 1, "over": 1, "bucket": "11+"},
            )
            assert other_user_res.status_code == 201
    finally:
        await _cleanup(app, [match_id], user_ids)
