# NEXUS Cinema — Implementation Audit

Audit date: 2026-12-24
Audited commit: `635e5cb` (`NEXUS v1.0.5: cinema panel, file manager, downloads, Jellyfin/TMDB integration`)
Auditor: NEXUS Cinema platform work (branch `feature/nexus-cinema-platform`)

This document records what existed before the Cinema platform work, what was
broken or missing, and the architecture that replaced it. It is deliberately
concrete: every claim points at a file and, where useful, a symbol.

---

## 1. Existing functionality (kept)

### 1.1 NEXUS core

| Area | Implementation | Status |
|---|---|---|
| FastAPI application | `backend/app/main.py` — lifespan, exception handler, security middleware, static SPA mount | Working |
| Admin authentication | `backend/app/security.py` — scrypt password hashes, opaque session tokens, HTTP-only cookie, 5 failures / 15 min lockout | Working |
| Network policy | `security.ip_allowed()` — loopback, RFC1918, Tailscale CGNAT only; `NEXUS_ALLOW_PUBLIC=0` | Working, LAN-only |
| CSRF guard | `security.require_same_origin()` on unsafe methods | Working |
| Database | `backend/app/db.py` — SQLite WAL, `Base.metadata.create_all`, additive column migration | Working, minimal |
| File manager | `backend/app/adapters/files.py` — path jail to `NEXUS_FILE_ROOTS`, secret-name refusal, trash delete, privileged helper fallback | Working |
| Media streaming | `backend/app/routers/data.py::files_raw` — HTTP Range, correct `Content-Length`, 416 handling; `files_stream` — ffmpeg remux fallback | Working |
| Downloads | `backend/app/routers/downloads.py` — aria2 JSON-RPC bridge, loopback only, secret never leaves the server | Working |
| Jellyfin | `backend/app/routers/cinema.py` — `/api/cinema/jellyfin/*` read-only proxy | Working when configured |
| TMDB covers | `backend/app/routers/cinema.py::cinema_cover` — search + poster download | Working when key configured |
| Admin UI shell | `frontend/source/src/components/Shell.tsx`, `ui.tsx`, `index.css` — dark NEXUS design system | Working |
| Cinema page | `frontend/source/src/pages/Cinema.tsx` — local file grid, Jellyfin tab, download box, cover fetch | Partial |

### 1.2 Cinema page as shipped (v1.0.5)

`Cinema.tsx` provided four blocks: local video cards, a Jellyfin item grid,
an aria2 "schedule download" form and a TMDB "fetch cover" form. Playback opened
a `<video>` element on `/api/files/raw?path=...`, which already supported HTTP
Range. This was a usable admin file player, not a cinema platform.

---

## 2. Incomplete functionality

1. **No library model.** `CinemaItem` (`backend/app/models.py:252`) exists but is
   never written or read. The page re-scanned the filesystem on every request.
2. **No metadata.** Titles were raw filenames; no year, overview, genre, rating,
   artwork, resolution, codec or duration. TMDB was a one-off cover downloader,
   not a metadata source, and it was not linked to a media item.
3. **No search, filtering, sorting or pagination.** The grid rendered up to 500
   files in mtime order.
4. **No movie details view.** No overview, tracks, subtitles, file information or
   playback history.
5. **No subtitle or audio-track discovery.** The player exposed only the default
   tracks of the container.
6. **No cinema accounts.** Every request reused the NEXUS administrator session
   (`router = APIRouter(prefix="/api/cinema", dependencies=[Depends(security.current_user)])`).
7. **No devices, pairing, remote control or playback sessions.** The concepts did
   not exist in the schema or API.
8. **No real-time channel.** The only WebSocket (`/api/metrics/live`) is for host
   metrics.
9. **No Android applications.**
10. **No tests, no CI, no dependency manifest.** `backend/` has no
    `requirements.txt`; the repository has no `.gitignore` and 38 tracked
    `__pycache__` / `.pyc` files.
11. **Frontend type checking disabled.** `package.json` builds with
    `tsc -b --noCheck`, so TypeScript errors never failed a build.

---

