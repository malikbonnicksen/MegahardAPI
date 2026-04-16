# Megahard Jukebox Server

Small CherryPy + Spotify-based playlist server with an admin dashboard.

Spotify integration is isolated in `spotify_service.py` via `SpotifyService`, which wraps Spotipy calls and maps upstream failures to app-level error codes.

## Required environment variables

### Admin authentication (required at startup)

The server will fail to start unless these are configured:

- `ADMIN_USERNAME`
- One of:
  - `ADMIN_PASSWORD_HASH` (bcrypt hash, preferred), or
  - `ADMIN_PASSWORD` (plaintext only for startup hashing)

If required admin variables are missing, startup fails with a clear error.

### Spotify credentials (required at startup)

Provide one of the following:

- `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET`, or
- encrypted credential files (`credentials.enc` + `key.key`)

The server is non-interactive and will not prompt for credentials.

### Runtime configuration (optional)

- `MEGAHARD_HOST` (default: auto-detected local IP)
- `MEGAHARD_PORT` (default: `6666`)
- `LOG_LEVEL` (default: `INFO`)

## Phase 1 behavior summary

- Admin login returns structured JSON and uses secure password verification.
- Admin/public API routes return JSON success/error payloads with explicit HTTP status codes.
- Admin UI supports login/logout, playlist/user activity display, and allowed-genre updates with basic network-failure handling.
- Spotify failures are mapped to safe app-level errors (for example `song_not_found`, `no_active_spotify_device`, `spotify_auth_failed`, `spotify_rate_limited`) without leaking raw upstream exception details.
- For add/queue operations, the track is only persisted locally after Spotify playback/queue action succeeds; if no active device exists, the request fails and local playlist/history are not updated.

## Persistence (Phase 2 Step 1)

Application state is now persisted in SQLite so it survives restarts.

- Default DB path: `megahard_state.db`
- Override with env var: `MEGAHARD_DB_PATH`
- Schema versioning: SQLite `PRAGMA user_version` (current schema version: `1`)

Persisted state:

- playlist entries
- user/song history entries
- admin-managed allowed genres

Still volatile:

- active playback session/device state (`now_playing`, playback start state)

### Lightweight migration/versioning notes

- Startup checks `PRAGMA user_version`.
- New/empty DB (`user_version = 0`) is initialized to schema v1.
- Future schema updates should be added as explicit step functions in `SQLiteStateStore`
  (for example `migrate_v1_to_v2`) and wired through the migration runner.
- If DB schema version is unsupported/incompatible, startup fails clearly instead of silently continuing.

## Spotify resilience notes (Phase 3 Step 2)

- Spotify integration uses small retries for safe read operations (`search`, `artist lookup`, and `device lookup`) on transient upstream failures such as rate limits or temporary service errors.
- Playback/queue mutations are not blindly retried.
- Startup clearly fails if Spotify configuration/auth initialization is unusable.

## App-facing API contract (Phase 4 Step 1)

Machine-readable contract:

- `openapi.json` (OpenAPI 3.0)

Primary client routes:

- `GET /health` → `{ "success": true, "service_status": "ok" }`
- `GET /ready` → readiness checks for persistence/admin auth/Spotify initialization
- `GET /queue` → `{ "success": true, "playlist": [...] }`
- `POST /queue` body: `{ "song": "Artist - Song", "user": "optional" }`
- `GET /history` → `{ "success": true, "history": {...} }`
- `GET /search?q=<text>` → `{ "success": true, "results": [...] }`

Error shape for client-facing routes:

- `{ "success": false, "error": "error_code" }` (with optional `message`)

Common app-facing error codes include:

- `song_required`
- `query_required`
- `song_not_found`
- `no_active_spotify_device`
- `spotify_auth_failed`
- `spotify_rate_limited`
- `spotify_upstream_unavailable`
- `internal_server_error`

Temporary compatibility alias:

- Legacy root route remains available:
  - `GET /` behaves like `GET /queue`
  - `PUT /` behaves like `POST /queue`

### Health vs readiness

- `/health` means the service process is up and responding.
- `/ready` means startup prerequisites are ready (persistence initialized, Spotify initialized, admin auth configured).

