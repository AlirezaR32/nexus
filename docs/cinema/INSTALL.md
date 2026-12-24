# Installation and connection guide

NEXUS Cinema is LAN-only. The server binds to `0.0.0.0:8787` by default but the
middleware rejects any address outside loopback, RFC1918 and Tailscale CGNAT.
There is no public remote access and no cloud dependency.

## 1. Requirements

| Component | Requirement |
|---|---|
| Server | Python 3.11+, SQLite, a writable data directory |
| Optional server tools | `ffmpeg`/`ffprobe` (duration, codecs, tracks, remux), `aria2c` (online downloads) |
| Admin UI | Node.js 20+ to build the React bundle |
| Android apps | Android Studio or Gradle 8.7+, JDK 17, Android SDK 34 |
| Phone / TV | Android 6.0+ (mobile), Android 5.0+ with Leanback (TV) |

## 2. Server installation

```bash
cd nexus/backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

export NEXUS_DATA_DIR=/var/lib/nexus
export NEXUS_CINEMA_ROOTS=/home/alireza/media
export NEXUS_ADMIN_PASSWORD='change-me'
uvicorn app.main:app --host 0.0.0.0 --port 8787
```

On the existing Debian install the service is already managed by systemd
(`sudo systemctl restart nexus`). The cinema tables are created automatically on
the first start; existing NEXUS data is not modified.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `NEXUS_CINEMA_ROOTS` | `NEXUS_FILE_ROOTS` | Colon-separated media roots |
| `NEXUS_CINEMA_SCAN_DEPTH` | `12` | Maximum directory depth |
| `NEXUS_CINEMA_SCAN_LIMIT` | `50000` | Hard cap per scan; `truncated` if hit |
| `NEXUS_CINEMA_SCAN_MIN_INTERVAL_S` | `30` | Throttle for non-forced scans |
| `NEXUS_CINEMA_AUTO_SCAN` | `1` | Start a scan when the library is empty |
| `NEXUS_CINEMA_DOWNLOAD_DIR` | `/home/alireza/media/Downloads` | Film2Media download target |
| `NEXUS_CINEMA_ALLOW_REGISTRATION` | `1` | Open cinema registration on the LAN |
| `NEXUS_CINEMA_ACCESS_TTL_S` | `3600` | Access token lifetime |
| `NEXUS_CINEMA_REFRESH_TTL_S` | `2592000` | Refresh token lifetime |
| `NEXUS_CINEMA_MAX_SESSIONS` | `4` | Active sessions per account |
| `NEXUS_CINEMA_PAIRING_TTL_S` | `600` | TV pairing code lifetime |
| `NEXUS_FILM2MEDIA_BASE` | `https://www.f2mkadr.top` | Online catalog |
| `NEXUS_FILM2MEDIA_MIRRORS` | see `config.py` | Fallback hosts |
| `NEXUS_TMDB_API_KEY` | empty | Optional metadata/artwork enrichment |
| `NEXUS_DOWNLOAD_PROXY_URL` | `http://127.0.0.1:10809` | Local xray HTTP proxy for per-download "via VPN" |
| `NEXUS_FFPROBE` | `/usr/bin/ffprobe` | ffprobe path |

Do not put the TMDB key or any password in source control. Use
`/etc/nexus/nexus.env` (0600 root) on the server.

## 3. Admin UI

```bash
cd nexus/frontend/source
npm ci
npm run build
```

The FastAPI app serves `frontend/dist` automatically. Open
`http://<server-ip>:8787`, sign in as the NEXUS administrator and open
**Cinema**.

1. **Library → Scan** indexes the configured roots. The scan runs in the
   background; the header shows progress and the last summary.
2. Use **Force** after adding a large batch, or when timestamps changed without a
   size change.
3. **Clean missing** removes library rows whose files disappeared. It never
   deletes a file.
4. **Fetch metadata** on a movie fills the overview, genres, rating and artwork
   from TMDB when a key is configured.
5. **Online** searches Film2Media, opens a post and schedules download links
   through aria2. Files land in `NEXUS_CINEMA_DOWNLOAD_DIR` and appear in the
   library after the next scan.
6. **Devices** lists cinema accounts and devices; pending TVs can be approved
   there.

## 4. Android apps

### Build

```bash
cd nexus/android
./gradlew :mobile:assembleDebug :tv:assembleDebug
```

Artifacts:

- `mobile/build/outputs/apk/debug/mobile-debug.apk`
- `tv/build/outputs/apk/debug/tv-debug.apk`

Debug APKs are signed with the local debug key. For a household install that is
sufficient; generate a release keystore before distributing outside the LAN.

### Connect the phone

1. Install `mobile-debug.apk`.
2. Enter the server address, for example `http://192.168.1.200:8787`.
   The app calls `GET /api/cinema/v1/health` and refuses to continue if the
   address is not a NEXUS Cinema server.
3. Create a cinema account (or sign in). Cinema accounts are independent from
   the NEXUS administrator login.
4. Browse, search and play. Playback streams directly from NEXUS with a bearer
   token and HTTP Range.

### Connect the TV

1. Install `tv-debug.apk` on an Android TV device (or a TV with Android TV).
2. Enter the same server address and sign in with the **same cinema account**.
3. The TV shows a six-digit pairing code and waits.
4. On the phone open **TV → Pair a TV**, enter the code. The TV is approved and
   continues to the library.
5. Alternatively approve the TV in the admin panel under **Cinema → Devices**.

The TV streams directly from NEXUS. The phone only sends WebSocket commands;
video is never relayed through the phone.

### Remote control

- On the phone open a title and tap **Play on TV** (choose a TV if several are
  paired). The TV starts streaming and the phone shows the reported state.
- **TV → Control** opens the remote for that television: play, pause, stop,
  seek ±10 s, volume, subtitle and audio selection.
- The remote reflects the state the TV reports, including commands sent from the
  TV remote itself.

## 5. Verification checklist

- `curl http://<server>:8787/api/cinema/v1/health` returns `"ok": true`.
- Admin **Cinema → Library** shows titles after a scan.
- Phone can sign in and play a title.
- TV can sign in, display a code, and be approved by the phone.
- Starting a title on the TV from the phone updates the remote screen.
- Pausing from the phone pauses the TV and updates the position.

## 6. Troubleshooting

| Symptom | Check |
|---|---|
| Phone says "not a NEXUS Cinema server" | The server is older than v1.1 or the URL points to a different service |
| `403 Network not allowed` | The client is not on the LAN; check the address and `NEXUS_ALLOWED_NETS` |
| TV stays on "Waiting for approval" | Approve it in the phone app or admin panel; the code expires after 10 minutes |
| Stream returns `403 Device is not approved` | The device is pending/revoked; re-pair it |
| Stream returns `410` | The file was moved or deleted; run a scan |
| MKV does not play on the TV | Use a TV/player with the codec, or the remux endpoint for AVI/TS/WMV |
| Film2Media search fails with 502/403 | The site blocks the server IP; add a mirror to `NEXUS_FILM2MEDIA_MIRRORS` |
| Downloads do not appear | Check the aria2 service and the target folder, then run a scan |
