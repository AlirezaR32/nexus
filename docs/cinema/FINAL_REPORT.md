# NEXUS Cinema — Final Report

Date: 2026-12-24
Repository: `https://github.com/AlirezaR32/nexus`
Branch: `feature/nexus-cinema-platform`
Base: `main` at `635e5cb`
Pull request: **https://github.com/AlirezaR32/nexus/pull/1**

---

## 1. Result

The existing NEXUS Cinema page was a file list with an admin-cookie video
player. It is now a LAN cinema platform with three components:

1. **NEXUS Server** — a versioned Cinema API with independent accounts, device
   pairing, playback sessions, real-time control and authenticated streaming,
   plus a rebuilt admin experience.
2. **NEXUS Cinema TV** — a native Android TV app with D-pad navigation,
   pairing, browsing, playback and remote command handling.
3. **NEXUS Cinema Mobile** — a native Android phone app with local playback,
   history, continue watching and TV remote control.

Both Android apps share one Kotlin core module, so the API client, token
storage, WebSocket client, models and playback-state reducer are implemented
once.

No existing NEXUS feature was removed. Jellyfin, the file manager, downloads,
VPN, terminal, approvals and the rest of the panel are unchanged. The legacy
`/api/cinema` endpoints remain available for the Jellyfin tab.

---

## 2. Deliverables

| Deliverable | Location | Verified |
|---|---|---|
| Cinema backend | `backend/app/cinema/` | 67 backend tests pass |
| Backend tests | `backend/tests/` | `pytest -q` |
| Admin Cinema UI | `frontend/source/src/pages/Cinema.tsx`, `components/cinema/` | production build + type check pass |
| Android shared core | `android/core/` | 17/17 unit tests pass |
| Android mobile source | `android/mobile/` | debug APK builds |
| Android TV source | `android/tv/` | debug APK builds |
| Mobile debug APK | `download/nexus-cinema-mobile-debug.apk` | 14 MB, signed, verified |
| TV debug APK | `download/nexus-cinema-tv-debug.apk` | 13 MB, signed, Leanback launcher verified |
| GitHub Actions | `.github/workflows/{backend,frontend,android-mobile,android-tv}.yml` | workflows committed |
| API documentation | `docs/cinema/API.md` | — |
| Installation guide | `docs/cinema/INSTALL.md` | — |
| Testing report | `docs/cinema/TESTING.md` | — |
| Known limitations | `docs/cinema/KNOWN_LIMITATIONS.md` | — |
| Implementation audit | `docs/cinema/IMPLEMENTATION_AUDIT.md` | — |
| Final report | this file | — |

The APKs are also produced by CI and uploaded as workflow artifacts.

---

## 3. Commits

| Hash | Subject |
|---|---|
| `d69722f` | chore: add gitignore, dependency manifests and implementation audit |
| `1b30956` | feat(cinema): add accounts, devices, sessions, streaming and library backend |
| `dd815e9` | feat(cinema): rebuild the admin Cinema experience |
| `4a06af8` | feat(android): add shared core, mobile app and Android TV app |
| `93be7af` | ci: add backend, frontend and Android workflows with API and install docs |

This report is committed after those five commits; the branch history contains
the exact final hash.

Diff against `main`: **142 files changed, 14,847 insertions, 604 deletions**.

---

## 4. What was implemented

### 4.1 Backend

**Independent authentication**
- Separate `cinema_users` table; no relation to NEXUS `users`.
- scrypt password hashing (same parameters as NEXUS), opaque access tokens
  (1 h) and refresh tokens (30 d) stored only as HMAC-SHA256 hashes.
- Registration (can be disabled), login, refresh rotation, logout, logout-all,
  password change with full revocation, per-IP lockout (5 failures / 15 min).
- Cinema tokens are rejected by `/api/cinema/v1/admin/*`; admin cookies are
  rejected by client routes.

**Devices and pairing**
- `cinema_devices` with `pending|approved|revoked`.
- TVs start pending and receive a six-digit code; phones self-approve.
- Approval by a phone on the same account or by the NEXUS admin.
- Heartbeat, last-seen/IP/user-agent, multi-TV support, revocation.
- Tokens are bound to a device; revoking a device kills its tokens.

**Playback sessions**
- Create/resume, PLAY, PAUSE, RESUME, STOP, SEEK, SET_VOLUME, SET_SUBTITLE,
  SET_AUDIO_TRACK.
