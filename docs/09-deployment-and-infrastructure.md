# 09 — Deployment & Infrastructure Blueprint (₹0 Target)

| Metadata | Value |
|---|---|
| **Status** | Draft *(Deployment templates ready: `deploy/Caddyfile`, `docker-compose.prod.yml`, `.env.prod.example`, `backend/scripts/backup_db.sh`, `restore_db.sh`; cloud VM provisioning blocked on owner credentials)* |
| **Last reviewed** | 2026-12-26 |
| **Source-of-truth tier** | Tier 3 (Verified Hosting Free-Tier Policies as of 2026-12-22) + Tier 4 (Operational Design) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [10-security-design.md](10-security-design.md) |
| **Open decisions** | Confirm Oracle Cloud account & card-verification availability; confirm Option A (CF Pages + OCI VM) vs Option C (Single OCI VM); confirm domain strategy (DuckDNS vs owned domain) |

> **Honesty Disclaimer:** Free hosting tiers carry **zero SLA guarantees**. This document evaluates realistic 24/7 operation for **40 days** (22 Dec 2026 → **31 Jan 2027**, per Round 2 rules) at **₹0**, flagging every hidden limit, sleep rule, expiry trap, and reclamation policy.

---

## 1. Critical Timeline & Workload Constraints

| Constraint | Exact Calculation | Hosting Impact |
|---|---|---|
| **Required Uptime Window** | 22 Dec 2026 → 31 Jan 2027 = **40 calendar days** | **Eliminates Render Free Postgres (30-day expiry!)** and any 30-day free trial |
| **Always-Live Simulator** | 1 ball / 3s continuous = 24 h × 30 d = **720 h/mo** active DB writes | **Eliminates Neon Free (100 CU-h/mo = max 400h at 0.25 CU; 720h × 0.25 = 180 CU-h!)** |
| **Row Growth (40 days)** | 28,800 balls/day × 40 d = **1,152,000 rows ≈ 460–630 MB** | **Approaches/exceeds Supabase Free 500 MB DB** unless pruning enabled |
| **Persistent WebSockets** | Evaluators connect 50 concurrent WS clients at any hour | **Eliminates Vercel Hobby** (300s max WS duration) & **Render Free** (15m sleep on inbound idle, ~1 min cold start!) |
| **Locked Submission Links** | URLs lock permanently on submission | **Never** submit ephemeral URLs (`trycloudflare.com` quick tunnels, ngrok free random URLs) |

---

## 2. Deployment Architecture Comparison (4 Options)

### Option A (RECOMMENDED PRIMARY): Hybrid — Cloudflare Pages + Oracle Cloud Always Free VM
- **Frontend:** Cloudflare Pages (Always Free, unlimited static bandwidth, 500 builds/mo, global CDN, no card).
- **Backend + DB + Optional Redis + TLS:** One Oracle Cloud Always Free VM running Docker Compose (`caddy`, `api`, `postgres`, optional `redis` profile for G1).
- **LLM API:** Groq primary + Gemini Flash-Lite fallback + CF Workers AI / OpenRouter emergency + template fallback.
- **Cost:** **₹0** (Oracle requires credit card / PIN-less Visa/Mastercard debit card *for identity verification only*; temporary hold released automatically).

| Dimension | Assessment |
|---|---|
| **24/7 Always-On (No Sleep)?** | **Yes** — genuine persistent Linux VM |
| **40+ Day DB Persistence?** | **Yes** — 200 GB block pool (≥ 47 GB boot volume), zero 30-day expiry |
| **50+ Concurrent WS (<1s)?** | **Yes** — 10 TB/mo egress; India regions (Mumbai / Hyderabad) give ~20–60 ms RTT across India! |
| **Operational Complexity** | Medium (Docker Compose, UFW/OCI Security Lists, Caddyfile, SSH, cron backups) |
| **Key Risks** | (1) **A1 capacity shortage** ("out of host capacity"); (2) **A1 halved June 2026** to **2 OCPU / 12 GB RAM** (do not plan for 4/24!); (3) **7-day idle reclamation** if p95 CPU, network, & (A1) memory are all < 20%; (4) Card verification requirement |

