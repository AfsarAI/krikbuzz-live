"""End-to-end API contract and RBAC tests for M1 authentication against PostgreSQL."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, update

from app.auth.models import User
from app.core.config import Settings
from app.core.security import JWT_ALGORITHM, PasswordService
from app.main import create_app

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)
_TEST_JWT_SECRET = "auth-contract-test-secret-with-plenty-of-entropy-42"


async def _build_app_or_skip(*, rate_limit_enabled: bool = False, login_limit: int = 15):
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret=_TEST_JWT_SECRET,
        jwt_access_token_expire_minutes=60,
        argon2_memory_cost_kib=16384,
        rate_limit_enabled=rate_limit_enabled,
        auth_login_rate_limit=login_limit,
        auth_signup_rate_limit=login_limit,
    )
    app = create_app(settings)
    probe = await app.state.db.check_health()
    if not probe.ok:
        await app.state.db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return app


@pytest.mark.integration
async def test_signup_login_me_and_duplicate_normalization() -> None:
    app = await _build_app_or_skip()
    tag = uuid.uuid4().hex[:8]
    raw_email = f"  Fan.User+{tag}@Example.COM  "
    normalized_email = f"fan.user+{tag}@example.com"
    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Public signup ignores any attempt to inject role="admin"
            signup_res = await client.post(
                "/api/auth/signup",
                json={
                    "email": raw_email,
                    "password": "CricketFanPassword!1",
                    "name": "  Virat Fan  ",
                    "role": "admin",
                },
            )
            assert signup_res.status_code == 201
            signup_body = signup_res.json()
            assert set(signup_body.keys()) == {"token", "user"}
            assert signup_body["user"]["email"] == normalized_email
            assert signup_body["user"]["name"] == "Virat Fan"
            assert signup_body["user"]["role"] == "fan"
            assert signup_body["user"]["is_active"] is True
            assert "password_hash" not in signup_body["user"]
            assert "password" not in signup_body["user"]

            # 2. Duplicate registration with different casing returns 409
            dup_res = await client.post(
                "/api/auth/signup",
                json={
                    "email": normalized_email.upper(),
                    "password": "AnotherPassword!2",
                    "name": "Duplicate Attempt",
                },
            )
            assert dup_res.status_code == 409
            assert dup_res.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

            # 3. Login works with original mixed-case email
            login_res = await client.post(
                "/api/auth/login",
                json={
                    "email": f"FAN.USER+{tag}@example.com",
                    "password": "CricketFanPassword!1",
                },
            )
            assert login_res.status_code == 200
            login_body = login_res.json()
            assert set(login_body.keys()) == {"token", "user"}
            assert "password_hash" not in login_body["user"]
            token = login_body["token"]

            # 4. Authenticated /api/auth/me returns public user matching signup
            me_res = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert me_res.status_code == 200
            assert me_res.json()["id"] == signup_body["user"]["id"]
            assert me_res.json()["role"] == "fan"
            assert "password_hash" not in me_res.json()

            # 5. Wrong password and unknown email return identical generic 401
            bad_pw = await client.post(
                "/api/auth/login",
                json={"email": normalized_email, "password": "WrongPassword!"},
            )
            unknown = await client.post(
                "/api/auth/login",
                json={"email": f"missing-{tag}@example.com", "password": "WrongPassword!"},
            )
            assert bad_pw.status_code == 401
            assert unknown.status_code == 401
            assert bad_pw.json()["detail"] == unknown.json()["detail"]
            assert bad_pw.headers["www-authenticate"] == "Bearer"
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(User).where(User.email == normalized_email))
            await session.commit()
        await app.state.db.dispose()


@pytest.mark.integration
async def test_auth_validation_and_bad_tokens_rejected() -> None:
    app = await _build_app_or_skip()
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Missing required fields
            assert (await client.post("/api/auth/signup", json={})).status_code == 422
            # Malformed email
            assert (
                await client.post(
                    "/api/auth/signup",
                    json={"email": "not-an-email", "password": "ValidPassword1", "name": "Fan"},
                )
            ).status_code == 422
            # Short / blank password
            assert (
                await client.post(
                    "/api/auth/signup",
                    json={"email": "short@example.com", "password": "short", "name": "Fan"},
                )
            ).status_code == 422
            assert (
                await client.post(
                    "/api/auth/signup",
                    json={"email": "blank@example.com", "password": "        ", "name": "Fan"},
                )
            ).status_code == 422
            # Password matching email
            assert (
                await client.post(
                    "/api/auth/signup",
                    json={"email": "same@example.com", "password": "same@example.com", "name": "F"},
                )
            ).status_code == 422

            # Missing bearer token
            assert (await client.get("/api/auth/me")).status_code == 401
            assert (await client.get("/api/admin/status")).status_code == 401

            # Invalid bearer token
            bad_res = await client.get(
                "/api/auth/me",
                headers={"Authorization": "Bearer totally.invalid.token"},
            )
            assert bad_res.status_code == 401

            # Expired bearer token
            now = datetime.now(UTC)
            expired_token = jwt.encode(
                {
                    "sub": str(uuid.uuid4()),
                    "role": "fan",
                    "iat": int((now - timedelta(hours=2)).timestamp()),
                    "exp": int((now - timedelta(minutes=5)).timestamp()),
                },
                _TEST_JWT_SECRET,
                algorithm=JWT_ALGORITHM,
            )
            exp_res = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {expired_token}"},
            )
            assert exp_res.status_code == 401
            assert exp_res.json()["error"]["code"] == "TOKEN_EXPIRED"
    finally:
        await app.state.db.dispose()


@pytest.mark.integration
async def test_rbac_fan_denied_admin_allowed_and_revocation_is_immediate() -> None:
    app = await _build_app_or_skip()
    tag = uuid.uuid4().hex[:8]
    fan_email = f"fan-{tag}@example.com"
    admin_email = f"admin-{tag}@example.com"
    transport = ASGITransport(app=app)

    try:
        # Provision admin directly via ORM (never via public signup)
        pwd_hash = await PasswordService(memory_cost_kib=16384).hash_password("AdminSecretPass!99")
        async with app.state.db.session_factory() as session:
            session.add(
                User(
                    email=admin_email,
                    name="Match Admin",
                    password_hash=pwd_hash,
                    role="admin",
                    is_active=True,
                )
            )
            await session.commit()

        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Fan signup & RBAC denial on admin endpoint
            fan_res = await client.post(
                "/api/auth/signup",
                json={"email": fan_email, "password": "FanSecretPassword!1", "name": "Fan User"},
            )
            assert fan_res.status_code == 201
            fan_token = fan_res.json()["token"]
            assert (
                await client.get(
                    "/api/admin/status",
                    headers={"Authorization": f"Bearer {fan_token}"},
                )
            ).status_code == 403

            # Admin login & access granted
            admin_login = await client.post(
                "/api/auth/login",
                json={"email": admin_email, "password": "AdminSecretPass!99"},
            )
            assert admin_login.status_code == 200
            admin_token = admin_login.json()["token"]
            admin_status = await client.get(
                "/api/admin/status",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert admin_status.status_code == 200
            assert admin_status.json()["role"] == "admin"
            assert admin_status.json()["email"] == admin_email
            assert admin_status.json()["database_status"] == "ok"
            assert admin_status.json()["simulator_status"] == "not_configured"

            # Demoting admin in DB immediately blocks access even with previously issued admin JWT
            async with app.state.db.session_factory() as session:
                await session.execute(
                    update(User).where(User.email == admin_email).values(role="fan")
                )
                await session.commit()

            demoted_res = await client.get(
                "/api/admin/status",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert demoted_res.status_code == 403

            # Disabling fan account immediately invalidates existing JWT on /api/auth/me
            async with app.state.db.session_factory() as session:
                await session.execute(
                    update(User).where(User.email == fan_email).values(is_active=False)
                )
                await session.commit()

            disabled_me = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {fan_token}"},
            )
            assert disabled_me.status_code == 401

            disabled_login = await client.post(
                "/api/auth/login",
                json={"email": fan_email, "password": "FanSecretPassword!1"},
            )
            assert disabled_login.status_code == 403
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(User).where(User.email.in_([fan_email, admin_email])))
            await session.commit()
        await app.state.db.dispose()


@pytest.mark.integration
async def test_login_rate_limit_returns_429_with_retry_after() -> None:
    app = await _build_app_or_skip(rate_limit_enabled=True, login_limit=2)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            payload = {"email": "nobody@example.com", "password": "wrong-password"}
            assert (await client.post("/api/auth/login", json=payload)).status_code == 401
            assert (await client.post("/api/auth/login", json=payload)).status_code == 401
            limited = await client.post("/api/auth/login", json=payload)
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "RATE_LIMITED"
            assert int(limited.headers["Retry-After"]) >= 1
    finally:
        await app.state.db.dispose()
