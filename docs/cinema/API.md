# NEXUS Cinema API

Base path: `/api/cinema/v1` (versioned). Legacy admin endpoints remain at
`/api/cinema` (Jellyfin, downloads, covers) and are used only by the preserved
Jellyfin tab.

Two authentication realms exist and never overlap:

| Realm | Header | Who |
|---|---|---|
| Cinema client | `Authorization: Bearer <access_token>` | Android apps, cinema users |
| NEXUS admin | `Cookie: nexus_session=…` | browser admin panel |

A cinema token is rejected by `/admin/*`; an admin cookie is rejected by client
routes. The server is LAN-only (`ip_allowed` middleware).

---

## 1. Public endpoints

### `GET /health`
Server discovery for the Android setup screen. No auth.

```json
{"ok": true, "service": "nexus-cinema", "version": "1.1.0",
 "registration": true, "api": "/api/cinema/v1"}
```

### `POST /auth/register`
Body: `username` (3-32, `[A-Za-z0-9_.-]`), `password` (8-128), optional
`display_name`, `device_name`, `device_kind` (`tv|mobile|web`).
A `tv` device starts `pending`; a `mobile` device is approved immediately.

Response `200`:
```json
{"access_token": "…", "refresh_token": "…", "token_type": "bearer",
 "expires_in": 3600, "user": {"id": 1, "username": "family", "display_name": "Family"},
 "device": {"id": "…", "name": "Pixel", "kind": "mobile", "status": "approved"},
 "pairing": null}
```
Errors: `400` validation, `403` registration disabled, `409` username exists,
`429` rate limited.

### `POST /auth/login`
Body: `username`, `password`, optional `device_id` (reuse a device),
`device_name`, `device_kind`. A TV login returns a six-digit `pairing.code`.

Errors: `401` bad credentials, `403` revoked device, `429` rate limited.

### `POST /auth/refresh`
Body: `{"refresh_token": "…"}`. Rotates both tokens; the old refresh token is
revoked. Response matches login.

---

## 2. Account

All require a cinema bearer token.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/auth/me` | Profile, devices, active session count |
| `POST` | `/auth/logout` | Revoke the current access token |
| `POST` | `/auth/logout-all` | Revoke every token for the user |
| `POST` | `/auth/password` | `{current, new}`; revokes all tokens |

---

## 3. Devices and pairing

| Method | Path | Body | Notes |
|---|---|---|---|
| `POST` | `/devices` | `{name, kind}` | Creates a device; `tv` returns `{device, pairing:{code,expires_at,ttl_s}}` |
| `GET` | `/devices` | — | List the user's devices |
| `GET` | `/devices/{id}` | — | Status + current pairing code (TV polls this) |
| `POST` | `/devices/pair` | `{code}` | Approve a pending TV on the same account |
| `POST` | `/devices/{id}/heartbeat` | — | Update last-seen/IP/user-agent |
| `DELETE` | `/devices/{id}` | — | Revoke a device and its tokens |

Pairing flow:

1. TV signs in with `device_kind=tv` → `status=pending`, response contains
   `pairing.code`.
2. TV displays the code and polls `GET /devices/{id}` (or listens on the
   WebSocket for `device_updated`).
3. A phone signed into the **same** account calls `POST /devices/pair {code}`.
   The NEXUS admin can also approve from **Cinema → Devices**.
4. Tokens bound to a revoked device stop working immediately.

---

## 4. Playback sessions

| Method | Path | Body |
|---|---|---|
| `POST` | `/sessions` | `{media_id, device_id?, position_s?}` |
| `GET` | `/sessions?include_ended=false` | — |
| `GET` | `/sessions/{id}` | — |
| `POST` | `/sessions/{id}/command` | `{command, position_s?, volume?, muted?, subtitle_index?, audio_index?}` |
| `POST` | `/sessions/{id}/stop` | — |

Commands: `PLAY`, `PAUSE`, `RESUME`, `STOP`, `SEEK`, `SET_VOLUME`,
`SET_SUBTITLE`, `SET_AUDIO_TRACK`.

Rules:
- The session must belong to the calling user.
- One active session per device; starting another title stops the previous one.
- At most `NEXUS_CINEMA_MAX_SESSIONS` active sessions per user (default 4).
- `SEEK` requires `position_s`; positions are clamped to the media duration.
- Every mutation increments `revision`. Clients must ignore frames whose
  revision is not newer than the last applied one.

Session object:
```json
{"id": "…", "media_id": 12, "media": {"id": 12, "title": "Inception",
 "kind": "movie", "series_name": "", "season": null, "episode": null,
 "duration_s": 8880.0, "poster_url": "/api/cinema/v1/media/12/poster"},
 "device_id": "…", "status": "playing", "position_s": 120.5,
 "duration_s": 8880.0, "progress_percent": 1.4, "volume": 100, "muted": false,
 "subtitle_index": -1, "audio_index": 0, "revision": 7,
 "created_at": "…", "updated_at": "…"}