- Server-side position, duration, volume, track selection and status.
- Monotonic `revision` per session; clients ignore stale frames.
- One active session per device; a per-user concurrency cap (default 4).
- History upsert, continue-watching threshold, completion percentage, clear
  history.

**Real-time channel**
- `/api/cinema/v1/ws` authenticated by `Authorization: Bearer` or
  `Sec-WebSocket-Protocol: nexus.<token>` — never by URL.
- `hello`, `resume`, `playback_state`, `ack`, `device_updated`, `error`, `pong`.
- Heartbeat timeout (120 s) and reconnect snapshot.

**Library**
- DB-backed `cinema_media` rows; no directory walk on page load.
- Background single-flight scan with throttling, size+mtime change detection,
  up to four ffprobe workers, orphan marking, `truncated` reporting and a
  persisted last-scan summary.
- Title/series/episode/year parsing, sidecar subtitle discovery, embedded
  audio/subtitle streams, local poster/backdrop discovery.
- Search, genre/year/kind/collection filters, sorting, pagination, facets.
- Collections: manual and "build from folder".
- TMDB enrichment as an explicit admin action with cached artwork.
- Hide/unhide and forget (row only — never the file).

**Streaming**
- `GET /media/{id}/stream` with `Range`, correct `Content-Type`,
  `Content-Length`, `Accept-Ranges`, 206/416, HEAD, `no-store`.
- Paths resolved from the database and re-jailed with `realpath`; secret
  filenames refused.
- Sidecar subtitles served with the right MIME type.
- Optional ffmpeg remux for containers the client cannot decode.

**Film2Media online catalog**
- Search via the site's `/quick-search` JSON endpoint.
- Post parsing groups download links by Persian dubbed / hardcoded subtitle /
  other, with quality and encoder labels.
- Mirror fallback; only configured hosts are requested; only http(s) links are
  handed to aria2.
- Downloads go to the configured folder and enter the library on the next scan.

**Legacy fix**
- The old cover endpoint used a string-prefix path check. It now uses
  `Path.is_relative_to()` after `resolve()`.

### 4.2 Admin UI

- **Library**: stats, search, genre/year filters, sort/order, responsive poster
  grid, load more, loading/empty/error states, scan progress.
- **Movie details**: backdrop, poster, overview, genres, rating, file facts,
  audio tracks, subtitle tracks, play (direct/remux), TMDB enrichment,
  hide/unhide, forget.
- **Online**: Film2Media search, result cards, post details with grouped
  download links, aria2 scheduling, members-only badge.
- **Jellyfin**: preserved read-only tab.
- **Devices**: cinema accounts (enable/disable, revoke tokens) and devices
  (approve, revoke, remove), with pending counts.
- **Manage**: scan, force scan, cleanup missing, hide/unhide, forget.
- TypeScript checking is now real (`tsc --noEmit`); the previous build used
  `--noCheck`.

### 4.3 Android TV

- Kotlin + Jetpack Compose + Media3/ExoPlayer.
- Server setup with health validation.
- Cinema login, six-digit pairing screen with polling, approval handling.
- D-pad library with focus scale and accent borders, search, rows for movies,
  episodes, recently added and continue watching.
- Detail screen with large typography and a focused Play button.
- Player with custom TV overlay: play/pause, stop, ±10 s, volume, subtitles,
  audio tracks.
- WebSocket command handling with revision checks; the phone's commands are
  applied to the player and local actions are echoed to the server.
- Reconnect and error states.

### 4.4 Android Mobile

- Server setup with health validation.
- Independent registration/login with token persistence.
- Library, search, sorting, continue watching.
- Detail screen with Play and **Play on TV** (device picker).
- Local ExoPlayer playback with bearer-authenticated data source, sidecar
  subtitle configurations, audio/subtitle selection, seek and volume.
- **TV remote**: paired TV list, current session state, play/pause/stop,
  ±10 s, volume, subtitles and audio. The UI reflects the state reported by the
  TV, not just the command sent.
- Device pairing screen.

### 4.5 CI

| Workflow | Runs | Artifact |
|---|---|---|
| `backend.yml` | pip install, compile check, pytest | test report |
| `frontend.yml` | `npm ci`, `npm run build` | production bundle |
| `android-mobile.yml` | core unit tests, `:mobile:assembleDebug` | mobile APK |
| `android-tv.yml` | core unit tests, `:tv:assembleDebug` | TV APK |

All workflows use the built-in `GITHUB_TOKEN` with `contents: read`. No secrets
or personal access tokens are committed.

---

## 5. Testing results