## Automated tests

This repo now includes a lightweight `pytest` suite focused on:

- auth/API response contract helpers
- SQLite persistence behavior
- Spotify player behavior with fakes
- Spotify service error mapping/retry boundaries (no real Spotify calls)

Run all tests with:

```bash
pytest
```

## Dependency setup

Runtime dependencies are declared in:

- `requirements.txt`

Development/test dependencies are declared in:

- `requirements-dev.txt` (includes runtime deps + pytest)

Install runtime dependencies:

```bash
python -m pip install -r requirements.txt
```

Install development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

## Running the server (non-interactive)

1. Copy `.env.example` and set real values:
   - `cp .env.example .env`
2. Start server:

```bash
python run_server.py
```

`run_server.py` loads `.env` values if present (without overriding already-exported env vars), then starts `MegahardAPI.py`.

Production/server usage can still run directly with explicit environment variables:

```bash
python MegahardAPI.py
```

## Optional helper commands

If `make` is available:

- `make install`
- `make install-dev`
- `make run`
- `make test`

## Flutter client integration layer

A lightweight Flutter/Dart API layer is included under:

- `flutter_client/lib/megahard_api/`

It contains typed models, a reusable `MegahardApiClient`, and a `MegahardApiException` abstraction aligned with `openapi.json`. See `flutter_client/README.md` for usage.


## Moderated Queue + Rule Engine v1

### State model

Song requests now live in a centralized moderation pipeline with explicit states:

- `pending`
- `approved`
- `rejected`
- `playing`
- `played`

Guests submit requests via `POST /requests`. The server evaluates rules at submission time. In strict mode, passing requests land in `pending`. In party mode, passing requests auto-enter `approved`.

### Rule behavior

Rule checks are centralized in `rule_engine.py` and enforced server-side before persistence:

- optional allowed artist whitelist
- blocked artists
- optional allowed genre whitelist (applies when genre metadata is known)
- blocked genres
- duplicate prevention (against active pending/approved/playing requests)
- max approved queue length

Rule-failed submissions are persisted as `rejected` with a clear `rejection_reason`.

### System modes

Persisted setting `system_mode` supports:

- `strict`: accepted guest requests become `pending`
- `party`: accepted guest requests become `approved`

Mode is exposed publicly through `GET /settings` and can be changed in admin config.

### Admin moderation and configuration

Admin UI now includes:

- pending request list with approve/reject actions
- approved/playing queue list with remove action
- rules editor
- strict/party mode selector

Related API endpoints:

- `GET /admin/requests/pending`
- `GET /admin/requests/approve?request_id=<id>`
- `POST /admin/requests/reject?request_id=<id>`
- `GET /admin/requests/remove?request_id=<id>`
- `GET /admin/config`
- `POST /admin/config`

### Playback ownership and reconciliation

Playback transitions are server-owned:

- only `approved` requests can move to `playing`
- only `playing` requests move to `played`
- `pending` and `rejected` never reach Spotify playback

A lightweight reconciliation step compares current Spotify playback with DB state and repairs drift by marking stale `playing` entries as `played`, then promoting matching/next approved items when possible.

### Migration notes

Schema moved from version `1` to `2`.

Migration creates:

- `song_requests` table (stateful moderation pipeline)
- `settings` table (rules + mode)

Legacy rows from `playlist_entries`/`history_entries` are migrated into `song_requests` as `approved` requests, and previous allowed genres are mapped into the new rules config.


## Join URL / QR onboarding notes

The admin UI now exposes a guest join URL and QR code for low-friction room onboarding.

- Join URL source priority:
  1. Admin-configured `public_join_base_url` (stored in `settings`)
  2. Best-effort inferred URL from request host/proto headers
- Shared QR payload format: `megahard://join?server=<urlencoded_base_url>`
- Flutter guests can paste either the wrapper join URL or direct server base URL.

Limitations:

- Optimized for local network rooms.
- If LAN IP changes, previously shared URLs may become invalid.
- Reverse proxy/custom domain deployments should explicitly set `public_join_base_url`.
- Join URL is convenience onboarding, not authentication.
