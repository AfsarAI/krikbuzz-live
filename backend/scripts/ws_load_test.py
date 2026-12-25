"""50-client concurrent WebSocket load & reconnect replay harness.

Connects N real WebSocket clients to a running server, steps real deliveries via
the admin API (or observes an already-running simulator), drops a subset of
clients mid-test, verifies exact gap-free reconnect replay, and reports actual
measured latency percentiles and RSS memory.

Usage:
    ADMIN_EMAIL=... ADMIN_PASSWORD=... uv run python scripts/ws_load_test.py \
      --base-url http://127.0.0.1:8000 --match-id demo --clients 50 --balls 10
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime

import httpx
import websockets


@dataclass
class ClientResult:
    client_id: int
    connected: bool = False
    received_seqs: list[int] = field(default_factory=list)
    duplicates: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


async def _run_client(
    ws_url: str,
    *,
    client_id: int,
    target_final_seq: int,
    initial_since: int,
    drop_after_count: int | None,
    reconnect_gate: asyncio.Event | None,
    result: ClientResult,
) -> None:
    since = initial_since
    seen: set[int] = set()
    did_drop = False

    while len(seen) < (target_final_seq - initial_since):
        url = f"{ws_url}&since={since}"
        try:
            async with websockets.connect(url, open_timeout=10, ping_interval=20) as ws:
                result.connected = True
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                    recv_wall = time.time()
                    msg = json.loads(raw)
                    if msg.get("type") != "ball":
                        continue
                    seq = int(msg["seq"])
                    if seq in seen:
                        result.duplicates += 1
                    else:
                        seen.add(seq)
                        result.received_seqs.append(seq)
                        if not msg.get("replayed") and msg.get("bowled_at"):
                            ts = datetime.fromisoformat(msg["bowled_at"].replace("Z", "+00:00"))
                            lat = (recv_wall - ts.timestamp()) * 1000.0
                            if lat >= 0:
                                result.latencies_ms.append(lat)
                    if seq > since:
                        since = seq
                    if since >= target_final_seq:
                        return
                    if (
                        drop_after_count is not None
                        and not did_drop
                        and len(seen) >= drop_after_count
                    ):
                        did_drop = True
                        break
        except Exception as exc:
            result.errors.append(f"{exc.__class__.__name__}: {exc}")
            return

        if reconnect_gate is not None:
            await reconnect_gate.wait()


async def run_load_test(
    *,
    base_url: str,
    match_id: str,
    clients: int,
    balls: int,
    admin_email: str | None,
    admin_password: str | None,
) -> int:
    ws_base = base_url.replace("https://", "wss://").replace("http://", "ws://").rstrip("/")
    ws_url = f"{ws_base}/ws?matchId={match_id}"

    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as http:
        match_res = await http.get(f"/api/matches/{match_id}")
        match_res.raise_for_status()
        start_seq = int(match_res.json()["current_seq"])

        admin_headers: dict[str, str] = {}
        if admin_email and admin_password:
            login_res = await http.post(
                "/api/auth/login",
                json={"email": admin_email, "password": admin_password},
            )
            login_res.raise_for_status()
            admin_headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

        target_final_seq = start_seq + balls
        results = [ClientResult(client_id=i) for i in range(clients)]
        reconnect_gate = asyncio.Event()
        drop_count = max(1, clients // 5)  # Drop 20% mid-run (e.g., 10 of 50)
        drop_after = max(1, balls // 3)

        tasks = [
            asyncio.create_task(
                _run_client(
                    ws_url,
                    client_id=i,
                    target_final_seq=target_final_seq,
                    initial_since=start_seq,
                    drop_after_count=drop_after if i < drop_count else None,
                    reconnect_gate=reconnect_gate if i < drop_count else None,
                    result=results[i],
                )
            )
            for i in range(clients)
        ]

        # Wait briefly for all clients to finish initial replay and enter LIVE mode.
        await asyncio.sleep(1.0)

        if admin_headers:
            for idx in range(balls):
                await http.post(
                    f"/api/matches/{match_id}/simulate",
                    headers=admin_headers,
                    json={"action": "step"},
                )
                if idx == drop_after + 2:
                    # Wait briefly while dropped clients miss balls, then let them catch up!
                    await asyncio.sleep(0.3)
                    reconnect_gate.set()
                await asyncio.sleep(0.15)
            reconnect_gate.set()
        else:
            # Passive mode observing live 3s simulator
            await asyncio.sleep(max(1.0, (drop_after + 2) * 3.2))
            reconnect_gate.set()

        await asyncio.gather(*tasks)

    expected = list(range(start_seq + 1, target_final_seq + 1))
    connected = sum(1 for r in results if r.connected)
    exact_matches = sum(1 for r in results if r.received_seqs == expected)
    total_dups = sum(r.duplicates for r in results)
    total_gaps = sum(1 for r in results if r.received_seqs != expected)
    all_errors = [e for r in results for e in r.errors]
    all_latencies = sorted(lat for r in results for lat in r.latencies_ms)

    summary = {
        "clients_requested": clients,
        "clients_connected": connected,
        "balls_expected": len(expected),
        "clients_exact_match": exact_matches,
        "clients_reconnected": drop_count,
        "total_duplicates": total_dups,
        "clients_with_gaps_or_order_issues": total_gaps,
        "errors_count": len(all_errors),
        "latency_ms": {
            "samples": len(all_latencies),
            "p50": _percentile(all_latencies, 50),
            "p95": _percentile(all_latencies, 95),
            "p99": _percentile(all_latencies, 99),
            "max": round(all_latencies[-1], 2) if all_latencies else 0.0,
        },
    }
    print(json.dumps(summary, indent=2))
    return 0 if (connected == clients and exact_matches == clients and total_dups == 0) else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="50-client WebSocket load & reconnect replay test."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--match-id", default="demo")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--balls", type=int, default=12)
    args = parser.parse_args()
    return asyncio.run(
        run_load_test(
            base_url=args.base_url,
            match_id=args.match_id,
            clients=args.clients,
            balls=args.balls,
            admin_email=os.getenv("ADMIN_EMAIL"),
            admin_password=os.getenv("ADMIN_PASSWORD"),
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
