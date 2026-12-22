# 08 — Frontend & PWA Design

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 1 (M7 Product Quality, B1 PWA, B2 Push) + Tier 3 (Browser/iOS/Vite PWA Docs) |
| **Related documents** | [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md), [05-api-specification.md](05-api-specification.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [10-security-design.md](10-security-design.md) |
| **Open decisions** | Exact visual theme palette (dark broadcast-first vs light/dark toggle), whether to ship B3 Voice Ask (currently deferred) |

---

## 1. Single Codebase Strategy

**Decision:** Build **one responsive React + Vite + TypeScript + Tailwind CSS application** that functions simultaneously as:
- A rich multi-panel **desktop web dashboard** (`≥ 1024px`)
- A thumb-friendly **mobile web app** (`360px–767px`) with bottom tab navigation
- An **installable offline-capable Progressive Web App (PWA)** with Web Push wicket alerts

Separate React Native / Flutter apps are rejected because they double maintenance during a 5–6 day solo window with zero rubric gain.

---

## 2. Routing & Page Architecture

Using **React Router**:

| Route | Page | Auth | Desktop Layout | Mobile Layout |
|---|---|---|---|---|
| `/` | Match Centre / Landing | Public | Live match hero card (`demo`), instant scoreboard preview, CTA into live dashboard | Stacked card list |
| `/matches/:id` | **Live Match Dashboard** | Public (actions require auth) | Sticky scoreboard header + 2-column grid (Left: Ball-by-Ball / Scorecard / Over Momentum Chart; Right: tabbed Chat / Predictions / Leaderboard / Ask AI) | Sticky compact score bar + bottom tabs (`Feed`, `Predict`, `Chat`, `Ask`, `Board`) |
| `/matches/:id/commentary` | Ball-by-Ball Commentary | Public | Full expanded delivery stream with filters (`All`, `4s/6s`, `Wickets`, `Extras`) | Full-screen list |
| `/matches/:id/predictions` | Predictions | Public read / Auth submit | Current open over card + bucket selector (`0-5`, `6-10`, `11+`) + personal history | Same, single column |
| `/matches/:id/leaderboard` | Leaderboard | Public | Ranked fan table (points, exact, adjacent) + caller highlight row | Compact table |
| `/matches/:id/chat` | Fan Chat | Public read / Auth send | Message stream + rate-limit countdown + moderation feedback banner | Full-height chat |
| `/matches/:id/ask` | Ask the Match | Public / Auth | Suggested prompt chips + Q&A cards showing `grounded` badge & source citations | Full-height Q&A |
| `/login` & `/signup` | Auth | Public | Centered accessible card, inline errors, redirect back to `next` | Same |
| `/profile` | Profile & Settings | Auth | Account info, **Wicket Push Notification toggle**, PWA install guidance (incl. iOS steps), sign out | Same |
| `/admin` | Admin Simulator Console | Admin only *(UI guard + server `403`)* | Start/pause/step ball/set interval/reset cycle + live WS count, AI quota usage, custom test ball injector | Same |

*(Tabs on `/matches/:id` sync cleanly to URL search params or dedicated routes so deep links work from push notifications, e.g., `/matches/demo?tab=feed&seq=42`.)*

---

## 3. Component Hierarchy

```text
AppShell
├── SkipToContentLink
├── TopNavbar (brand, Match Switcher, ConnectionPill, OfflineBanner, AuthMenu)
├── NotificationToastHost (in-app wicket alerts + reconnection notices)
├── InstallPWAPrompt (non-intrusive banner / iOS instructions modal)
├── <Outlet />
│   └── MatchCentrePage (/matches/:id)
│       ├── StickyScoreboardHeader (teams, runs/wkts, overs X.Y, CRR/RRR, target, cycle badge, last 6 balls strip)
│       ├── InningsSummaryBanner (G2 — collapsible 3-highlight recap when innings ends)
│       ├── OverMomentumChart (runs/over bar chart + wicket dots from stored balls — lightweight SVG/Recharts)
│       ├── PrimaryPanel (Desktop Left / Mobile Tab)
│       │   ├── BallByBallFeed (virtualized or windowed last 100 balls, filter pills, commentary status shimmer)
│       │   └── ScorecardView (batting table, bowling figures, fall of wickets)
│       └── SidePanel (Desktop Right / Mobile Tabs)
│           ├── PredictionPanel (open over lock countdown, 0-5/6-10/11+ buttons, submit state, history)
│           ├── LeaderboardPanel (ranked rows, tie-break legend, cycle/cumulative toggle)
│           ├── ChatPanel (message list, composer, 5/10s quota chip, HTTP 422 friendly warning)
│           └── AskMatchPanel (suggestion chips, input, grounded answer card, refusal card, source tag)
└── MobileBottomNav (5 thumb-reachable tabs, 48px min touch targets)
```

---

## 4. State Management Design

| State Domain | Tool | Rationale |
|---|---|---|
| REST fetches (matches list, initial history, scorecard, leaderboard, summaries, profile) | **TanStack Query** | Built-in loading/empty/error states, retries, cache invalidation (`prediction_scored` triggers leaderboard refetch!) |
| High-frequency live WS data (`ballsBySeq`, `orderedSeqs`, `score`, `chatMessages`, `lastSeenSeq`, `wsStatus`) | **Zustand** (with selector hooks) | Atomic updates prevent chat ticks from re-rendering scoreboard or ball rows |
| Auth session (`token`, `user`) | **Zustand** persisted in `localStorage` *(trade-off documented in Doc `10`)* | Hydrates synchronously for route UI and REST `Authorization: Bearer` header |
| Offline snapshot | **IndexedDB (`idb`)** | Stores last scoreboard, last 100 deliveries, `lastSeenSeq`, and `savedAt` timestamp for offline launch (exceeds `localStorage` quotas safely) |

### Critical WS Hook (`useMatchSocket`) Responsibilities
1. Read `lastSeenSeq` from memory / IndexedDB (default `0` on fresh visit, or hydrate from REST latest window first if fresh so brand-new fans don't replay 500 old balls unnecessarily!).
   - Wait — **important UX nuance:** For a **brand-new visitor** (`lastSeenSeq == 0` and no prior snapshot), fetch latest 50 balls + scoreboard via REST first, set `lastSeenSeq = latest_seq`, then open `/ws?matchId=demo&since=<latest_seq>`! For a **reconnecting visitor** (already holds `lastSeenSeq`), open `/ws?matchId=demo&since=<lastSeenSeq>` directly so every missed ball replays in order!
2. Handle `ball`, `commentary` (patch existing ball by `seq` in place!), `chat` (dedupe by `id`), `prediction_scored`, `innings_summary`, `cycle_started`, `replay_complete`.
3. Deduplicate any ball with `seq <= lastSeenSeq`.
4. Detect sequence gaps (`event.seq > lastSeenSeq + 1` during `LIVE`) → call `GET /api/matches/:id/balls?since=<lastSeenSeq>` to self-heal!
5. Track visual connection state: `connecting` | `live` | `replaying` | `reconnecting (attempt N)` | `offline`.
6. Reconnect with exponential backoff + jitter (`0.5s → 30s`), immediately retrying on `window.online` and `document.visibilitychange`.

---

## 5. UX Quality, Loading/Empty/Error States & Accessibility (M7)

| Requirement | Concrete Implementation |
|---|---|
| **Loading states** | Skeleton placeholders for scoreboard, ball feed, leaderboard, and chat; subtle pulse badge while a ball's commentary is `pending` |
| **Empty states** | Clear friendly copy when no predictions placed yet, no wickets fallen, no chat messages yet, or no innings summary ready yet |
| **Error states** | Actionable inline error banners with Retry buttons (never raw JSON stack traces or blank screens); distinct HTTP `422` moderation alert vs `429` cooldown timer vs `409` locked-over banner |
| **Reconnection indicator** | Persistent compact pill in header: green pulsing `LIVE`, amber `Replaying N missed balls...`, red/amber `Reconnecting in 4s...`, slate `OFFLINE — Last updated 14:32:06` |
| **Keyboard navigation** | Skip-to-content link, logical `tabIndex`, arrow-key navigation across tabs (`role="tablist"`), visible focus rings (`focus-visible:ring-2`), Enter-to-send chat/Ask |
| **Screen-reader basics** | Semantic landmarks (`<header>`, `<main>`, `<nav>`, `<aside>`), `aria-live="polite"` region announcing new ball summary, `aria-live="assertive"` on wickets, `aria-label` on icon buttons, accessible table headers (`scope="col"`) |
| **Color & Motion** | Broadcast-inspired high-contrast theme (≥ 4.5:1 WCAG AA contrast); never rely on color alone for wicket/4/6/extra badges (include text labels `W`, `4`, `6`, `WD`, `NB`); respect `prefers-reduced-motion` |

---

## 6. PWA & Offline Architecture (Bonus B1)

Using **`vite-plugin-pwa` (v1.3.0+)** with **`strategies: 'injectManifest'`** and **Workbox 7.4.1** (verified 2026-12-22):
- **Why `injectManifest` instead of `generateSW`?** Custom `push` and `notificationclick` event listeners live cleanly inside our TypeScript service worker (`src/sw.ts`) bundled alongside Workbox precaching.
- **Web App Manifest (`manifest.webmanifest`):**
  - `name`: `"Krikbuzz Live"`
  - `short_name`: `"Krikbuzz"`
  - `display`: `"standalone"`
  - `start_url`: `"/matches/demo"`
  - `scope`: `"/"`
  - `icons`: `192x192`, `512x512` (standard + `maskable`), Apple touch icon `180x180`.
- **Caching Strategy:**
  - **App Shell (JS/CSS/HTML/icons/fonts):** Workbox `precacheAndRoute` (Cache-First with versioned SW updates via `prompt` banner so users aren't reloaded mid-over!).
  - **Read-only Match API (`GET /api/matches`, `/scoreboard`, `/balls`):** `NetworkFirst` with short timeout (`3s`) falling back to Workbox cache / IndexedDB snapshot when offline.
  - **Never cache:** `POST` requests, `/api/auth/*`, `/api/admin/*`, or WebSocket upgrades!
- **Honest Offline UX:** When `navigator.onLine === false` or WS + API both fail:
  - Render the last cached scoreboard + last received deliveries from IndexedDB.
  - Display a prominent banner: **`Offline — showing last saved score from HH:MM:SS. Live updates, chat, and predictions pause until reconnected.`**
  - Disable prediction/chat submission buttons cleanly while offline (never silently queue bogus predictions that would lock after reconnect!).

---

## 7. Wicket Push Notifications Architecture (Bonus B2 — Zero Cost)

### End-to-End Flow

```mermaid
sequenceDiagram
    participant Fan as Fan Device (Browser / Installed PWA)
    participant SW as Service Worker (sw.ts)
    participant API as FastAPI Backend
    participant DB as PostgreSQL (push_subscriptions)
    participant PushSvc as Browser Push Relay (FCM / Mozilla / APNs)

    Note over Fan,SW: 1. Opt-in (Direct User Gesture Required!)
    Fan->>API: GET /api/push/vapid-public-key
    API-->>Fan: { publicKey: "B..." }
    Fan->>Fan: Notification.requestPermission()
    Fan->>SW: registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey })
    SW->>PushSvc: Create subscription
    PushSvc-->>SW: { endpoint, keys: { p256dh, auth } }
    Fan->>API: POST /api/push/subscribe (Bearer JWT)
    API->>DB: Upsert push_subscriptions (validate endpoint SSRF allowlist!)

    Note over API,PushSvc: 2. Wicket Event Fires (Non-blocking!)
    API->>DB: COMMIT wicket delivery (seq=57)
    API--)API: Enqueue push job (never blocks WS!)
    API->>DB: SELECT active subscriptions for match_id
    API->>PushSvc: pywebpush POST (VAPID JWT + AES128GCM encrypted JSON)
    alt 201 Created
        API->>DB: UPDATE last_success_at, failure_count=0
    else 404 Not Found / 410 Gone
        API->>DB: UPDATE is_active=false (auto-prune expired!)
    end
    PushSvc-->>SW: wake SW 'push' event
    SW-->>Fan: showNotification("WICKET! V. Kohli out (64/3)", { tag, data: { url } })
    Fan->>SW: notificationclick → focus/open /matches/demo?seq=57
```

### Enable / Disable Controls
- Toggle in `/profile` and compact bell button in match header (authenticated users).
- Disable calls `subscription.unsubscribe()` in browser AND `DELETE /api/push/subscribe` on backend.
- Automatically handle `pushsubscriptionchange` in SW where supported (Firefox/Safari; partial in Chrome).

### Platform & Browser Compatibility Matrix (Verified 2026-12-22)

| Platform / Context | Web Push Supported? | Critical Caveats |
|---|---|---|
| Chrome / Edge / Brave (Desktop & Android) | Yes | Requires HTTPS (or `localhost` dev) and active Service Worker |
| Firefox (Desktop & Android) | Yes | Same |
| Safari on macOS 13+ (Ventura+) | Yes (16.1+) | Works in regular tab and *Add to Dock* web app |
| **iOS / iPadOS Regular Safari Tab** | **No** | `Notification` is undefined in browser tabs — show clear install instructions! |
| **iOS / iPadOS Home Screen Web App** | **Yes (16.4+)** | User must tap **Share → Add to Home Screen** (Safari 26 on iOS 26 defaults to *Open as Web App* without requiring manifest, though manifest supplies icon/name). Permission MUST be requested from a direct tap handler. **Every push MUST show a visible notification** (APNs rule). |
| iOS In-App WebViews (`WKWebView`, `SFSafariViewController`) | **No** | Links opened inside WhatsApp/Instagram cannot subscribe; prompt user to open in Safari. |

### Payload Rules
- Keep JSON payload tiny (`< 2 KB`, well under RFC 8291 ~4 KB ceiling): `{ "title": "WICKET! IND XI 64/3", "body": "M. Starc bowled R. Sharma (18 off 12) — 6.4 ov", "url": "/matches/demo?seq=43", "tag": "wicket-demo-43" }`.
- `tag` deduplicates duplicate deliveries on client devices.
- Zero sensitive user PII in push payload.

---

## 8. Bonus B3 Evaluation: Voice "Ask the Match"

- **Feasibility:** Using the browser-native `Web Speech API` (`SpeechRecognition` / `webkitSpeechRecognition`) costs **₹0** and requires zero backend audio uploads or Groq Whisper quota (`whisper-large-v3-turbo` is capped at 100 RPD on Dec 2026 free tier!).
- **Caveat:** Uneven support across Firefox, Brave, and some Android WebViews; requires mic permission + text fallback.
- **Decision:** **Defer to last** — only implement if Core (100 pts) + G2 + B1 + B2 are deployed and verified live with buffer before 26 Dec. Always hide/disable mic button cleanly when `SpeechRecognition` is absent.
