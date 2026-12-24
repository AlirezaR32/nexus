# Known limitations

These are deliberate, documented limits — not hidden placeholders.

## Server

1. **LAN only.** There is no public remote access, no relay and no cloud account.
   A phone outside the LAN cannot connect. This is the intended security model.
2. **No HLS or transcoding.** Direct play with HTTP Range covers MP4, WebM and
   MKV containers whose codecs the client supports. AVI/TS/WMV can be remuxed
   (`-c copy`) on demand. True transcoding (for example HEVC on an old TV) is
   not implemented; it would require per-client ffmpeg sessions and a cache.
3. **Single scan worker.** A scan is single-flight and uses up to four ffprobe
   workers. A very large first scan can take minutes; progress is visible in the
   admin UI.
4. **Scan limit.** The default cap is 50,000 files per scan. If the limit is hit,
   the scan reports `truncated` and does not mark missing rows. Raise
   `NEXUS_CINEMA_SCAN_LIMIT` for larger libraries.
5. **Metadata is not automatic.** TMDB enrichment is an explicit admin action.
   Automatic matching can pick the wrong title for ambiguous filenames, so the
   panel never silently overwrites file-derived metadata.
6. **Episodes are not grouped into a series entity.** Each episode is a library
   row with `series_name`, `season` and `episode`. The UI groups them by series
   name; there is no separate series record with its own artwork.
7. **Jellyfin remains a separate source.** It is a read-only tab. Jellyfin items
   are not merged into the local library, so a file cannot appear twice.
8. **Film2Media depends on the site.** If the site blocks the server IP or
   changes its markup, search/post parsing can fail. Configure mirrors and check
   the admin error message. Download links are handed to aria2; NEXUS does not
   fetch or proxy the media.
9. **Cinema registration is open by default.** Any LAN device can create an
   account until `NEXUS_CINEMA_ALLOW_REGISTRATION=0` is set.
10. **No per-user parental controls or profiles.** Every cinema account sees the
    same non-hidden library. Hiding is global.
11. **SQLite.** Suitable for one household. It is not a multi-server database.
12. **No HTTPS listener.** LAN traffic is plain HTTP; use Tailscale or a reverse
    proxy with TLS if encryption on the LAN is required.

## Admin UI

1. The library grid loads up to 500 items per request and uses **Load more**;
   there is no virtualised list.
2. The browser player depends on the browser's codec support. MKV may fail in
   some browsers; **Remux play** is the fallback.
3. Genre and year facets are computed from the library on each request; very
   large libraries may make the first filter render slower.
4. The Jellyfin tab does not stream through NEXUS; it opens Jellyfin's own web
   player.

## Android

1. **No emulator or physical device was available**, so playback, D-pad focus,
   pairing and remote-control latency were not executed on real hardware. The
   APKs build and the shared logic is unit-tested, but device behaviour needs a
   manual pass (see `TESTING.md` §6).
2. **Embedded subtitle selection is language-based.** ExoPlayer selects embedded
   tracks by preferred language. Sidecar tracks can be selected by exact index.
   A container with two embedded tracks in the same language cannot be
   distinguished in the UI.
3. **Audio selection is language-based.** Same limitation as subtitles.
4. **The TV player uses `PlayerView` with custom overlay controls.** It does not
   implement a full TV OSD (buffered percentage, A/V sync, speed).
5. **The mobile app does not cast.** It plays locally or controls a paired TV;
   there is no Chromecast/Cast protocol.
6. **Volume control on the phone** changes the TV's reported volume through the
   session, but the absolute loudness still depends on the TV's own volume.
7. **Server address is manual.** There is no mDNS/SSDP discovery; the user types
   the IP or hostname.
8. **Debug APKs.** They are signed with the debug key and are intended for
   sideloading on the household's devices. Build a signed release for wider
   distribution.
9. **Cleartext HTTP is allowed** in both apps because the server is LAN-only and
   usually has no TLS. Do not expose the server to the internet.

## CI

1. The Android workflows build debug APKs and upload them as artifacts. They do
   not run instrumented tests (no emulator is provisioned).
2. The backend workflow does not start ffmpeg-dependent services; tests fall
   back to a synthetic file when ffmpeg is absent.
