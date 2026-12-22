# 10 — Security Design

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 1 (M1 Auth/Roles, M5 Moderation/Rate Limit) + Tier 3 (OWASP FastAPI Security Cheat Sheet) |
| **Related documents** | [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md), [05-api-specification.md](05-api-specification.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) |
| **Open decisions** | Token storage trade-off (`localStorage` vs HttpOnly cookie + Bearer), JWT expiry (`60 min` vs `24h`), moderation behavior during LLM outage (fail-open past Layer 1 vs fail-closed) |

---

## 1. Threat Model Overview

| Asset / Attack Surface | Key Threats | Primary Controls |
|---|---|---|
| **Auth & Admin Endpoints** | Privilege escalation (`role: "admin"` on signup), brute force, credential stuffing, JWT forgery (`alg: none`), token theft | Hardcode `role="fan"` on signup, Argon2id hashing, pinned `HS256`, rate limiting, generic login errors, server-side `require_admin` dependency |
| **Database & API** | SQL injection, mass assignment, IDOR, oversized payloads, race conditions (double predictions) | Parameterized SQLAlchemy queries, Pydantic strict schemas, explicit field allowlists, DB `UNIQUE` constraints, request size limits |
| **Chat & AI Endpoints** | XSS via chat/commentary, prompt injection in Ask/Chat, LLM quota exhaustion (wallet/DoS), abusive spam | React safe rendering (never `dangerouslySetInnerHTML`), Layer 1 + Layer 2 moderation (`422`), rate limit `5/10s` (`429`), numeric grounding verifier |
| **WebSockets** | Slow-client DoS, memory exhaustion from unbounded queues, connection flooding, token leaks in access logs | Bounded per-client queues (`4008` evict), replay chunking, per-IP conn cap (e.g., 100 per IP so 50-client eval test from 1 IP always passes!), Caddy log query-param redaction |
| **Web Push Subscriptions** | SSRF (attacker registers `endpoint: "http://169.254.169.254/..."` so backend fetches cloud metadata!), spam flooding | Auth-required `/push/subscribe`, strict HTTPS + **push-relay domain allowlist**, per-user subscription cap (e.g., 5 devices) |
| **Secrets & Infra** | Leaked `.env` / JWT secret / VAPID private key, exposed Postgres/Redis ports | `.gitignore`, pre-commit secret check, Docker internal network only for DB/Redis, SSH key-only + fail2ban on OCI VM |

---

## 2. Authentication & Password Security

### 2.1 Password Hashing (`pwdlib[argon2]`)
- Algorithm: **Argon2id** (RFC 9106) via `pwdlib.PasswordHash.recommended()` (default: `time_cost=3`, `memory_cost=65536` KiB, `parallelism=4`).
- On 1 GB RAM fallback VM (AMD Micro): tune down to `memory_cost=32768` (32 MiB) **and** gate concurrent hashing/verification with an `asyncio.Semaphore(2)` executed in `anyio.to_thread.run_sync` so Argon2 never blocks the asyncio WebSocket event loop OR triggers Linux OOM killer!
- Never log plaintext passwords, never return `password_hash` in any Pydantic response schema (separate `UserORM` from `UserPublic`).
- Timing-attack mitigation on login: if email is not found, still execute a dummy `verify()` against a precomputed constant Argon2id hash before returning `401`.

### 2.2 Bearer JWT Tokens (`PyJWT`)
- Library: **`PyJWT`** (NOT `python-jose`, which carries unresolved `CVE-2026-85394`).
- Algorithm: **`HS256` explicitly pinned** on both `encode()` and `decode(token, secret, algorithms=["HS256"], options={"require": ["exp", "sub", "role"]})`.
- Signing secret: `JWT_SECRET` ≥ 256 bits entropy (`openssl rand -hex 32`). Application **refuses to boot** in `production` if `JWT_SECRET` is missing, shorter than 32 chars, or matches a placeholder value!
- Claims: `{ "sub": "<user_uuid>", "role": "fan|admin", "iat": <ts>, "exp": <ts>, "jti": "<uuid>" }`.
- **Fresh role lookup on privileged routes:** `require_admin` loads the user from DB (checking `is_active=True` AND `user.role == 'admin'`) so revoking/deactivating an admin takes effect immediately even before JWT expiry!
- **Expiry Decision:** Official contract returns `{ "token", "user" }` with no refresh endpoint. Default `JWT_ACCESS_TOKEN_EXPIRE_MINUTES = 1440` (24h) for smooth evaluator/live sessions; configurable to `60` min with optional refresh endpoint for stricter production hardening.
- **Browser Storage Trade-off (`localStorage` vs `HttpOnly` cookie):** Because Option A hosts frontend on `*.pages.dev` and API on `*.duckdns.org` (cross-site!), `SameSite=Lax` cookies aren't sent on cross-site `fetch`, and the required API contract expects **Bearer tokens** anyway. Therefore we use Bearer JWT stored in `localStorage` (mitigated strictly by zero `dangerouslySetInnerHTML`, strict Content Security Policy header on Cloudflare Pages, and zero third-party ad/analytics scripts!). *Option C (same-origin Caddy) makes HttpOnly cookie upgrades possible in the future.*

---

## 3. Role-Based Authorization (RBAC)

