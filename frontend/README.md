# Mi Fitness Data Studio

Local-first web dashboard for the data exported by **mi-fitness-data-bridge**.

> **Unofficial and experimental.** This UI is not affiliated with, endorsed by, or
> supported by Xiaomi. It reads the local SQLite cache. The optional Settings page
> submits credentials only to the loopback bridge API for keyring storage; stored
> credentials are never returned to the browser.

## Pages

| Route | Page | Contents |
| --- | --- | --- |
| `/` | 首页 / Home | Today's steps, active calories, sleep stages and score, heart-rate curve, 7-day steps, recent workouts with a detail drawer |
| `/summary` | 运动总结 / Workouts | Day/week/month/year switch, KPI cards, training trend, activity mix, workout leaderboard (all/activity-type filter; pace, duration, calories, distance sort), workout list |
| `/goals` | 目标与教练 / Goals & coach | Local goals, deterministic training profile, AI goal suggestions, and training plans |
| `/settings` | 设置 / Settings | Xiaomi account re-login (whole-cookie paste, two values, or experimental QR scan), and optional AI provider/model/key/consent configuration |

The detail drawer shows per-second heart rate, pace/cadence or speed, altitude,
and a GPS route preview. The route is plotted as an SVG path with no external map
tiles, so nothing leaves the machine.

## Stack

- Vue 3 + TypeScript + Vite
- Vue Router, Pinia, vue-i18n
- ECharts (tree-shaken line/bar charts)
- `@lucide/vue` icons
- `dayjs` for date math

## Run

This project uses **pnpm** (pinned in `package.json` via `packageManager`):

```bash
pnpm install
pnpm dev        # http://127.0.0.1:5173
pnpm build      # type-check + production build into dist/
pnpm preview    # serve the production build locally
```

Vite 8 requires Node.js 20.19+ (or 22.12+). If pnpm is not enabled, run
`corepack enable` (or install pnpm globally) first.

## Data source

The app defaults to **synthetic demo data** from `src/api/mock.ts`; the header
shows a `演示数据 / Demo data` badge. All demo values are generated, contain no
real health records, and are intentionally labeled.

When the built dashboard is served by the Python backend (`mi-fitness-bridge
desktop` or `web`), the backend injects
`window.__MI_FITNESS_RUNTIME__ = { apiBase: '/api' }` into `index.html`. The app
prefers that runtime value over `VITE_API_BASE_URL`, so a packaged build talks to
the same-origin API automatically. Static builds such as the GitHub Pages demo
never receive the injection and keep using synthetic data.

On first run the app calls `GET /api/system/status`. A missing or uninitialized
SQLite cache produces a prominent banner with **Initialize database**; Settings →
Data storage shows the current path/source and can initialize or switch to another
`.db` file. Switching never moves or deletes the old cache.

To connect the real local cache during `pnpm dev`, start the bridge's local API:

```bash
# from the repository root
pip install -e '.[web]'
mi-fitness-bridge web --host 127.0.0.1 --port 8765
```

Then set:

```bash
# frontend/.env.local (gitignored by *.local); see .env.example
VITE_API_BASE_URL=http://127.0.0.1:8765/api
```

> Vite reads environment files at startup. Restart `pnpm dev` after creating or
> changing `.env.local`, otherwise the app keeps using the synthetic demo data.

For the packaged/desktop path, build once and let the backend serve the build:

```bash
pnpm build
# from the repository root
mi-fitness-bridge desktop
```

A browser cannot open the SQLite file directly, so the Python bridge exposes a
local FastAPI service. Query endpoints open SQLite with `mode=ro`; the explicit
`POST /api/sync` action uses credentials already stored in the OS keyring and
writes the local cache. Credentials and AI keys can be submitted only through
`POST /api/settings/*`, which requires `X-Mi-Fitness-Confirm: settings`, writes
to the OS keyring, and never echoes them. The server refuses non-loopback bind
addresses. See [`../docs/web-api.md`](../docs/web-api.md) for status codes, error
envelopes, sync history, account selection, and security notes.

The header **Sync** panel calls `GET /api/sync/status` to show each dataset's
last sync time/status and starts an incremental sync by default via
`POST /api/sync` with the required `X-Mi-Fitness-Confirm: sync` header. A full
sync checkbox maps to `full=true`, which ignores the watermark but still uses
the default lookback window (30 days) — it is not an all-history sync. The
panel also offers a date range mode with a quick month picker; one request is
limited to 31 inclusive days and the selected range overrides the watermark.

### API contract

Paths below are relative to `VITE_API_BASE_URL` (for example
`http://127.0.0.1:8765/api`). Response shapes are defined in
`src/api/types.ts` and serialized as camelCase JSON.