## 3. Security problems

| # | Finding | Location | Risk | Resolution |
|---|---|---|---|---|
| S1 | Cover endpoint used a string-prefix jail: `str(p).startswith(str(COVER_DIR.resolve()))`. A sibling directory such as `covers_backup` passes the check. | `routers/cinema.py:291-295` | Path traversal to arbitrary readable files if an attacker controls the path | Replaced by `Path.is_relative_to()` + `resolve()` in the new poster/subtitle endpoints |
| S2 | Full directory scan on every `GET /api/cinema`, triggered by a 15 s poll. No lock, no cache, no depth/size accounting beyond a silent 800-file cap. | `routers/cinema.py:70-136`, `Cinema.tsx:32` | CPU/IO exhaustion; silent truncation | DB-backed library, single-flight background scan, explicit scan API |
| S3 | Silent truncation: `_scan_videos(limit=800)` stops without telling the caller how many files were skipped. | `routers/cinema.py:70, 109` | Users believe the library is complete | Scanner reports `scanned`, `added`, `updated`, `missing`, `truncated` |
| S4 | `CinemaItem` table unused, so there was no authorization boundary between "files the admin can browse" and "media a cinema client may stream". | `models.py:252` | Design gap | `CinemaMedia` rows are the only streaming source; path is never accepted from the client |
| S5 | No rate limit on the new public surface (registration/login would have been unprotected if added naively). | — | Brute force | Per-IP cinema limiter (5 failures / 15 min), token hashing, revocation |
| S6 | `cinema_cover_file` accepted an absolute path from the query string. Even with the prefix check this is a fragile API shape. | `routers/cinema.py:286` | Information disclosure if the check regresses | Poster/subtitle endpoints take a media id and resolve the path server-side |
| S7 | No device authorization: any valid admin cookie could stream any file inside the roots, and the same cookie is used for terminal/backups. | Existing design | Over-privileged playback | Cinema bearer tokens are scoped to cinema users and devices; admin streaming stays on `/api/files/raw` |
| S8 | Tokens would have appeared in logs if passed as query parameters (common ExoPlayer pattern). | — | Credential leakage | Bearer header for streaming; WebSocket auth via `Sec-WebSocket-Protocol`, never the URL |

Existing protections that were verified and kept: `ip_allowed()` LAN allowlist,
same-origin CSRF check, scrypt hashing, `realpath` jail in `files._resolve`,
secret-filename refusal, aria2 secret server-side only, audit log on mutating
actions.

---

## 4. Technical debt

- `routers/cinema.py` imports `json` twice (`json` and `json as _json`) and has
  dead code (`rp = files_adapter._resolve(path) if False else None`).
- `db.init_db()` writes `schema_version = 2` without a real migration list; only
  seven additive columns are handled. There is no framework for future changes.
- `Cinema.tsx` is one 273-line component mixing data fetching, download
  scheduling, cover lookup and playback.
- `Downloads.tsx` / `downloads.py` hardcode `/home/alireza/media`.
- `bun.lock` is committed while CI would need npm; no lockfile strategy.
- `CinemaItem` and `VpnProfile` models are unused or partially used.
- No OpenAPI exposure (`docs_url=None`) and no API documentation.
- No health checks for the cinema subsystem.
- Frontend `usePoll` keeps polling after a 401; no global session-expiry handling.

---

## 5. Required improvements (implemented in this branch)

### 5.1 Library

- New `CinemaMedia` table: one row per video file, stable id, path, title,
  parsed kind/series/season/episode, year, overview, genres, rating, duration,
  resolution, codecs, bitrate, size, mtime, subtitles, audio tracks, artwork,
  `hidden` and `missing` flags.
- Background scanner with a single-flight lock, per-root progress, mtime/size
  change detection, ffprobe enrichment for new/changed files only, orphan
  marking, explicit `truncated` reporting and a persisted last-scan summary.
- Title parser for `Movie.Name.2019.1080p.BluRay.x264.mkv`, `S01E02` and
  `1x02` patterns; series name from the parent folder when the structure is
  `Series/Season 1/...`.