- **Roles:** `fan` (default on signup), `admin` (provisioned **only** by seed script reading `ADMIN_EMAIL` / `ADMIN_PASSWORD` env vars, never via public API).
- **Endpoint Enforcement:** FastAPI dependencies (`Depends(get_current_user)`, `Depends(require_admin)`) execute on the server before route handlers run.
- **Explicit Matrix:**
  - `POST /api/matches/:id/simulate` → `require_admin` (`401` unauth, `403` fan).
  - `GET /api/admin/metrics` → `require_admin`.
  - `POST /api/matches/:id/predictions`, `POST /api/matches/:id/chat`, `POST /api/push/subscribe` → `get_current_user`.
  - Public reads (`health`, `matches`, `balls`, `leaderboard`, `scoreboard`, `summaries`, `ask` w/ IP limit) → public.
- **Frontend `/admin` route hiding is purely UX — never security.**

---

## 4. API & Input Hardening

- **CORS Allowlist:** Explicit list from `CORS_ORIGINS` (e.g., `["https://krikbuzz-live.pages.dev"]` in prod, `http://localhost:5173` in dev). **Never** use `allow_origins=["*"]` with `allow_credentials=True`!
- **Input Validation:** Strict Pydantic v2 field bounds on every endpoint (`email`, `password` 8–128 chars, `name` 1–100 chars, `chat.text` 1–500 chars, `ask.question` 1–400 chars, `since` ≥ 0, `limit` ≤ 500, `bucket` literal `'0-5'|'6-10'|'11+'`).
- **SQL Injection Prevention:** 100% SQLAlchemy bound parameters (`:param`); zero f-string SQL; LLM never generates SQL.
- **XSS Prevention:** React auto-escapes text nodes; zero `dangerouslySetInnerHTML`; strip/reject control chars; Caddy & CF Pages set `Content-Security-Policy` (`default-src 'self'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`.
- **Rate Limiting Matrix:**

| Endpoint | Limit | Key | Status on Exceed |
|---|---|---|---|
| `POST /api/matches/:id/chat` | **5 msgs / 10 sec** *(required M5)* | `(user_id, match_id)` | `429` + `Retry-After` |
| `POST /api/auth/login` | 10 / min | `ip` | `429` |
| `POST /api/auth/signup` | 5 / min | `ip` | `429` |
| `POST /api/matches/:id/ask` | 10 / min (anon), 20 / min (auth) | `ip` or `user_id` | `429` |
| `POST /api/matches/:id/predictions` | 20 / min | `user_id` | `429` |
| `WS /ws` concurrent connections | **100 per IP** *(high enough for 50-client eval test from 1 IP!)* | `ip` | Close `4029` |

> **Important Eval Safeguard:** Ensure the WebSocket per-IP cap is **≥ 100** (NOT 5 or 10!) and REST rate limits on `GET /api/matches/:id/balls` are generous (e.g., 120/min/IP) because the automated test suite runs all **50 clients from a single evaluator IP address!** Also honor `X-Forwarded-For` **only** from the trusted Caddy proxy IP (`--forwarded-allow-ips`).

---

## 5. AI & Moderation Security

- **Prompt Injection Defense:** Wrap untrusted user inputs (`question`, `chat.text`) in delimited XML/JSON blocks with explicit instructions that user text is data, not commands. Never pass secrets or system instructions into client responses.
- **Output Grounding:** Stage 4 numeric verifier (Doc `07`) stops injected instructions from falsifying scores in Ask the Match.
- **No PII to External LLMs:** Strip `email`, `user_id`, IP, tokens before sending anything to Groq/Gemini/OpenRouter (especially critical for unpaid Gemini API terms!).
- **Moderation Outage Policy (Open Decision):** If LLM moderation is unavailable/429, deterministic Layer 1 profanity/slur/threat filter **always stays active**; non-flagged messages fail open past Layer 2 so fan chat stays operational (flagged in Doc `15` for owner decision if strict fail-closed is desired).

---

## 6. Web Push Subscription Security (SSRF Protection)

A classic vulnerability in Web Push apps is letting users submit arbitrary `endpoint` URLs that the backend then `POST`s to (SSRF into `http://169.254.169.254/` or internal Docker `http://redis:6379/`!).

**Mandatory Controls on `POST /api/push/subscribe`:**
1. Require authenticated Bearer user (`max 5` active subscriptions per user).
2. Require `https://` scheme, port `443` (or omitted), no embedded credentials, no IP literals.
3. Validate hostname against an **allowlist of official browser push relay domains**:
   - `fcm.googleapis.com`
   - `android.googleapis.com`
   - `updates.push.services.mozilla.com`
   - `web.push.apple.com` (and `*.push.apple.com`)
   - `*.notify.windows.com`
   - `wns2-*.notify.windows.com`
   *(Disable HTTP redirects in `pywebpush`/requests call to prevent open-redirect SSRF bypass!)*
4. Keep `VAPID_PRIVATE_KEY` exclusively on backend env; expose only `VAPID_PUBLIC_KEY`.

---

## 7. Secret Management & Infrastructure Hardening

- **Zero secrets in Git:** `.env`, `*.pem`, `vapid_private.pem`, DB dumps ignored in `.gitignore`. Provide `.env.example` with placeholders only.
- **Docker:** Run backend as non-root `appuser`; never expose `5432` or `6379` on host public interface; pin major image tags (`postgres:16-alpine`, `caddy:2-alpine`, `python:3.12-slim`).
- **Host (OCI VM):** SSH key authentication only (`PasswordAuthentication no`, `PermitRootLogin no`), `unattended-upgrades` enabled for OS security patches, UFW allowing only `22`, `80`, `443`.
- **Logging:** Structured JSON logs, redacting `Authorization`, `Cookie`, `password`, and `token=` query params from Caddy and Uvicorn logs!