| Method + path | Returns |
| --- | --- |
| `GET /home?date=YYYY-MM-DD` | `HomeSummary` (today's activity, sleep, heart-rate samples, 7-day activity, recent workouts) |
| `GET /workouts?limit=20` | `Workout[]` |
| `GET /workouts/{workoutId}` | `WorkoutDetail` (`workout`, `samples`, `gps`) |
| `GET /workouts/summary?range=day\|week\|month\|year&anchor=YYYY-MM-DD` | `WorkoutSummary` (buckets, totals, type mix, workouts) |
| `GET /goals` | Legacy `Goal[]` placeholder (currently `[]`) |
| `GET /settings/account` | `AccountSettings` (configured flag, masked user ID, region, keyring warning) |
| `POST /settings/account` | Validates `{userId?, passToken, region?}` (userId may be omitted when one is already stored) and stores the rotated token in the OS keyring; requires `X-Mi-Fitness-Confirm: settings` |
| `POST /settings/account/qr` | Starts an experimental, one-at-a-time Xiaomi QR session; returns a QR data URL and strict polling metadata; requires the settings header |
| `GET /settings/account/qr/{sessionId}` | Returns `pending`/`success`/`expired`/`cancelled`/`error`; only polls the local backend |
| `POST /settings/account/qr/{sessionId}/cancel` | Cancels the session and stops backend long-polls; requires the settings header |
| `GET /settings/coach` | `CoachSettings` (provider/model/base URL, key configured, endpoint kind, consent state) |
| `POST /settings/coach` | Saves non-secret AI settings and an optional write-only `apiKey`; requires the settings confirmation header |
| `GET /coach/status` | `CoachStatus` (AI/provider key/consent/schema state) |
| `GET /coach/overview?weeks=12` | `CoachOverview` (profile, goals, plans, suggestions) |
| `GET /coach/profile?format=local\|llm` | Local profile or minimized LLM payload preview |
| `GET/POST /coach/goals...` | Goal list/detail/create/update/archive; writes need `X-Mi-Fitness-Confirm: coach` |
| `GET/POST /coach/plans...` | Plan list/detail/generate/activate/archive; writes need the coach confirmation header |
| `POST /coach/recommendations` | Rule suggestions, or AI suggestions with `useLlm` + `consent` |
| `GET /sync/status` | `SyncStatus` (active state + per-dataset last status/counts/source) |
| `POST /sync` | `SyncStartResponse`; headers `Content-Type: application/json`, `X-Mi-Fitness-Confirm: sync`; body `{dataTypes?, full?, startDate?, endDate?}`; starts a background sync; explicit dates are inclusive and limited to 31 days |

Mapping to the bridge's SQLite tables:

- `daily_activity` → `HomeSummary.activity` and weekly activity
- `sleep_sessions` → `HomeSummary.sleep`; parse `stages` JSON
- `heart_rate_samples` → `HomeSummary.hrSamples`
- `workouts` → `Workout`
- `workout_detail_samples` + `workout_gps_points` → `WorkoutDetail.samples/gps`
- `body_measurements`, `spo2_samples`, `stress_samples`, `abnormal_heart_beat_events`
  are available for future pages

Aggregation notes:

- Sleep views use the **local wake date** (`end_at`) for main-sleep summaries;
  raw sessions and exports use `start_at`.
- Missing values must stay `null`/`—`; do not turn them into zero.
- `workout_detail_samples.cadence` is **step cadence (spm)**. Cycling cadence
  (channel 50) is parsed but not persisted in the current schema.
- `daily_activity.active_minutes`, `floors`, and `total_kcal` are often `NULL`
  because the cloud adapter does not populate them currently.

## Security and privacy

- Keep this app local (`127.0.0.1`). Do not deploy it publicly: the cache contains
  plaintext `user_id` and sensitive health records. The bridge refuses to bind a
  non-loopback address.
- The Settings page accepts `user_id` / `passToken` only for an explicit submit to
  the local API. It can also parse a whole Cookie header client-side; the raw
  string is held in component memory only and is cleared as soon as the two
  values are extracted. Parsed values are cleared after a successful save and are
  never written to `localStorage`, `sessionStorage`, or a URL. The API stores the
  rotated token only in the OS keyring and never returns it.
- Experimental QR sign-in: the backend fetches the QR image and long-polls Xiaomi
  under strict limits (one session, 5 creations/10 min, 120 s lifetime, ≤8 polls).
  The browser only receives the QR image and polls the local status endpoint; it
  never sees `lp`/`loginUrl`/cookies/tokens. Cancellation or leaving the page stops
  the backend session. If Xiaomi rejects the flow, use whole-cookie paste.
- The Settings page links to the official Xiaomi sign-in page but does not capture
  the login result; you copy the cookie values yourself.
- No telemetry, analytics, external fonts, map tiles, or third-party APIs are used by the browser. The optional coach backend may call a user-configured LLM after explicit consent; the browser never receives the key.
- Coach AI is off by default. Configure provider, model, key, and remote consent on
  the Settings page (or in the terminal with `mi-fitness-bridge coach setup`). The
  web page shows the minimized payload and directs you to Settings when consent is
  missing.
- Goals, plans, and the training profile stay in local SQLite. The UI never
  renders `userId`, raw GPS, API keys, prompts, or model responses.

## Design reference

See [`../docs/设计手稿.md`](../docs/设计手稿.md) and [`../docs/coach.md`](../docs/coach.md).
The goals page now covers local goals, deterministic recommendations, and
training plans; AI suggestions remain optional.