- Sidecar subtitle discovery (`.srt`, `.ass`, `.ssa`, `.vtt`, `.sub`) plus
  embedded subtitle/audio streams from ffprobe.
- Search (title/series/overview), genre and year filters, sort by title, added,
  year, rating, size; pagination; facet counts.
- Collections: manual collections and "build from folder" grouping; client
  filtering by collection slug.
- Artwork priority: local sidecar poster → cached TMDB poster → generated
  placeholder on the client. TMDB enrichment is explicit (admin action) and
  cached on disk.
- Empty, loading, error and partial-scan states in the admin UI.

### 5.2 Admin experience

- Rebuilt Cinema page with Library / Online / Jellyfin / Devices tabs.
- Responsive poster grid, detail modal with tracks and file facts, in-browser
  playback through the existing range endpoint, scan controls, missing-file
  cleanup, hide/unhide, metadata refresh.
- Film2Media (Online) tab: search, result cards, post details with grouped
  download links, schedule via the existing aria2 bridge.
- Jellyfin tab preserved unchanged in behaviour.
- No unrelated visual language: same panels, accent colour, typography and
  focus states as the rest of NEXUS.

### 5.3 Cinema backend

- Independent cinema accounts (scrypt), opaque hashed access/refresh tokens,
  rotation, logout, logout-all, per-IP rate limiting.
- Device registry with TV pairing codes, approval (mobile PIN or admin panel),
  revocation, last-seen tracking and multi-TV support.
- Playback sessions with revisioned state, commands, history, continue-watching,
  per-device exclusivity and per-user concurrency limits.
- Authenticated WebSocket with command validation, state broadcast, resume
  snapshots, heartbeat and reconnect support.
- Range streaming resolved by media id only; `Content-Type`, `Content-Length`,
  `Accept-Ranges`, 206/416, HEAD, no-store, secret-file and realpath jail.
- Optional ffmpeg remux for containers a client cannot decode (documented as a
  fallback; HLS was evaluated and deliberately not shipped — see §7).

### 5.4 Android

- Shared `core` Gradle module (API client, token store, WebSocket client,
  playback-state reducer, models) used by both apps.
- Mobile: server setup, register/login, library, detail, local playback,
  history/continue watching, TV list, remote control, volume/subtitle/audio.
- TV: server setup, login, pairing code screen, D-pad library, detail, playback,
  command handling, reconnection and error states.

### 5.5 Quality

- Backend pytest suite, JVM unit tests for protocol/state logic.
- GitHub Actions for backend, frontend, mobile and TV; debug APK artifacts.
- Repository hygiene: `.gitignore`, untracked caches, `requirements.txt`,
  lockfile strategy, API/install/testing documentation.

---

## 6. Final implementation architecture

```text
┌────────────────────────────── LAN (RFC1918 / loopback / Tailscale) ─────────────────────────────┐
│                                                                                                  │
│  Android TV app ─────────┐                                                                        │
│   Compose + Media3      │        HTTP (LAN)                                                       │
│   Bearer token          │                                                                        │
│                         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────────────────────┐   │
│  │ NEXUS Server (FastAPI)                                                                    │   │
│  │                                                                                            │   │
│  │  /api/cinema/v1/auth/*        register, login, refresh, logout, me (cinema accounts)      │   │
│  │  /api/cinema/v1/devices/*     register, pair-code, pair, list, status                     │   │
│  │  /api/cinema/v1/sessions/*    create, command, stop, history                              │   │
│  │  /api/cinema/v1/media/*       library, detail, stream (Range), subtitles, poster          │   │
│  │  /api/cinema/v1/ws            authenticated real-time playback channel                    │   │
│  │  /api/cinema/v1/admin/*       library management, scan, metadata, online, users, devices  │   │
│  │                                                                                            │   │
│  │  cinema/                                                                                    │   │
│  │    security.py  tokens, hashing, dependencies, rate limit                                 │   │
│  │    library.py   scanner, title parser, ffprobe, subtitles, collections, queries           │   │
│  │    sessions.py  session manager, command validation, notifier                             │   │
│  │    streaming.py range parser, file streaming, remux                                       │   │
│  │    online.py    Film2Media search + post parser (mirror fallback)                         │   │
│  │    ws.py        WebSocket endpoint and hub                                                │   │
│  │    models.py    cinema schema (users, tokens, devices, media, sessions, history)          │   │
│  │                                                                                            │   │
│  │  SQLite (WAL): existing NEXUS tables + cinema tables, additive migration                  │   │
│  └──────────────────────────────────────────────────────────────────────────────────────────┘   │
│                         │                        │                                            │
│                         ▼                        ▼                                            │
│              Android mobile app          NEXUS admin panel (browser)                          │
│              local playback or           cookie session, library management,                  │
│              remote control for TV       online downloads, device approval                    │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘

Playback path when the phone controls the TV:
  phone ──WS command──▶ NEXUS ──WS state──▶ TV ──HTTP Range (Bearer)──▶ NEXUS ──▶ file
The video never passes through the phone.
```