### Option B: Managed Cloud Split — Cloudflare Pages + Render Free + Managed Postgres (Neon / Supabase)
- **Frontend:** Cloudflare Pages.
- **Backend:** Render Free Web Service (0.1 CPU / 512 MB RAM, 750 h/mo).
- **DB:** Neon Free (1 GB, 100 CU-h/mo) OR Supabase Free (500 MB, pauses after 7d low activity) — *NOT Render Free Postgres (expires day 30!).*
- **Cost:** **₹0** (no card on CF Pages / Render / Neon).

| Dimension | Assessment |
|---|---|
| **24/7 Always-On (No Sleep)?** | **No.** Render sleeps after **15 min** without *inbound* HTTP or WS messages (outbound simulator writes do NOT reset the timer!); waking takes **~1 minute** (breaks cold evaluator hits and stops the demo simulator while asleep!). |
| **40+ Day DB Persistence?** | **Fails on Render PG** (30d expiry). **Fails on Neon Free** if simulator runs 24/7 (180 CU-h > 100 CU-h → suspends day ~16–17!). **Tight on Supabase Free** (requires 7-day rolling row pruning to stay below 500 MB!). |
| **Card-Free?** | Yes (Render, CF Pages, Neon; Supabase doesn't guarantee no-card forever). |
| **Verdict** | **Emergency backup ONLY** if OCI account signup fails — requires accepting Render cold starts + switching simulator to active-when-connected or using Supabase Free with strict pruning + external uptime monitor ping every 10 min *(check platform ToS — avoid abusive keep-alive tricks)*. |

### Option C: Single-VM All-in-One — Oracle Cloud Always Free VM (Frontend + Backend + DB + Caddy)
- Same OCI VM as Option A, except **Caddy serves built React static assets (`dist/`) directly on the same origin** alongside `/api/*` and `/ws`.

| Dimension | Assessment |
|---|---|
| **Pros vs Option A** | **Zero CORS headaches**, single hostname & TLS certificate, single deploy command, same-origin SW/PWA scope simplicity, OCI 10 TB egress easily handles static SPA bundles (~300 KB gzipped) |
| **Cons vs Option A** | No Cloudflare global edge CDN for distant international users; frontend deploys briefly touch the VM (though zero-downtime atomic asset swap is trivial) |
| **Verdict** | **Strong alternative / runner-up.** Even simpler operationally if a single clean domain is used! |

### Option D (Evaluated & Rejected): Railway Free Plan
- Updated **2026-12-04**: **$5/month credit, no card**, sleeps after 5–10 min without outbound traffic, max 0.5 GB RAM / 1 vCPU / 0.5 GB volume.
- **Exact Math:** Railway bills RAM at `$10 / GB / month` (`$0.000231 / GB / min`) and CPU at `$20 / vCPU / month` (`$0.000463 / vCPU / min`). Running a single always-awake `500 MB` RAM service **alone burns the full `$5/mo`**, leaving **$0** for CPU, Postgres RAM, egress, or Redis! Once `$5` runs out, services halt until next billing cycle.
- **Verdict:** Rejected for 24/7 backend + DB.

### Summary Matrix

| Criterion | Option A (CF Pages + OCI) | Option B (CF + Render + Neon/SB) | Option C (Single OCI VM) | Option D (Railway Free) |
|---|---|---|---|---|
| **True ₹0 Cost** | Yes | Yes | Yes | Yes (caps/halts!) |
| **No Credit Card** | No (card verify req.) | Yes | No (card verify req.) | Yes |
| **24/7 No Cold Start** | **Yes** | No (~1 min sleep wake) | **Yes** | No (exhausts $5) |
| **40-Day DB Safe (to 31 Jan)** | **Yes** | No (Neon/Render) / Tight (SB) | **Yes** | No ($5/mo limit) |
| **WebSocket Latency (India)** | **Excellent** | Poor (US/EU free regions) | **Excellent** | Moderate |
| **Zero CORS** | Cross-origin (`api.*` + `pages.dev`) | Cross-origin | **Yes (same-origin)** | Cross-origin |
| **Ops Effort** | Medium | Low | Low–Medium | Low |

**Recommended Primary:** **Option A** (if you prefer CDN edge caching & independent frontend deploys) — **or Option C** (if you want maximum single-origin simplicity for Caddy + WS + PWA!). *Confirm choice in Doc `15` (ADR-008).*

### Fallback Sizing If OCI Ampere A1 Is "Out of Host Capacity"
If `VM.Standard.A1.Flex` (2 OCPU / 12 GB RAM) fails to provision in your home region (try alternate ADs / off-peak / 1 OCPU + 6 GB first):
- **AMD Micro fallback:** `VM.Standard.E2.1.Micro` (1/8 OCPU burstable, **1 GB RAM**, 50 Mbps internet).
  - Add **2 GB swapfile** (safeguard against OOM bursts during builds — build Docker images in GitHub Actions or on laptop, pull prebuilt or low-mem build!).
  - Tune PostgreSQL tightly: `shared_buffers = 128MB`, `work_mem = 4MB`, `max_connections = 40`.
  - Disable optional Redis container until G1 test (or run Redis with `maxmemory 32mb`).
  - Run `1` Uvicorn worker (~90 MB RAM) + Argon2id semaphore (`max 1–2` concurrent hashes, tune `memory_cost=32768` only if OOM risk observed).
  - **Realistic RAM budget on 1 GB VM:** OS/systemd (~180 MB) + Caddy (~30 MB) + PostgreSQL (~200 MB) + FastAPI/Uvicorn (~130 MB) + optional Redis (~25 MB) ≈ **565 MB** (leaves ~400 MB buffer — totally viable for 50–150 WS clients!).

---

## 3. Recommended Deployment Topology (Option A)

```mermaid
flowchart TB
    USER["Fans & Automated Evaluator"]
    USER -->|"HTTPS (krikbuzz.pages.dev)"| CF["Cloudflare Pages<br/>(Static React PWA)"]
    USER -->|"HTTPS / WSS (api.krikbuzz.duckdns.org:443)"| FW["OCI VCN Security List<br/>+ Host UFW (22, 80, 443 only)"]

    subgraph VM["Oracle Cloud Always Free VM (Ubuntu 24.04 LTS)"]
        FW --> CADDY["Caddy 2 Container<br/>(Auto Let's Encrypt TLS + WSS)"]
        CADDY -->|"http://api:8000"| API["FastAPI + Uvicorn (1 worker)<br/>(REST + WS + Simulator + AI Queue)"]
        API <--> PG["PostgreSQL 16/17 Container<br/>(Named Docker Volume)"]
        API -.->|"Optional G1 Profile"| REDIS["Redis 7 Container<br/>(Internal Docker Network Only)"]
        CRON["Cron: Daily pg_dump<br/>+ Retention Prune"] --> PG
        CRON --> BK["OCI Object Storage<br/>(20 GB Always Free) / Local"]
    end
```

---

## 4. Domain, DNS & HTTPS Strategy (Zero Cost)

**Critical Verified Fact (2026-12-22):**
- **`sslip.io` and `nip.io`** are **NOT** on the Public Suffix List (PSL) — all global users share Let's Encrypt's per-registered-domain certificate budget (though LE raised the cap for `nip.io`/`sslip.io`, issuance outages/rate limits still happen unpredictably; avoid for a locked submission URL!).
- **`duckdns.org` IS on the Public Suffix List** → your own `krikbuzz-live-api.duckdns.org` gets its own independent Let's Encrypt rate-limit bucket!
- **Option 1 (₹0, Recommended):** Register a free **DuckDNS** subdomain (`<name>.duckdns.org`) pointing to OCI VM static reserved public IP → **Caddy 2** automatically obtains and renews a trusted **Let's Encrypt** TLS cert over HTTP-01 (`ports 80 & 443` open).
- **Option 2 (Low cost, optional ~₹150–₹800/yr if desired):** Buy a cheap domain on Cloudflare/Porkbun → enables **Cloudflare Tunnel** (no open inbound ports 80/443!) + clean custom domain on CF Pages. *Not required for ₹0 target.*
- **OCI Firewall Reminder:** Open TCP `80` and `443` in **BOTH** (a) OCI VCN Security List / NSG AND (b) Ubuntu `iptables`/`ufw` on the VM! (Forgetting OCI's default restrictive `iptables` rules on Ubuntu images is the #1 rookie OCI trap!)

---

## 5. Docker & Compose Specification *(Templates Created — Cloud Provisioning Pending)*

| Service | Image Basis | Exposed Ports | Persistent Volume | Memory Limit (Suggested) | Restart Policy |
|---|---|---|---|---|---|
| `caddy` | `caddy:2-alpine` | `80:80`, `443:443`, `443:443/udp` | `caddy_data`, `caddy_config` | `128 MB` | `unless-stopped` |
| `api` | Multi-stage `python:3.12-slim` (built w/ `uv`, non-root `appuser`) | Internal `8000` only | None (stateless except in-memory WS hub) | `512 MB` (A1) / `256 MB` (Micro) | `unless-stopped` |
| `db` | `postgres:16-alpine` (or `17-alpine`) | Internal `5432` only (**never bind `0.0.0.0:5432`!**) | `pg_data` | `1 GB` (A1) / `384 MB` (Micro) | `unless-stopped` |
| `redis` *(profile `scale`)* | `redis:7-alpine` (or `valkey/valkey:8-alpine`) | Internal `6379` only | None (ephemeral Pub/Sub) | `128 MB` (A1) / `48 MB` (Micro) | `unless-stopped` |

- **One-shot Migration:** `api` entrypoint (`backend/scripts/entrypoint.sh`) runs `alembic upgrade head && python scripts/seed_demo.py` cleanly before launching `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --ws-ping-interval 20 --ws-ping-timeout 20 --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"`.
- **Single-Instance Constraint (`--workers 1`):** For Round 2 launch, `api` deliberately runs with **`--workers 1`** and `InMemoryBroker`. Do **not** raise `--workers` above `1` or run multiple API replicas while `InMemoryBroker` is active — separate processes do not share in-memory WebSocket rooms or in-process sliding-window rate limits, breaking broadcast fan-out and rate enforcement. Setting `REDIS_URL` before G1 is implemented does not activate Redis Pub/Sub (the backend logs a startup `WARNING` and stays on `InMemoryBroker`). Multi-worker/multi-instance scaling requires the G1 `RedisPubSubBroker` + Redis rate-limiter path below.
- **Reverse Proxy IP Trust (`FORWARDED_ALLOW_IPS`):** Uvicorn's `--proxy-headers` defaults `trusted_hosts` to `127.0.0.1`. Behind Caddy in a separate Docker container (e.g., `172.x.x.x`), `X-Forwarded-For` is ignored unless `FORWARDED_ALLOW_IPS` is set to Caddy's exact container IP or internal Docker subnet — otherwise **all** clients collapse onto Caddy's single IP for WS (`100`) and auth (`10`/`15` per `60s`) limits. **Never set `FORWARDED_ALLOW_IPS=*` if port `8000` is exposed**, as spoofed `X-Forwarded-For` headers would bypass IP-based limits; keep port `8000` internal to the Docker network (or bound to `127.0.0.1` in local dev).
- **G1 2-Instance Verification Mode:** Compose `--profile scale` starts `api-1`, `api-2`, and `redis`, with Caddy load-balancing across both API containers and `pg_try_advisory_lock` ensuring only one simulator leader bowls balls!
- **Reverse Proxy Notes (Caddy):** Caddy natively upgrades HTTP/1.1 WebSockets (`Connection: Upgrade`, `Upgrade: websocket`), forwards `X-Forwarded-For` / `X-Forwarded-Proto`, compresses JSON/static responses (`encode zstd gzip`), sets security headers (`HSTS`, `X-Content-Type-Options`, `Referrer-Policy`), and **redacts query strings (`token=`)** in access logs!

---

## 6. Environment Variables Inventory (`.env.example` Blueprint)

| Variable | Example / Format | Required? | Scope |
|---|---|---|---|
| `ENVIRONMENT` | `production` | Yes | Backend |
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@db:5432/krikbuzz` | Yes | Backend |
| `REDIS_URL` | `redis://redis:6379/0` *(empty = `InMemoryBroker`; non-empty logs startup `WARNING` until G1)* | No (G1) | Backend |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` *(prod: Caddy IP/subnet, e.g., `172.20.0.0/24`; never `*` if port `8000` is exposed)* | Yes (behind proxy) | Backend |
| `JWT_SECRET` | `openssl rand -hex 32` (min 32 bytes!) | Yes | Backend |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` *(configurable; see Doc `10`)* | Yes | Backend |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_NAME` | Seeded admin creds (never committed!) | Yes | Seed CLI |
| `CORS_ORIGINS` | `https://krikbuzz-live.pages.dev` | Yes | Backend |
| `DEMO_SIMULATOR_ENABLED` | `true` | Yes | Backend |
| `DEMO_SIMULATOR_INTERVAL_MS` | `3000` | Yes | Backend |
| `DEMO_OVERS_PER_INNINGS` | `10` | Yes | Backend |
| `GROQ_API_KEY` | Secret | No *(graceful fallback)* | Backend AI |
| `GEMINI_API_KEY` | Secret | No *(fallback)* | Backend AI |
| `OPENROUTER_API_KEY` | Secret | No *(emergency)* | Backend AI |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` / `VAPID_SUBJECT` | ECDSA P-256 + `mailto:...` | No *(required for B2)* | Backend Push |
| `VITE_API_BASE_URL` | `https://krikbuzz-live-api.duckdns.org` | Yes | Frontend build |
| `VITE_WS_BASE_URL` | `wss://krikbuzz-live-api.duckdns.org` | Yes | Frontend build |

---

## 7. Simulator Continuity, Updates, Backups & Monitoring

1. **Simulator Continuity:**
   - Starts inside FastAPI lifespan (`asyncio` task) whenever `DEMO_SIMULATOR_ENABLED=true` and `matches.simulator_enabled=true`, guarded by PostgreSQL advisory lock.
   - Wrapped in resilient `try/except` loop with exponential backoff so a single transient DB hiccup NEVER kills the background task permanently!
   - Watchdog check in `/api/health/ready` returns `503` if `now() - match.last_ball_at > 15s` while simulator is enabled.
2. **Deployment Updates:**
   - Push to `main` → Cloudflare Pages auto-builds & deploys frontend.
   - Backend: GitHub Actions (or manual SSH script) runs `git pull`, `docker compose build api`, `docker compose run --rm api alembic upgrade head`, `docker compose up -d --no-deps api` (brief ~3–5s reconnect window cleanly caught by client WS backoff + `since=<lastSeenSeq>` replay!).
   - *Tip:* Zero lost balls during redeploy because `deliveries` persist in PostgreSQL before broadcast!
3. **Database Backups:**
   - Daily `cron` job at 03:00 IST runs `pg_dump -Fc` inside `db` container, retains last 7 local compressed dumps on VM disk, and optionally uploads encrypted dump to OCI Object Storage (**20 GB Always Free**, 50,000 API req/mo).
   - Periodically test restore into a temporary DB container before final submission.
4. **Monitoring & OCI Idle-Reclamation Awareness:**
   - External free uptime monitor (e.g., **UptimeRobot / Better Stack Free** or **GitHub Actions scheduled curl**) pings `GET /api/health/ready` every 5 minutes and emails immediately on downtime (protects live link until 31 Jan 2027!).
   - Docker healthchecks (`interval: 30s`) + `docker compose logs` with JSON log rotation (`max-size: 10m`, `max-file: 3`) so logs never fill the disk!
   - **Oracle Idle-Reclamation Note:** Oracle's Always Free documentation states an instance may be reclaimed if over a 7-day window 95th-percentile CPU, network, AND (A1 only) memory utilization are ALL < 20%. Do **not** deploy fake CPU burners (violates spirit of ToS and wastes resources); monitor real OCI metrics via console during the 40-day window and keep email alerts active (Oracle sends email prior to stopping reclaimed instances). Keeping healthy PostgreSQL buffers + real uptime traffic + keeping backups off-VM protects you if reclamation ever occurs!

---

## 8. Exact Production Deployment & Rollback Checklist *(Ready — Blocked on Owner Credentials)*

### 8.1 Inputs Required from Owner
1. **Linux VM** (OCI Always Free A1 or AMD Micro 1 GB fallback; open TCP `80`, `443`, UDP `443` in UFW + OCI Security List; **keep TCP `5432` and `8000` closed**).
2. **Domain / DuckDNS** (`API_DOMAIN`, e.g., `<your-subdomain>.duckdns.org`) pointing `A` record to the VM public IP.
3. **Let's Encrypt email** (`ACME_EMAIL`).
4. **Static frontend host** (e.g., Cloudflare Pages project building `frontend/` with `npm run build` → `dist/`, setting build-time `VITE_API_BASE_URL=https://<API_DOMAIN>` and `VITE_WS_BASE_URL=wss://<API_DOMAIN>`).
5. **Secrets in `.env.prod` on the VM (never commit):**
   - `POSTGRES_PASSWORD`: URL-safe hex (`openssl rand -hex 24` — avoid `@:/#?%`).
   - `JWT_SECRET`: CSPRNG 64-hex (`openssl rand -hex 32`).
   - `CORS_ORIGINS`: exact HTTPS origin of deployed frontend (e.g., `https://<project>.pages.dev`, no trailing slash).
   - Optional LLM keys: `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`.
   - Moderation outage policy: `CHAT_MODERATION_FAIL_CLOSED=false` (Layer 1 active, uptime priority) or `true` (`503` on LLM outage).

### 8.2 Bring-Up Commands (on VM)
```bash
cp .env.prod.example .env.prod
chmod 600 .env.prod
# Edit .env.prod with real values above, then start stack:
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
# Provision admin account (interactive, never hardcoded):
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api python scripts/bootstrap_admin.py
```

### 8.3 Daily Backup Cron & Public Verification
```bash
# Add via `crontab -e` (03:00 UTC daily, 7-day local retention):
0 3 * * * cd /opt/krikbuzz-live && COMPOSE_FILE=docker-compose.prod.yml ENV_FILE=.env.prod ./backend/scripts/backup_db.sh ./backups 7 >> ./backups/cron.log 2>&1

# Verify public endpoints from outside the VM:
curl -sf "https://${API_DOMAIN}/api/health"
curl -sf "https://${API_DOMAIN}/api/health/ready"
curl -sf -X POST "https://${API_DOMAIN}/api/matches/demo/ask" -H 'Content-Type: application/json' -d '{"question":"Who is the top scorer?"}'
cd backend && uv run python scripts/ws_load_test.py --base-url "https://${API_DOMAIN}" --match-id demo --clients 50 --balls 10
```

### 8.4 Safe Rollback Procedure
```bash
# Roll back application code while preserving PostgreSQL volume:
git checkout <previous-known-good-sha>
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build api
# Only if rolling back a schema migration (after taking a fresh backup_db.sh dump!):
# docker compose -f docker-compose.prod.yml --env-file .env.prod exec api alembic downgrade <prev_rev>
```

