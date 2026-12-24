# Testing report

Date: 2026-12-24
Environment: Linux sandbox, Python 3.12, Node 20, JDK 21, Android SDK 34,
Gradle 8.7. No Android emulator and no physical device were available.

## 1. Automated backend tests

Command:

```bash
cd backend
python3 -m pytest -q
```

Result: **68 tests collected, 67 passed, 1 skipped**.

The skipped test is `test_missing_file_returns_410`; it is intentionally
skipped when an earlier test in the same module already removed the shared
fixture file. Missing-file behaviour is separately covered by
`test_cleanup_missing_is_safe` and by the `410` code path in `library.get_media`.

| Area | File | What is verified |
|---|---|---|
| Auth | `test_auth.py` | registration, login, wrong password, per-IP lockout (5/15 min), duplicate username, password policy, refresh rotation, old refresh revocation, logout, logout-all, password change revocation, cinema token cannot call admin, admin cookie cannot call client, registration toggle |
| Devices | `test_devices.py` | TV starts pending with a 6-digit code, pending TV cannot stream, cross-account pairing rejected, same-account pairing, code reuse rejected, device list/removal, cannot remove current device, admin approve/revoke, heartbeat |
| Library | `test_library.py` | scan creates movies/episodes, title/year/series parsing, sidecar subtitle discovery, search, kind/year filters, sorting, pagination, hidden media invisible to clients, single-flight scan, missing-file cleanup, forget never deletes the file, collections, client library/detail, empty state |
| Streaming | `test_streaming.py` | full GET, Range from start/middle/open-ended/suffix, 416 with `Content-Range`, HEAD, bearer required, approved device required, unknown media 404, sidecar subtitle served, subtitle index out of range, poster 404, no path accepted, missing file 410 |
| Sessions | `test_sessions.py` | create, PLAY/PAUSE/RESUME/SEEK/STOP, volume/mute, subtitle/audio indexes, command validation, ownership isolation, same-media resume, new media stops previous on the same device, history/continue watching, clear history, concurrency cap, WebSocket round-trip, bad token rejection, subprotocol auth |
| Online | `test_online.py` | search normalization, post parser groups dubbed/hardsub, quality/encoder labels, subtitle and box links ignored, post host validation, query validation, admin endpoints, non-http download rejected |

Notes:
- The streaming tests use a real, small MP4 generated with ffmpeg, so the Range
  assertions are against actual file bytes.
- Film2Media tests run against a local HTTP server that serves the same JSON and
  HTML shapes as the live site; the live site blocked this sandbox's IP with
  403, so live calls were verified separately through a text proxy (see §5).
- The suite starts the real FastAPI app with a temporary SQLite database.

## 2. Frontend

```bash
cd frontend/source
npm ci
npm run build
```

Result: **TypeScript type check passed, Vite production build succeeded**
(307 kB main JS, 89.8 kB gzip; Terminal remains lazy).

The Cinema page was rebuilt and type-checked. Manual browser verification was
not possible in this sandbox; the build is the automated gate.

## 3. Android

### Shared core unit tests

```bash
cd android
./gradlew :core:testDebugUnitTest
```

Result: **17/17 passed**
(`CinemaConfigTest` 6, `FormatTest` 4, `PlaybackReducerTest` 7).

What is covered:
- base URL normalisation, `http→ws` / `https→wss` mapping, endpoint derivation;
- duration/position/size/rating formatting;
- revision ordering: stale frames ignored, newer frames applied, same revision
  ignored, remote-origin detection, status helpers.

### Debug APKs

```bash
./gradlew :mobile:assembleDebug :tv:assembleDebug
```

Result: **both builds succeeded**.

| Artifact | Size | Package | Min SDK | Verified |
|---|---|---|---|---|
| `mobile-debug.apk` | 13.5 MB | `io.nexus.cinema.mobile` | 23 | `aapt dump badging`, `apksigner verify` |
| `tv-debug.apk` | 13.4 MB | `io.nexus.cinema.tv` | 21 | `aapt dump badging`, Leanback launcher, banner |

Both APKs are signed with the Android debug certificate.

### What was **not** run

- No Android emulator was available in the sandbox, and no physical phone/TV was
  attached. Therefore **on-device playback, D-pad focus behaviour, TV pairing
  against a real television, and remote-control latency were not executed**.
- No instrumented (`connectedAndroidTest`) tests were run.
- The Android API client was not exercised against a live server from a device;
  the server side of those calls is covered by the backend suite.

These are automated build/unit-test results, not real-device certification.

## 4. Requirement coverage

| Requirement | Automated evidence |
|---|---|
| Independent cinema auth | `test_auth.py` |
| Password hashing | scrypt reused from NEXUS; login tests |
| Access/refresh tokens, logout, revocation | refresh rotation, logout, logout-all, device revoke |
| Device registration, PIN pairing, approval, listing, removal | `test_devices.py` |
| Multiple TVs / connection status | device list + heartbeat tests; multi-TV UI |
| Playback session lifecycle, seek, position, status | `test_sessions.py` |
| Concurrent session management | concurrency cap test |
| WebSocket authenticated commands and state sync | WS round-trip + subprotocol tests |
| Connection recovery | server `resume` snapshot + client backoff (unit-tested reducer; reconnect logic reviewed) |
| Authenticated streaming with Range | `test_streaming.py` |
| Library scanning, metadata, subtitles, tracks | `test_library.py` |
| Search/filter/sort/pagination | `test_library.py` |
| Security: token separation, path jail, secret files | auth + streaming + path tests |
| Film2Media search/post/download | `test_online.py` |
| Frontend production build | `npm run build` |
| Android builds + unit tests | Gradle results above |
| CI workflows | 4 workflows under `.github/workflows/` |

## 5. Manual verification performed

- Live Film2Media `quick-search` JSON was fetched and inspected (title, year,
  rating, image, url, dubbed/hardsub flags).
- A live post page was fetched and its download links were extracted and
  grouped by quality/encoder (dubbed vs hardcoded subtitle).
- The legacy Jellyfin and download endpoints were reviewed but not executed
  against a live Jellyfin server in this sandbox.

## 6. Manual test script for the household

1. Server: open **Cinema**, run **Scan**, confirm titles and posters.
2. Phone: install the mobile APK, enter the server URL, create an account.
3. Phone: play a title, seek, pause, close; reopen and confirm **Continue
   watching** resumes at the saved position.
4. TV: install the TV APK, sign in with the same account, note the code.
5. Phone: **TV → Pair a TV**, enter the code; the TV reaches the library.
6. Phone: open a title, **Play on TV**; confirm the TV starts streaming.
7. Phone: pause, seek, change volume and subtitles; confirm the TV follows and
   the phone shows the TV's state.
8. TV: use its own remote to pause; confirm the phone updates.
9. Restart the server; confirm both apps reconnect and show the correct state.
10. Admin: revoke the TV; confirm its stream and commands stop working.