| Gate | Result |
|---|---|
| Backend `pytest -q` | 68 collected, **67 passed**, 1 skipped |
| Frontend `npm run build` | **passed** (type check + Vite build) |
| Android `:core:testDebugUnitTest` | **17/17 passed** |
| Android `:mobile:assembleDebug` | **passed** |
| Android `:tv:assembleDebug` | **passed** |
| APK verification | `aapt dump badging`, `apksigner verify`, Leanback launcher |

Details and the requirement-to-test mapping are in `docs/cinema/TESTING.md`.

**Real-device status:** no Android emulator and no physical phone/TV were
available in the sandbox. On-device playback, D-pad focus behaviour, pairing
against a real television and remote-control latency were **not executed**.
The APKs build, the shared logic is unit-tested, and the server side of every
client call is covered by the backend suite. This distinction is recorded in
`TESTING.md` and `KNOWN_LIMITATIONS.md`.

---

## 6. Security review

- LAN-only: the existing private-network allowlist is unchanged; there is no
  public listener or remote access.
- Separate auth realms; a cinema token cannot reach admin routes and an admin
  cookie cannot reach client routes.
- Passwords: scrypt. Tokens: random 32-byte values stored as HMAC hashes.
- Tokens in transit: `Authorization` header; WebSocket uses the header or the
  subprotocol, never a query string.
- Streaming: media ids only, database-resolved paths, `realpath` jail,
  secret-filename refusal, hidden media 404, missing files 410.
- Device authorization: pending/revoked devices cannot stream or create
  sessions; approval is explicit.
- Rate limiting on cinema login and registration.
- Film2Media: host allowlist, no credentials in URLs, only http(s) download
  links passed to aria2.
- No credentials, API keys or tokens in source control (verified by scan).
- Existing NEXUS protections (CSRF origin check, audit log, aria2 secret
  server-side) were preserved.

---

## 7. Repository hygiene

- Added `.gitignore` for Python caches, virtualenvs, databases, Node modules,
  frontend build output, Gradle/build outputs, APKs, local properties and IDE
  files.
- Removed 38 tracked `__pycache__` / `.pyc` files.
- Added `backend/requirements.txt` and `requirements-dev.txt`.
- Replaced the stale `bun.lock` with `package-lock.json` for reproducible npm
  CI.
- No generated APKs, build directories or local SDK paths are tracked.
- Documentation lives under `docs/cinema/`.

---

## 8. Decisions and trade-offs

1. **SQLite remains the source of truth** for the library. This enables search,
   filters, history and fast startup without repeated directory walks.
2. **No HLS/transcoding.** Direct play with Range covers the target containers;
   AVI/TS/WMV get an on-demand remux. True transcoding is documented as a
   future extension.
3. **Jellyfin stays separate** to avoid duplicate records for the same file.
4. **TV approval is explicit**; phones self-approve because they already hold
   the user's credentials.
5. **Film2Media is an online catalog, not a library source**; downloads go
   through aria2 and appear after a scan.
6. **Registration is open by default** for a household LAN and can be disabled
   with one environment variable.

---

## 9. Known limitations

The full list is in `docs/cinema/KNOWN_LIMITATIONS.md`. The most important:

- LAN only; no remote access.
- No HLS or true transcoding.
- Scan limit (50,000 files) and single-flight scanning.
- Episodes are rows grouped by series name, not a separate series entity.
- Film2Media depends on the site's availability and markup.
- No parental controls/profiles; hiding is global.
- Android: no real-device test run in this environment; embedded track selection
  is language-based; debug APKs are signed with the debug key.

---

## 10. Installation and connection

Full instructions: `docs/cinema/INSTALL.md`.

Quick path:

```bash
cd backend && pip install -r requirements.txt
export NEXUS_CINEMA_ROOTS=/home/alireza/media
uvicorn app.main:app --host 0.0.0.0 --port 8787

cd ../frontend/source && npm ci && npm run build
```

1. Open `http://<server>:8787`, sign in as the NEXUS admin, open **Cinema**,
   run **Scan**.
2. Install the mobile APK, enter the server address, create a cinema account.
3. Install the TV APK, sign in with the same account, note the six-digit code.
4. On the phone open **TV → Pair a TV**, enter the code.
5. Play a title on the phone or tap **Play on TV**; control the TV from
   **TV → Control**.

---

## 11. Branch and pull request

- Branch: `feature/nexus-cinema-platform`
- Pull request: https://github.com/AlirezaR32/nexus/pull/1
- `main` was not modified; no force-push was used.
