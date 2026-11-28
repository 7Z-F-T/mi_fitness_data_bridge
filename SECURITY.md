# Security policy

## Sensitive data

Mi Fitness passTokens, user identifiers, SQLite databases, exports, logs, and health records are sensitive. Never include them in issues, pull requests, screenshots, or test fixtures.

## Reporting

Report suspected credential exposure or a vulnerability privately to the repository maintainers before opening a public issue. Include a minimal synthetic reproduction and do not include real account data.

## Supported use

This project is designed for local, single-user access to data the user is authorized to access. A hosted credential proxy, shared-token service, or public internet deployment is outside the supported security model.

## Local web settings

The local web dashboard is loopback-only; `mi-fitness-bridge web --host` refuses any non-loopback address. Its Settings page can submit a Xiaomi `user_id`/`passToken` or an optional AI API key through `POST /api/settings/*`. These requests require the custom `X-Mi-Fitness-Confirm: settings` header, are accepted only as JSON request bodies, and write secrets to the OS keyring. Secrets must never appear in a response, log, URL, `localStorage`/`sessionStorage`, or `config.json`. The browser keeps form values only in memory and clears them after a successful save.

Do not put this API behind a reverse proxy, tunnel, or hosted authentication layer. Sync and coach endpoints never accept credential fields; only the settings endpoints do.

The optional QR sign-in flow is explicitly triggered, experimental, and rate-limited: one session at a time, at most 5 sessions per 10 minutes with a 5-second minimum interval, a 120-second lifetime, and at most 8 Xiaomi long-polls per session. The backend never logs or returns QR/login URLs, cookies, tokens, or user IDs; the QR image data URL is the only value returned because scanning requires it. All Xiaomi URLs must be HTTPS and on `xiaomi.com`/`mi.com`. If Xiaomi rejects the flow (for example with a risk-control error), the UI falls back to pasting the cookie manually. Do not add background polling or automatic retries.

## Database onboarding

`GET /api/system/status` is read-only and may return the local database path so the user can identify or switch it; this is local information, not a credential, but the API must still never be exposed through a proxy or tunnel. `POST /api/database/initialize` only creates or migrates schema and must never delete records. `POST /api/database/switch` requires `X-Mi-Fitness-Confirm: database`, accepts only absolute `.db`/`.sqlite`/`.sqlite3` paths, persists the path in `config.json`, never moves or deletes the old cache, and is refused while a sync is active or when `--db`/`MI_FITNESS_DB_PATH` controls the path. The Windows installer writes the selected data folder only when no configuration exists.

## Desktop packaging

`mi-fitness-bridge desktop` serves the built dashboard and the API from the same loopback origin (`127.0.0.1` only) and opens the local browser. Release artifacts must not contain `.env.local`, SQLite databases, exports, logs, real credentials, or health records. Generated icons contain no user data. Unsigned/unnotarized builds must be labeled as such in the release notes. Do not add public hosting, non-loopback binds, telemetry, or automatic uploads to the packaging path.

The Windows installer is per-user (`%LOCALAPPDATA%\Programs`) and its uninstaller leaves the SQLite cache and keyring credentials in place; the Linux `.deb` installs under `/opt` and likewise does not remove user data. Signing certificates, P12/PFX files, passwords, and app-specific passwords belong only in CI secrets, never in the repository or build scripts. Authenticode signing and Apple codesign/notarization run only when those secrets are configured; otherwise the artifacts are explicitly marked unsigned.

## Optional coach and LLM egress

The `coach` extension is optional and off by default. Its API keys live only in the OS keyring, are configured through interactive `mi-fitness-bridge coach setup` or the loopback web Settings page, and are never accepted in CLI flags, MCP arguments, environment variables, HTTP responses, or `config.json`. The only HTTP request-body path is `POST /api/settings/coach` on loopback with the settings confirmation header.

Remote LLM endpoints require consent recorded by `coach setup` or the web Settings page; localhost/Ollama endpoints are treated as local. Each AI call still needs an explicit user action. Only a minimized weekly training summary is sent: no `user_id`, device ID, GPS, raw samples, workout/sleep IDs, exact dates, or notes. AI-run metadata records provider/model/token/status only; prompts, responses, exception text, and keys must never be logged.

Do not include coach prompts, responses, API keys, or real health summaries in issues, screenshots, or support reports.

## Credential response

If a passToken may have leaked, sign out of the Xiaomi account sessions, refresh credentials, remove local exports/logs containing the token, and inspect Git history before publishing.