### 6.1 Trust boundaries

| Boundary | Mechanism |
|---|---|
| Internet → NEXUS | `ip_allowed()` rejects non-private addresses; no public listener |
| Cinema user → media | Bearer access token, device must be `approved`, media must exist and not be `missing`/`hidden` |
| Device → TV control | Commands are accepted only for a session owned by the same cinema user; the origin device id is broadcast so the sender can ignore echoes |
| Client → filesystem | Only media ids are accepted; paths are resolved from the database and re-jailed with `realpath` |
| Admin → cinema | NEXUS admin cookie; separate router and dependencies; cinema tokens can never call admin endpoints |
| Tokens at rest | Access and refresh tokens stored as SHA-256 hashes; only the raw token is returned once |
| Tokens in transit | `Authorization: Bearer` header; WebSocket via `Sec-WebSocket-Protocol`; never a query parameter |
| Online source | Only configured Film2Media hosts are fetched; download URLs must be http(s) and are handed to aria2, never fetched by NEXUS |

### 6.2 API versioning

- Client and admin cinema APIs live under `/api/cinema/v1/...`.
- The legacy `/api/cinema` endpoints (Jellyfin status/items, download, cover)
  remain for backward compatibility and are used by the preserved Jellyfin tab.
- Breaking changes will require `/api/cinema/v2/...`.

---

## 7. Decisions and trade-offs

1. **No HLS.** The target is a LAN with files that ExoPlayer and browsers can
   play directly (MP4, WebM, MKV with supported codecs). HLS adds segmentation
   latency, disk churn and CPU cost for no benefit. Containers that cannot be
   decoded (AVI, TS, WMV) get an on-demand ffmpeg *remux* (`-c copy`, no
   re-encode) at `GET /media/{id}/remux`. If a library needs true transcoding
   (unsupported codecs such as HEVC on an old TV), that is a documented future
   extension, not a hidden placeholder.
2. **SQLite remains the source of truth.** The media library is a DB table, not
   a live directory listing. This is what makes search, filters, history and
   fast startup possible, and it avoids repeated scans.
3. **Jellyfin stays a separate source.** Merging Jellyfin items into the local
   library would create two records for the same file. The Jellyfin tab remains
   a read-only view of the Jellyfin server.
4. **TV devices require approval; mobile devices self-approve.** The TV is the
   shared screen in the living room; the phone is personal and already holds the
   user's credentials. A TV can be approved by entering its six-digit code on a
   phone signed into the same account, or by the NEXUS admin.
5. **Cinema accounts are not NEXUS accounts.** They cannot reach files,
   downloads, terminal, backups or settings. The NEXUS admin can list, disable
   and revoke them, but there is no role crossover.
6. **Film2Media is an online catalog, not a library source.** Search results and
   download links are shown in the admin panel; downloads are scheduled through
   the existing aria2 engine. Downloaded files enter the local library on the
   next scan. This avoids a second media database.
7. **Registration is open by default on the LAN**, because this is a household
   system. It can be disabled with `NEXUS_CINEMA_ALLOW_REGISTRATION=0` after the
   family accounts exist.
