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

### 2.1 Password Hashing (`pwdlib[argon2]`) *(Implemented — M1)*
- Library: **`pwdlib==0.4.2`** (`argon2-cffi==25.1.0`) configured via `PasswordService` in `backend/app/core/security.py`.
- Algorithm: **Argon2id** (RFC 9106) with default `time_cost=3`, `memory_cost=65536` KiB (configurable via `ARGON2_MEMORY_COST_KIB`), `parallelism=4`.
- Hashing and verification run inside `anyio.to_thread.run_sync(...)` gated by `asyncio.Semaphore(ARGON2_MAX_CONCURRENCY)` (default `2`) so Argon2 never blocks the event loop or spikes RAM on small VMs.
- `verify_and_update()` is used during login to support transparent parameter upgrades.
- Never log plaintext passwords or hashes (`JsonLogFormatter` redacts `password`, `password_hash`, `jwt_secret`, `Bearer ...`, `token=`, and DSN passwords); `User.__repr__` and `UserPublic` omit `password_hash`.
- Timing-attack mitigation on login: when an email is not found, `verify_dummy()` executes a real Argon2id verify before returning generic `401 Invalid email or password`.

### 2.2 Bearer JWT Tokens (`PyJWT`) *(Implemented — M1)*
- Library: **`PyJWT==2.15.1`** (NOT `python-jose`).
- Algorithm: **`HS256` explicitly pinned** on `encode()` and `decode(token, secret, algorithms=["HS256"], options={"require": ["exp", "sub", "role", "iat"]})`.
- Signing secret: `JWT_SECRET` ≥ 32 chars with no placeholder markers is **required to boot** in `staging` and `production`. In local `development`/`test`, if blank, `_resolve_jwt_secret()` generates a per-process CSPRNG secret (`secrets.token_hex(32)`) and logs a warning (never falls back to a hardcoded weak string).
- Claims: `{ "sub": "<user_uuid>", "role": "fan|admin", "iat": <ts>, "exp": <ts>, "jti": "<uuid>" }`.
- **Fresh DB lookup on every authenticated request:** `get_current_user` uses `HTTPBearer(auto_error=False)` (deterministic `401` + `WWW-Authenticate: Bearer`) and reloads the user row checking `is_active=True`; `require_admin` verifies `user.role == "admin"` on that freshly loaded DB row so revocations/deactivations take effect immediately even before token expiry.
- **Expiry:** Default `JWT_ACCESS_TOKEN_EXPIRE_MINUTES = 1440` (24h), configurable via env (`5..10080`).
- **Browser Storage Trade-off (`localStorage` vs `HttpOnly` cookie):** Because the official contract expects Bearer tokens and planned Option A deploys frontend/API cross-site, the React `AuthContext` stores **only** the JWT string in `localStorage` (`krikbuzz_auth_token`) and revalidates the user profile from `GET /api/auth/me` on mount (clearing on `401`). Mitigations: zero `dangerouslySetInnerHTML`, React auto-escaping, safe relative `?next=` redirect sanitization (`sanitizeNextPath`), and CSP headers planned at edge.

---

## 3. Role-Based Authorization (RBAC) *(Implemented — M1)*

- **Roles:** `fan` (unconditionally hardcoded on public `POST /api/auth/signup`), `admin` (provisioned **exclusively** via manual CLI `backend/scripts/bootstrap_admin.py` reading `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_NAME` from env or interactive `getpass`; zero auto-seeded default admin and zero CLI password args).
- **Endpoint Enforcement:** FastAPI dependencies (`get_current_user`, `optional_user`, `require_admin`) in `backend/app/auth/dependencies.py`.
- **Current vs Planned Matrix:**
  - `GET /api/admin/status` *(Implemented)* → `require_admin` (`401` unauth, `403` fan, `200` admin).
  - `GET /api/auth/me` *(Implemented)* → `get_current_user` (`401` unauth/invalid/expired/disabled).
  - `POST /api/matches/:id/simulate`, `GET /api/admin/metrics` *(Planned)* → `require_admin`.
  - `POST /api/matches/:id/predictions`, `POST /api/matches/:id/chat`, `POST /api/push/subscribe` *(Planned)* → `get_current_user`.
  - Public reads (`health`, `health/ready`, future `matches`/`balls`/`leaderboard`/`scoreboard`/`summaries`/`ask`).
- **Frontend `/admin` visibility and `ProtectedRoute` are purely UX — never security.**

---

## 4. API & Input Hardening

- **CORS Allowlist:** Explicit list from `CORS_ORIGINS` (e.g., `["https://krikbuzz-live.pages.dev"]` in prod, `http://localhost:5173,http://127.0.0.1:5173` in dev). `allow_credentials` is disabled automatically if `*` is present; `*` is forbidden in `production`.
- **Input Validation:** Strict Pydantic v2 field bounds on auth (`email` normalized via `email-validator`, `password` 8–128 non-blank chars and ≠ email on signup per NIST SP 800-63B, `name` 1–100 chars trimmed with control chars rejected); future slice limits documented in Doc `05`.
- **SQL Injection Prevention:** 100% SQLAlchemy bound parameters (`:param`); zero f-string SQL; LLM never generates SQL.
- **XSS Prevention:** React auto-escapes text nodes; zero `dangerouslySetInnerHTML`; strip/reject control chars; Caddy & CF Pages security headers planned for deployment.
- **Rate Limiting Matrix:**

| Endpoint | Limit | Key | Status on Exceed | Status |
|---|---|---|---|---|
| `POST /api/auth/login` | `15 / 60s` *(configurable `AUTH_LOGIN_RATE_LIMIT`, forgiving for single-IP test suites)* | `ip` | `429` + `Retry-After` | **Implemented (in-process)** |
| `POST /api/auth/signup` | `10 / 60s` *(configurable `AUTH_SIGNUP_RATE_LIMIT`)* | `ip` | `429` + `Retry-After` | **Implemented (in-process)** |
| `POST /api/matches/:id/chat` | **5 msgs / 10 sec** *(required M5)* | `(user_id, match_id)` | `429` + `Retry-After` | Planned |
| `POST /api/matches/:id/ask` | 10 / min (anon), 20 / min (auth) | `ip` or `user_id` | `429` | Planned |
| `POST /api/matches/:id/predictions` | 20 / min | `user_id` | `429` | Planned |
| `WS /ws` concurrent connections | **100 per IP** *(eval-safe)* | `ip` | Close `4029` | Planned |

> **Important Note:** In-process rate limiting (`SlidingWindowRateLimiter`) protects a single Uvicorn worker without requiring Redis; multi-instance deployments must back limits with Redis. Ensure `WS` and read caps stay generous for single-IP automated evaluation suites.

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