```

### History
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/history?limit=50` | `continue_watching` + full history |
| `DELETE` | `/history` | Clear the user's history |

A title appears in **Continue watching** when the position is at least
`NEXUS_CINEMA_HISTORY_MIN_POSITION_S` and it is not completed. Completion is
`NEXUS_CINEMA_COMPLETED_PERCENT` of the duration (default 92%).

---

## 5. Library and streaming

| Method | Path | Query | Notes |
|---|---|---|---|
| `GET` | `/media` | `q, genre, year, kind, collection, sort, order, limit, offset` | Paginated library, facets, collections, scan status |
| `GET` | `/collections` | — | Available collections |
| `GET` | `/media/{id}` | — | Detail + `resume_position_s` for this user |
| `GET` | `/media/{id}/poster` | — | Local/TMDB poster, `404` if none |
| `GET` | `/media/{id}/backdrop` | — | Backdrop, `404` if none |
| `GET` | `/media/{id}/stream` | `Range` header | Video bytes |
| `HEAD` | `/media/{id}/stream` | — | Headers only |
| `GET` | `/media/{id}/subtitles/{index}` | — | Sidecar subtitle file |
| `GET` | `/media/{id}/remux?start=0` | — | ffmpeg remux to fragmented MP4 |

Streaming rules:
- Requires an **approved** device.
- `Content-Type` comes from the file extension; `Content-Length`,
  `Accept-Ranges: bytes` and `206 Partial Content` are always correct.
- `Range: bytes=0-99`, `bytes=100-`, `bytes=-500` are supported. An
  unsatisfiable range returns `416` with `Content-Range: bytes */<size>`.
- Paths are resolved from the database and re-jailed with `realpath`; a client
  never supplies a path.
- Missing files return `410 Gone`, hidden media returns `404`.
- Sidecar subtitle tracks are served as `application/x-subrip` / `text/vtt`.
  Embedded tracks are listed with `embedded: true` and selected inside the
  player.

Media object (abbreviated):
```json
{"id": 12, "title": "Inception", "kind": "movie", "year": 2010,
 "overview": "…", "genres": ["action", "science fiction"], "rating": 8.4,
 "duration_s": 8880.0, "width": 1920, "height": 1080,
 "video_codec": "h264", "audio_codec": "aac", "container": "mkv",
 "size": 2450000000, "poster_url": "/api/cinema/v1/media/12/poster",
 "stream_url": "/api/cinema/v1/media/12/stream",
 "subtitles": [{"index": 0, "language": "fa", "codec": "subrip",
                "embedded": false, "url": "/api/cinema/v1/media/12/subtitles/0"}],
 "audio_tracks": [{"index": 0, "language": "en", "codec": "aac", "channels": 6}],
 "file": {"name": "Inception.2010.1080p.mkv", "size": 2450000000,
          "container": "mkv", "mtime": 1760000000}}
```

---

## 6. WebSocket `/api/cinema/v1/ws`

Authenticate with `Authorization: Bearer <token>` **or**
`Sec-WebSocket-Protocol: nexus.<token>`. Tokens are never accepted in the URL.
A device must be bound to the token; a pending TV may connect and waits for
`device_updated`.

