"""Integration tests for PostgreSQL users table constraints, concurrency, and migrations."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.auth.models import User
from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.security import PasswordService
from app.main import create_app

_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
)


async def _ensure_pg_or_skip() -> DatabaseManager:
    settings = Settings(_env_file=None, environment="test", database_url=_DB_URL)
    db = DatabaseManager(settings)
    health = await db.check_health()
    if not health.ok:
        await db.dispose()
        pytest.skip("PostgreSQL not reachable in this environment")
    return db


@pytest.mark.integration
async def test_users_table_constraints_enforced_by_postgres() -> None:
    db = await _ensure_pg_or_skip()
    tag = uuid.uuid4().hex[:8]
    base_email = f"constraint-{tag}@example.com"
    pwd_hash = await PasswordService(memory_cost_kib=16384).hash_password("ValidPass!123")

    try:
        # 1. Valid user creation & retrieval
        async with db.session_factory() as session:
            user = User(
                email=base_email,
                name="Constraint Tester",
                password_hash=pwd_hash,
                role="fan",
                is_active=True,
            )
            session.add(user)
            await session.commit()
            stored = await session.scalar(select(User).where(User.email == base_email))
            assert stored is not None
            assert stored.password_hash.startswith("$argon2id$")
            assert stored.role == "fan"
            assert stored.created_at is not None
            assert stored.updated_at is not None

        # 2. Duplicate email rejected by DB UNIQUE constraint
        async with db.session_factory() as session:
            session.add(User(email=base_email, name="Dup", password_hash=pwd_hash, role="fan"))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # 3. Uppercase / whitespace email rejected directly by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        "INSERT INTO users (email, name, password_hash, role) "
                        "VALUES (:email, :name, :hash, 'fan')"
                    ),
                    {"email": f"UPPER-{tag}@example.com", "name": "Bad Email", "hash": pwd_hash},
                )
                await session.commit()
            await session.rollback()

        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        "INSERT INTO users (email, name, password_hash, role) "
                        "VALUES (:email, :name, :hash, 'fan')"
                    ),
                    {"email": f" padded-{tag}@example.com ", "name": "Bad Email", "hash": pwd_hash},
                )
                await session.commit()
            await session.rollback()

        # 4. Invalid role rejected by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        "INSERT INTO users (email, name, password_hash, role) "
                        "VALUES (:email, :name, :hash, 'superadmin')"
                    ),
                    {"email": f"badrole-{tag}@example.com", "name": "Bad Role", "hash": pwd_hash},
                )
                await session.commit()
            await session.rollback()

        # 5. Blank name rejected by CHECK constraint
        async with db.session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    text(
                        "INSERT INTO users (email, name, password_hash, role) "
                        "VALUES (:email, '   ', :hash, 'fan')"
                    ),
                    {"email": f"blankname-{tag}@example.com", "hash": pwd_hash},
                )
                await session.commit()
            await session.rollback()
    finally:
        async with db.session_factory() as session:
            await session.execute(delete(User).where(User.email.like(f"%-{tag}@example.com")))
            await session.commit()
        await db.dispose()


@pytest.mark.integration
async def test_concurrent_duplicate_signup_returns_one_201_and_rest_409() -> None:
    db = await _ensure_pg_or_skip()
    await db.dispose()

    tag = uuid.uuid4().hex[:8]
    email = f"race-{tag}@example.com"
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=_DB_URL,
        jwt_secret="integration-test-jwt-secret-key-at-least-32-chars",
        argon2_memory_cost_kib=16384,
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            responses = await asyncio.gather(
                *[
                    client.post(
                        "/api/auth/signup",
                        json={
                            "email": email.upper() if i % 2 else email,
                            "password": "RaceConditionPassword1!",
                            "name": f"Racer {i}",
                        },
                    )
                    for i in range(5)
                ]
            )
        statuses = sorted(r.status_code for r in responses)
        assert statuses == [201, 409, 409, 409, 409]
    finally:
        async with app.state.db.session_factory() as session:
            await session.execute(delete(User).where(User.email == email))
            await session.commit()
        await app.state.db.dispose()
