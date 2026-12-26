"""PostgreSQL API + real WebSocket contract tests for M5 fan chat and moderation."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import uvicorn
import websockets
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.auth.models import User
from app.chat import router as chat_router_mod
from app.chat.models import ChatMessage
from app.core.config import Settings
from app.core.security import PasswordService, create_access_token
from app.main import create_app
from app.matches.models import Match
from app.matches.service import create_match

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://krikbuzz:krikbuzz_local_dev@localhost:5432/krikbuzz",
    ),
)
_TEST_JWT_SECRET = "test-chat-signing-secret-with-plenty-of-entropy-123456"


@contextlib.asynccontextmanager
async def _run_uvicorn_server(app: FastAPI) -> AsyncIterator[tuple[str, str]]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(64)
    sock.setblocking(False)
    port = sock.getsockname()[1]

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="critical",
        log_config=None,
        lifespan="on",
        ws="websockets-sansio",
    )
    server = uvicorn.Server(config)
    server.capture_signals = contextlib.nullcontext  # type: ignore[method-assign]
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("Uvicorn server exited before startup")
            await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10.0)
        sock.close()


async def _seed_match_and_users(
    app: FastAPI,
    match_id: str,
    count: int = 2,
) -> tuple[list[uuid.UUID], list[str]]:
    pw = PasswordService(memory_cost_kib=8192, max_concurrency=2)
    pw_hash = await pw.hash_password("chat-test-pass-123")
    user_ids: list[uuid.UUID] = []
    tokens: list[str] = []
    tag = uuid.uuid4().hex[:8]
    async with app.state.db.session_factory() as session:
        await create_match(
            session,
            match_id=match_id,
            title=f"Chat Test {tag}",
            team_a="IND XI",
            team_b="AUS XI",
            overs_per_innings=10,
        )
        for idx in range(count):
            user = User(
                email=f"chat-{tag}-{idx}@example.invalid",
                name=f"Chat Fan {idx}",
                password_hash=pw_hash,
                role="fan",
                is_active=True,
            )
            session.add(user)
            await session.flush()
            user_ids.append(user.id)
            tokens.append(
                create_access_token(
                    user_id=user.id,
                    role="fan",
                    secret=_TEST_JWT_SECRET,
                    expires_minutes=15,
                )
            )
        await session.commit()
    await app.state.db.dispose()
    return user_ids, tokens


async def _cleanup(app: FastAPI, match_id: str, user_ids: list[uuid.UUID]) -> None:
    async with app.state.db.session_factory() as session:
        await session.execute(delete(Match).where(Match.id == match_id))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()
    await app.state.db.dispose()


def _make_app(*, rate_limit_enabled: bool = True) -> FastAPI:
    return create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=TEST_DATABASE_URL,
            jwt_secret=_TEST_JWT_SECRET,
            demo_simulator_enabled=False,
            rate_limit_enabled=rate_limit_enabled,
            chat_moderation_provider="none",
            chat_rate_limit=5,
            chat_rate_window_seconds=10,
        )
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_chat_auth_moderation_broadcast_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(rate_limit_enabled=False)
    match_id = f"chat-ws-{uuid.uuid4().hex[:8]}"
    user_ids: list[uuid.UUID] = []
    try:
        user_ids, tokens = await _seed_match_and_users(app, match_id, count=2)
        async with contextlib.AsyncExitStack() as stack:
            http_base, ws_base = await stack.enter_async_context(_run_uvicorn_server(app))
            client = await stack.enter_async_context(
                httpx.AsyncClient(base_url=http_base, timeout=10.0)
            )
            ws_a = await stack.enter_async_context(
                websockets.connect(f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None)
            )
            ws_b = await stack.enter_async_context(
                websockets.connect(f"{ws_base}/ws?matchId={match_id}&since=0", proxy=None)
            )
            if True:
                # Drain replay_complete on both subscribers.
                for ws in (ws_a, ws_b):
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                    assert msg["type"] == "replay_complete"

                # Anonymous POST -> 401; anonymous GET -> 200.
                unauth = await client.post(f"/api/matches/{match_id}/chat", json={"text": "Hi!"})
                assert unauth.status_code == 401
                empty_hist = await client.get(f"/api/matches/{match_id}/chat")
                assert empty_hist.status_code == 200
                assert empty_hist.json() == {"messages": [], "next_cursor": None, "has_more": False}

                # Blank / oversize / control char -> 422.
                for bad in ("   ", "x" * 501, "hi\x00there"):
                    res = await client.post(
                        f"/api/matches/{match_id}/chat",
                        headers={"Authorization": f"Bearer {tokens[0]}"},
                        json={"text": bad},
                    )
                    assert res.status_code == 422

                # Abusive content -> HTTP 422 CHAT_MODERATION_BLOCKED, NOT persisted, NOT broadcast.
                blocked = await client.post(
                    f"/api/matches/{match_id}/chat",
                    headers={"Authorization": f"Bearer {tokens[0]}"},
                    json={"text": "fuck you umpire"},
                )
                assert blocked.status_code == 422
                assert blocked.json()["error"]["code"] == "CHAT_MODERATION_BLOCKED"

                # Accepted banter (plus XSS literal preserved as text) -> 201 + live WS fan-out.
                banter_text = "Terrible bowling! <script>alert(1)</script>"
                accepted = await client.post(
                    f"/api/matches/{match_id}/chat",
                    headers={"Authorization": f"Bearer {tokens[0]}"},
                    json={"text": banter_text},
                )
                assert accepted.status_code == 201
                body = accepted.json()
                assert body["message"]["text"] == banter_text
                assert body["message"]["moderation_status"] == "rule_passed"
                assert "email" not in json.dumps(body)

                # First WS frame on BOTH subscribers must be the accepted chat message
                # (proves rejected message was never broadcast).
                for ws in (ws_a, ws_b):
                    event = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                    assert event["type"] == "chat"
                    assert event["match_id"] == match_id
                    assert event["message"]["id"] == body["message"]["id"]
                    assert event["message"]["text"] == banter_text
                    assert "email" not in json.dumps(event)

                # Confirm DB contains ONLY the 1 accepted message.
                async with app.state.db.session_factory() as session:
                    rows = list(
                        await session.scalars(
                            select(ChatMessage).where(ChatMessage.match_id == match_id)
                        )
                    )
                assert len(rows) == 1
                assert rows[0].text == banter_text

                # DB failure during persist must NOT publish any WS event.
                orig_persist = chat_router_mod.persist_chat_message

                async def _boom(*_args, **_kwargs):
                    raise RuntimeError("injected DB failure")

                monkeypatch.setattr(chat_router_mod, "persist_chat_message", _boom)
                with pytest.raises(RuntimeError, match="injected DB failure"):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://testserver",
                    ) as fail_client:
                        await fail_client.post(
                            f"/api/matches/{match_id}/chat",
                            headers={"Authorization": f"Bearer {tokens[1]}"},
                            json={"text": "Should not broadcast"},
                        )
                monkeypatch.setattr(chat_router_mod, "persist_chat_message", orig_persist)

                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(ws_a.recv(), timeout=0.25)

                # Deleting user preserves message thread and masks author as "Deleted Fan".
                async with app.state.db.session_factory() as session:
                    await session.execute(delete(User).where(User.id == user_ids[0]))
                    await session.commit()
                after_del = await client.get(f"/api/matches/{match_id}/chat")
                assert after_del.status_code == 200
                msgs = after_del.json()["messages"]
                assert len(msgs) == 1
                assert msgs[0]["user_id"] is None
                assert msgs[0]["name"] == "Deleted Fan"
    finally:
        await _cleanup(app, match_id, user_ids)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_chat_rate_limit_5_per_10s_and_pagination() -> None:
    app = _make_app(rate_limit_enabled=True)
    match_id = f"chat-rl-{uuid.uuid4().hex[:8]}"
    user_ids: list[uuid.UUID] = []
    try:
        user_ids, tokens = await _seed_match_and_users(app, match_id, count=2)
        async with contextlib.AsyncExitStack() as stack:
            http_base, _ws_base = await stack.enter_async_context(_run_uvicorn_server(app))
            client = await stack.enter_async_context(
                httpx.AsyncClient(base_url=http_base, timeout=10.0)
            )
            if True:
                # 5 requests in <10s succeed (1 moderated 422 MUST count toward quota!).
                statuses: list[int] = []
                for idx in range(5):
                    text = "fuck you" if idx == 2 else f"Shot number {idx}!"
                    res = await client.post(
                        f"/api/matches/{match_id}/chat",
                        headers={"Authorization": f"Bearer {tokens[0]}"},
                        json={"text": text},
                    )
                    statuses.append(res.status_code)
                assert statuses == [201, 201, 422, 201, 201]

                # 6th request -> HTTP 429 + Retry-After header.
                limited = await client.post(
                    f"/api/matches/{match_id}/chat",
                    headers={"Authorization": f"Bearer {tokens[0]}"},
                    json={"text": "One too many"},
                )
                assert limited.status_code == 429
                assert limited.json()["error"]["code"] == "RATE_LIMITED"
                assert int(limited.headers["Retry-After"]) >= 1

                # Different user on same match has an independent window; add 3 more for pagination.
                for idx in range(3):
                    ok = await client.post(
                        f"/api/matches/{match_id}/chat",
                        headers={"Authorization": f"Bearer {tokens[1]}"},
                        json={"text": f"Fan two msg {idx}"},
                    )
                    assert ok.status_code == 201

                # Total persisted: 4 from user 0 + 3 from user 1 = 7 messages.
                page1 = await client.get(f"/api/matches/{match_id}/chat?limit=4")
                assert page1.status_code == 200
                p1 = page1.json()
                assert len(p1["messages"]) == 4
                assert p1["has_more"] is True
                assert p1["next_cursor"] is not None

                page2 = await client.get(
                    f"/api/matches/{match_id}/chat?limit=4&before={p1['next_cursor']}"
                )
                assert page2.status_code == 200
                p2 = page2.json()
                assert len(p2["messages"]) == 3
                assert p2["has_more"] is False

                ids1 = {m["id"] for m in p1["messages"]}
                ids2 = {m["id"] for m in p2["messages"]}
                assert ids1.isdisjoint(ids2)

                # Invalid cursor -> 422.
                bad_cur = await client.get(f"/api/matches/{match_id}/chat?before=not-a-cursor")
                assert bad_cur.status_code == 422
    finally:
        await _cleanup(app, match_id, user_ids)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_chat_concurrent_rate_limit_enforced_strictly() -> None:
    app = _make_app(rate_limit_enabled=True)
    match_id = f"chat-conc-{uuid.uuid4().hex[:8]}"
    user_ids: list[uuid.UUID] = []
    try:
        user_ids, tokens = await _seed_match_and_users(app, match_id, count=1)
        async with contextlib.AsyncExitStack() as stack:
            http_base, _ws_base = await stack.enter_async_context(_run_uvicorn_server(app))
            client = await stack.enter_async_context(
                httpx.AsyncClient(base_url=http_base, timeout=10.0)
            )
            if True:
                barrier = asyncio.Barrier(10)

                async def _send(i: int) -> int:
                    await barrier.wait()
                    res = await client.post(
                        f"/api/matches/{match_id}/chat",
                        headers={"Authorization": f"Bearer {tokens[0]}"},
                        json={"text": f"Burst {i}"},
                    )
                    return res.status_code

                codes = await asyncio.gather(*[_send(i) for i in range(10)])
                assert codes.count(201) == 5
                assert codes.count(429) == 5
    finally:
        await _cleanup(app, match_id, user_ids)