Client → server:
```json
{"type": "ping"}
{"type": "command", "session_id": "…", "command": "SEEK",
 "position_s": 300, "request_id": "r1"}
```

Server → client:
```json
{"type": "hello", "user": {"id": 1, "username": "family"},
 "device": {"id": "…", "kind": "tv", "status": "approved"}, "idle_timeout_s": 120}
{"type": "resume", "sessions": [ … ]}
{"type": "playback_state", "session": { … }, "revision": 8,
 "origin_device_id": "…", "command": "SEEK"}
{"type": "ack", "request_id": "r1", "session": { … }}
{"type": "device_updated", "device": {"id": "…", "status": "approved"}}
{"type": "error", "code": "command_failed", "message": "…", "request_id": "r1"}
{"type": "pong"}
```

The client must send `{"type":"ping"}` at least every 120 seconds. The server
closes idle sockets with code `4000`. Reconnecting always produces a `resume`
snapshot. A frame is applied only if `revision` is greater than the last one
applied. `origin_device_id` lets a device ignore its own echo.

---

## 7. Admin API `/api/cinema/v1/admin`

Requires the NEXUS admin cookie (`viewer` for reads, `operator` for writes).
Cinema tokens are rejected.

| Method | Path | Body / query | Purpose |
|---|---|---|---|
| `GET` | `/stats` | — | Library, accounts, scan, sources, limits |
| `GET` | `/library` | `q, genre, year, kind, collection, sort, order, include_hidden, include_missing, limit, offset` | Full library with file paths |
| `GET` | `/media/{id}` | — | Detail with path and history count |
| `POST` | `/scan` | `{force?, roots?, wait?}` | Start a background scan |
| `GET` | `/scan/status` | — | Progress and last scan summary |
| `POST` | `/media/{id}/metadata` | — | Fetch TMDB metadata/artwork |
| `POST` | `/media/{id}/hidden` | `{hidden}` | Hide/unhide for clients |
| `DELETE` | `/media/{id}` | — | Forget the row (file untouched) |
| `POST` | `/library/cleanup-missing` | — | Delete rows whose files vanished |
| `GET` | `/online/search?q=` | — | Film2Media search |
| `GET` | `/online/post?url=` | — | Film2Media post + download links |
| `POST` | `/online/download` | `{urls:[…], dir?}` | Schedule aria2 downloads |
| `GET` | `/users` | — | Cinema accounts |
| `POST` | `/users/{id}/active` | `{active}` | Enable/disable an account |
| `POST` | `/users/{id}/revoke` | — | Revoke all tokens |
| `GET` | `/devices` | — | All devices with usernames |
| `POST` | `/devices/{id}/approve` | — | Approve a pending TV |
| `POST` | `/devices/{id}/revoke` | — | Revoke a device |
| `DELETE` | `/devices/{id}` | — | Remove a device |
| `GET` | `/collections` | — | List collections |
| `POST` | `/collections` | `{name, description, media_ids}` | Create |
| `POST` | `/collections/from-folder` | `{folder}` | Build from a media folder |
| `DELETE` | `/collections/{id}` | — | Delete |
| `GET` | `/settings` | — | Effective cinema configuration |

### Scan behaviour
- Single-flight: a second scan while one runs returns `started: false`.
- Non-forced scans are throttled by `NEXUS_CINEMA_SCAN_MIN_INTERVAL_S`.
- Files are compared by `size + mtime_ns`; only new/changed files are probed.
- A completed scan marks rows whose files disappeared as `missing`. A scan that
  hits `NEXUS_CINEMA_SCAN_LIMIT` reports `truncated: true` and does not mark
  missing rows (to avoid false positives).

---

## 8. Error format

Errors are FastAPI-style:
```json
{"detail": "Device is not approved"}
```
Validation errors return `422` with a `detail` array. The Android client renders
both shapes as a single message.

Status codes used: `200`, `206`, `400`, `401`, `403`, `404`, `409`, `410`, `416`,
`422`, `429`, `500`, `501`, `502`, `503`.
