#!/usr/bin/env python3
"""Read-only production smoke test for Krikbuzz Live (HTTPS, assets, TLS, API, WS replay).

Uses only Python stdlib + httpx + websockets (preinstalled in backend venv & API image).
Never mutates database rows or prints secrets.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import socket
import ssl
import sys
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
import websockets

ASSET_RE = re.compile(r'(?:src|href)="/?(assets/[^"]+)"')


def check_tls_cert(url: str, min_days_remaining: int = 7) -> dict[str, object]:
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port or 443
    assert host, f"Missing hostname in {url}"
    ctx = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=10) as sock,
        ctx.wrap_socket(sock, server_hostname=host) as tls,
    ):
        cert = tls.getpeercert()
    not_after_raw = cert["notAfter"]
    expires = datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
    days_left = (expires - datetime.now(UTC)).days
    if days_left < min_days_remaining:
        raise RuntimeError(
            f"TLS cert for {host} expires in {days_left} days (< {min_days_remaining})"
        )
    return {"host": host, "expires": expires.isoformat(), "days_left": days_left}


async def check_ws_live_and_replay(
    base_url: str, match_id: str, start_seq: int
) -> dict[str, object]:
    ws_base = base_url.replace("https://", "wss://").replace("http://", "ws://").rstrip("/")
    # 1. Verify replay returns persisted deliveries strictly after start_seq - 2 (when available)
    replay_since = max(0, start_seq - 2)
    replayed_seqs: list[int] = []
    live_seq: int | None = None

    async with websockets.connect(
        f"{ws_base}/ws?matchId={match_id}&since={replay_since}",
        open_timeout=10,
        ping_interval=20,
    ) as ws:
        deadline = asyncio.get_running_loop().time() + 12.0
        while asyncio.get_running_loop().time() < deadline:
            remaining = max(0.5, deadline - asyncio.get_running_loop().time())
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            msg = json.loads(raw)
            if msg.get("type") != "ball":
                continue
            seq = int(msg["seq"])
            if seq <= replay_since:
                raise RuntimeError(f"WS returned seq={seq} <= since={replay_since}")
            if msg.get("replayed"):
                replayed_seqs.append(seq)
            elif seq > start_seq:
                live_seq = seq
                break
            elif seq <= start_seq:
                replayed_seqs.append(seq)
    if replay_since < start_seq and not replayed_seqs:
        raise RuntimeError(f"Expected replayed deliveries for since={replay_since} < {start_seq}")
    if live_seq is None:
        raise RuntimeError("Did not receive a live delivery event within 12s")
    if replayed_seqs != sorted(set(replayed_seqs)):
        raise RuntimeError(f"Replayed sequence out of order or duplicated: {replayed_seqs}")
    return {"replayed_count": len(replayed_seqs), "live_seq": live_seq}


async def verify_url(base_url: str, *, match_id: str, check_ws: bool) -> dict[str, object]:
    base_url = base_url.rstrip("/")
    tls_info = check_tls_cert(base_url)

    async with httpx.AsyncClient(base_url=base_url, timeout=12.0, follow_redirects=True) as client:
        # Homepage & SPA deep link
        home = await client.get("/")
        if home.status_code != 200:
            raise RuntimeError(f"{base_url}/ returned HTTP {home.status_code}")
        assets = sorted(set(ASSET_RE.findall(home.text)))
        if not assets:
            raise RuntimeError(f"{base_url}/ HTML contains no hashed /assets/* references")
        for asset in assets:
            res = await client.get(f"/{asset}")
            if res.status_code != 200:
                raise RuntimeError(f"{base_url}/{asset} returned HTTP {res.status_code}")

        match_page = await client.get(f"/matches/{match_id}")
        if match_page.status_code != 200:
            raise RuntimeError(
                f"{base_url}/matches/{match_id} returned HTTP {match_page.status_code}"
            )

        # Health & Readiness
        health = await client.get("/api/health")
        if health.status_code != 200 or health.json().get("status") != "ok":
            raise RuntimeError(
                f"{base_url}/api/health unexpected: {health.status_code} {health.text}"
            )

        ready = await client.get("/api/health/ready")
        if ready.status_code != 200:
            raise RuntimeError(f"{base_url}/api/health/ready returned HTTP {ready.status_code}")
        ready_json = ready.json()
        db_check = ready_json.get("checks", {}).get("database", {})
        sim_check = ready_json.get("checks", {}).get("simulator", {})
        if db_check.get("status") != "ok":
            raise RuntimeError(f"Database check not ok on {base_url}: {db_check}")
        if sim_check.get("status") != "ok":
            raise RuntimeError(f"Simulator check not ok on {base_url}: {sim_check}")

        # Matches & Scoreboard contract
        matches_res = await client.get("/api/matches")
        if matches_res.status_code != 200:
            raise RuntimeError(f"{base_url}/api/matches returned HTTP {matches_res.status_code}")
        matches = matches_res.json().get("matches", [])
        demo = next((m for m in matches if m.get("id") == match_id), None)
        if demo is None:
            raise RuntimeError(f"Match '{match_id}' missing from {base_url}/api/matches")
        start_seq = int(demo["current_seq"])

        sb_res = await client.get(f"/api/matches/{match_id}/scoreboard")
        if sb_res.status_code != 200:
            raise RuntimeError(
                f"{base_url}/api/matches/{match_id}/scoreboard returned {sb_res.status_code}"
            )

    ws_info: dict[str, object] | None = None
    if check_ws:
        ws_info = await check_ws_live_and_replay(base_url, match_id, start_seq)

    return {
        "url": base_url,
        "tls": tls_info,
        "assets_ok": assets,
        "db_latency_ms": db_check.get("latency_ms"),
        "alembic_revision": db_check.get("alembic_revision"),
        "simulator": sim_check.get("detail"),
        "start_seq": start_seq,
        "ws": ws_info,
    }


async def amain(urls: list[str], match_id: str, check_ws: bool) -> int:
    results = []
    for url in urls:
        res = await verify_url(url, match_id=match_id, check_ws=check_ws)
        results.append(res)
    print(json.dumps({"ok": True, "checks": results}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Krikbuzz Live production smoke test.")
    parser.add_argument(
        "--urls",
        nargs="+",
        default=[
            "https://krikbuzz-live.afsarai.xyz",
            "https://krikbuzz-live-api.eastasia.cloudapp.azure.com",
        ],
    )
    parser.add_argument("--match-id", default="demo")
    parser.add_argument("--no-ws", action="store_true")
    args = parser.parse_args()
    try:
        return asyncio.run(amain(args.urls, args.match_id, check_ws=not args.no_ws))
    except Exception as exc:
        err = {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}
        print(json.dumps(err), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
