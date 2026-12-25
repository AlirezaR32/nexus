# Testing the Telegram / download-control stack

Backend tests live in `backend/tests/` and run against the real FastAPI app
with a temporary SQLite database (`conftest.py`):

```
cd backend
python3 -m pytest tests/ -q
```

## Suites added for v1.2

| File | Covers |
| --- | --- |
| `tests/test_telegram_admin.py` | token lifecycle (validated against Telegram, stored encrypted, never leaked in `/status`), link codes (single-use, expiry, deletion), permission narrowing + revocation, notification rules round-trip with unknown-key rejection, inbox read/unread, dedup + cooldown + recovery, the agent → approval bridge, broadcast permission checks |
| `tests/test_download_control.py` | queue shape with route metadata, duplicate rejection, VPN pinning of `all-proxy`, 503 (no silent direct fallback) when no proxy is available, route change requires pause, retry keeps the route and clears the old entry, per-download speed limit + priority, pause/resume |
| `tests/test_bot_notifications.py` | threshold hysteresis (alert → hold → recover), VPN outage pauses only VPN downloads and never falls back, unconfigured VPN never alerts, download complete/failed events, disabled rules stay silent |

Aria2 is replaced by a stateful `FakeAria2` (per-download options are
inspectable, gids carry a random per-test prefix, unknown gids answer with the
real RPC error) and the VPN proxy runs in *external* mode so no xray process is
started in CI.

Two rules the suite enforces on itself, worth remembering:

1. **Import `app.*` inside test bodies.** Modules imported at file scope are
   compiled before the `workspace` fixture sets `NEXUS_*` env vars and would
   bind the wrong database engine.
2. **Persisted settings are shared** across the session-scoped database. Tests
   that rely on a rule value pin it first instead of assuming defaults.

## Manual checks

* Bot: `@BotFather` token → Telegram page → Save & start → `/start CODE` from
  Telegram (code from the Users tab) → `/status` in Persian inline UI.
* VPN routing: add a download with Route=VPN, then kill the proxy — the item
  must pause with a `VPN lost` badge and an alert; restoring the proxy resumes
  it. Direct downloads must keep running throughout.
* Playback (mobile → TV): "Play on TV" on the phone must open the player on
  the TV at the correct position; the phone remote then mirrors position,
  volume and play/pause within ~5 s (PROGRESS heartbeats).
* TV "Play link": paste `https://samplelib.com/mp4/sample-5s.mp4` in the TV
  library's Play-link dialog — it must play without a library entry.

## Frontend

```
cd frontend/source
npm run build        # tsc --noEmit && vite build — real type checking
```

Android (both APKs also build in CI):

```
cd android
ANDROID_HOME=<sdk> ./gradlew :mobile:assembleDebug :tv:assembleDebug
./gradlew :core:testDebugUnitTest :mobile:testDebugUnitTest :tv:testDebugUnitTest
```
