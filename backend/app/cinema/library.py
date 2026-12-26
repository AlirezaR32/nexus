"""Media library: scanning, ffprobe enrichment, subtitles, artwork, queries.

Design notes
------------
* The database is the source of truth. Directory walks happen only on an
  explicit scan (or once when the library is empty), never on a page load.
* A scan is single-flight and throttled. It compares size + mtime_ns and only
  runs ffprobe for new or changed files.
* Paths are re-jailed with `realpath` before any file is served. A client only
  ever sends a media id.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import hashlib
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from .. import config
from ..db import SessionLocal, now
from ..models import Setting
from . import nfo as nfo_mod
from .models import (CinemaCollection, CinemaCollectionItem, CinemaFavorite,
                     CinemaHistory, CinemaMedia, CinemaMediaSubtitle)

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm", ".mpg", ".mpeg",
              ".flv", ".wmv", ".ogv", ".3gp", ".ts", ".m2ts"}
SUBTITLE_EXTS = {".srt": "subrip", ".ass": "ass", ".ssa": "ass",
                 ".vtt": "webvtt", ".sub": "subrip"}
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".cache", ".npm", ".venv",
             "venv", ".local", ".config", "@eaDir", "#recycle", ".Trash",
             "lost+found", "$RECYCLE.BIN", "System Volume Information"}
CONTAINER_BY_EXT = {".mp4": "mp4", ".m4v": "mp4", ".mkv": "mkv",
                    ".avi": "avi", ".mov": "mov", ".webm": "webm",
                    ".mpg": "mpeg", ".mpeg": "mpeg", ".ts": "ts",
                    ".m2ts": "ts", ".flv": "flv", ".wmv": "wmv",
                    ".ogv": "ogg", ".3gp": "3gp"}

_TECH_TOKENS = [
    "480p", "720p", "1080p", "2160p", "4k", "8k", "x264", "x265", "h264",
    "h265", "hevc", "avc", "av1", "bluray", "blu-ray", "web-dl", "webrip",
    "web", "brrip", "bdrip", "dvdrip", "hdr", "hdr10", "hdr10+", "dv", "dolby",
    "vision", "10bit", "8bit", "5.1", "7.1", "6ch", "8ch", "dubbed", "dub",
    "hardsub", "sub", "farsi", "persian", "english", "multi", "audio",
    "remastered", "extended", "uncut", "imax", "proper", "repack", "ac3",
    "eac3", "aac", "dts", "ma", "truehd", "atmos", "xvid", "avi", "mkv",
    "mp4", "hevc", "yify", "psa", "pahe", "rarbg", "etrg", "sample",
]
_TECH_RE = re.compile(r"(?<![\w])(" + "|".join(
    re.escape(t) for t in sorted(_TECH_TOKENS, key=len, reverse=True)) +
    r")(?![\w])", re.IGNORECASE)
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_URL_RE = re.compile(r"^https?://", re.I)
_EP_RE = re.compile(
    r"(?<![a-z0-9])(?:s(\d{1,2})[\s._-]*e(\d{1,3})|(\d{1,2})x(\d{1,3}))(?![a-z0-9])",
    re.IGNORECASE)
_SEASON_DIR_RE = re.compile(r"^(?:season|s)[\s._-]*(\d{1,2})$", re.IGNORECASE)
_LANG_MAP = {"fa": "fa", "per": "fa", "pes": "fa", "farsi": "fa",
             "en": "en", "eng": "en", "english": "en",
             "ar": "ar", "ara": "ar", "fr": "fr", "fre": "fr",
             "de": "de", "ger": "de", "es": "es", "spa": "es",
             "tr": "tr", "tur": "tr", "ru": "ru", "it": "it",
             "zh": "zh", "chi": "zh", "ja": "ja", "kor": "ko"}


def _clamp(text: str, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


# ---------------------------------------------------------------------------
# scan state
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_thread: threading.Thread | None = None
_state: dict = {
    "running": False, "started_at": None, "finished_at": None,
    "current_root": "", "roots": [], "scanned": 0, "added": 0, "updated": 0,
    "unchanged": 0, "missing": 0, "errors": 0, "truncated": False,
    "nfo": 0, "error": None, "duration_s": None,
}


def scan_status() -> dict:
    with _lock:
        return dict(_state)


def last_scan_summary() -> dict:
    with SessionLocal() as db:
        row = db.get(Setting, "cinema.last_scan")
        if not row:
            return {}
        try:
            return json.loads(row.value)
        except ValueError:
            return {}


def _save_last_scan(summary: dict) -> None:
    payload = json.dumps({k: v for k, v in summary.items() if k != "running"})
    with SessionLocal() as db:
        row = db.get(Setting, "cinema.last_scan")
        if row is None:
            db.add(Setting(key="cinema.last_scan", value=payload))
        else:
            row.value = payload[:2000]
        db.commit()


def start_scan(force: bool = False, roots: list[str] | None = None,
               wait: bool = False, wait_timeout: float = 180) -> dict:
    """Start a background scan. Single-flight; non-forced scans are throttled."""
    global _thread
    with _lock:
        if _state["running"]:
            return {**dict(_state), "started": False, "reason": "already_running"}
        if not force:
            last = _state.get("finished_at")
            if (last and config.CINEMA_SCAN_MIN_INTERVAL_S and
                    time.time() - last < config.CINEMA_SCAN_MIN_INTERVAL_S):
                return {**dict(_state), "started": False,
                        "reason": "throttled",
                        "retry_in_s": int(config.CINEMA_SCAN_MIN_INTERVAL_S -
                                          (time.time() - last)) + 1}
        _state.update({
            "running": True, "started_at": time.time(), "finished_at": None,
            "current_root": "", "roots": list(roots or config.CINEMA_ROOTS),
            "scanned": 0, "added": 0, "updated": 0, "unchanged": 0,
            "missing": 0, "errors": 0, "truncated": False, "nfo": 0,
            "error": None, "duration_s": None,
        })
        _thread = threading.Thread(target=_run_scan, args=(force, roots),
                                   name="cinema-scan", daemon=True)
        _thread.start()
    if wait:
        _thread.join(wait_timeout)
    return {**scan_status(), "started": True}


def _set(**kw) -> None:
    with _lock:
        _state.update(kw)


def _run_scan(force: bool, roots: list[str] | None) -> None:
    started = time.time()
    target_roots = [os.path.realpath(r) for r in (roots or config.CINEMA_ROOTS)]
    target_roots = [r for r in target_roots if os.path.isdir(r)]
    try:
        with SessionLocal() as db:
            existing = {m.path: (m.size, m.mtime_ns) for m in
                        db.scalars(select(CinemaMedia)).all()}
        for root in target_roots:
            _set(current_root=root)
            seen: set[str] = set()
            walked: dict[str, tuple[int, int]] = {}
            files = _walk(root)
            if len(files) >= config.CINEMA_SCAN_LIMIT:
                _set(truncated=True)
            to_probe: list[tuple[str, int, int]] = []
            for path, size, mtime_ns in files[: config.CINEMA_SCAN_LIMIT]:
                seen.add(path)
                walked[path] = (size, mtime_ns)
                old = existing.get(path)
                if old and not force and old[0] == size and old[1] == mtime_ns:
                    _bump("unchanged")
                    continue
                to_probe.append((path, size, mtime_ns))
            if to_probe:
                _probe_and_upsert(to_probe, root)
            # Jellyfin .nfo sidecars: titles, plots, genres and artwork that
            # cannot be guessed from the filename.
            _sync_nfo_metadata(walked, root)
            _mark_missing(root, seen, truncated=len(files) >= config.CINEMA_SCAN_LIMIT)
        with _lock:
            _state["missing"] = _state.get("missing", 0)
        summary = scan_status()
        summary["duration_s"] = round(time.time() - started, 2)
        _set(duration_s=summary["duration_s"], running=False,
             finished_at=time.time())
        _save_last_scan(scan_status())
        # Jellyfin-style automatic artwork: queue every title without a cover.
        if config.CINEMA_AUTO_ENRICH:
            try:
                enqueue_missing_art()
            except Exception:
                pass
    except Exception as e:  # never leave the flag stuck
        _set(running=False, finished_at=time.time(), error=str(e)[:300],
             duration_s=round(time.time() - started, 2))
    finally:
        _set(current_root="")


def _bump(key: str, n: int = 1) -> None:
    with _lock:
        _state[key] = _state.get(key, 0) + n


def _walk(root: str, limit: int | None = None) -> list[tuple[str, int, int]]:
    """Iterative, depth-limited walk. Returns (realpath, size, mtime_ns)."""
    limit = limit or config.CINEMA_SCAN_LIMIT
    out: list[tuple[str, int, int]] = []
    stack: list[tuple[str, int]] = [(root, 0)]
    visited: set[str] = {os.path.realpath(root)}
    while stack and len(out) < limit:
        dirpath, depth = stack.pop()
        try:
            with os.scandir(dirpath) as it:
                entries = list(it)
        except OSError:
            _bump("errors")
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in SKIP_DIRS:
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            full = os.path.join(dirpath, name)
            import stat as statmod
            if statmod.S_ISDIR(st.st_mode):
                if depth + 1 > config.CINEMA_SCAN_DEPTH:
                    continue
                real = os.path.realpath(full)
                if real in visited:
                    continue
                visited.add(real)
                stack.append((full, depth + 1))
            elif statmod.S_ISREG(st.st_mode):
                ext = os.path.splitext(name)[1].lower()
                if ext not in VIDEO_EXTS:
                    continue
                try:
                    real = os.path.realpath(full)
                    if not path_allowed(real):
                        continue
                    out.append((real, st.st_size, st.st_mtime_ns))
                except OSError:
                    continue
            elif statmod.S_ISLNK(st.st_mode):
                try:
                    real = os.path.realpath(full)
                    if path_allowed(real) and os.path.isfile(real):
                        rst = os.stat(real)
                        if os.path.splitext(real)[1].lower() in VIDEO_EXTS:
                            out.append((real, rst.st_size, rst.st_mtime_ns))
                except OSError:
                    continue
    out.sort(key=lambda x: x[0].lower())
    return out


def path_allowed(path: str) -> bool:
    real = os.path.realpath(path)
    for root in config.CINEMA_ROOTS:
        try:
            rroot = os.path.realpath(root)
        except OSError:
            continue
        if real == rroot or real.startswith(rroot.rstrip(os.sep) + os.sep):
            return True
    return False


def _probe_and_upsert(items: list[tuple[str, int, int]], root: str) -> None:
    workers = min(4, max(1, (os.cpu_count() or 2) - 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_safe_probe, items))
    with SessionLocal() as db:
        existing = {m.path: m for m in db.scalars(select(CinemaMedia)).all()}
        changed = 0
        for (path, size, mtime_ns), meta in zip(items, results):
            if meta is None:
                _bump("errors")
                continue
            row = existing.get(path)
            if row is None:
                row = CinemaMedia(path=path)
                db.add(row)
                _bump("added")
            else:
                _bump("updated")
            _apply_meta(row, path, size, mtime_ns, meta, root)
            changed += 1
            if changed % 50 == 0:
                db.commit()
        db.commit()


def _apply_meta(row: CinemaMedia, path: str, size: int, mtime_ns: int,
                meta: dict, root: str) -> None:
    parsed = _parse_title(os.path.basename(path), os.path.dirname(path))
    row.title = parsed["title"]
    row.sort_title = _sort_key(parsed["title"])
    row.kind = parsed["kind"]
    row.series_name = parsed["series_name"]
    row.season = parsed["season"]
    row.episode = parsed["episode"]
    row.year = parsed["year"]
    row.container = CONTAINER_BY_EXT.get(os.path.splitext(path)[1].lower(), "")
    row.size = size
    row.mtime_ns = mtime_ns
    row.duration_s = meta.get("duration_s")
    row.width = meta.get("width")
    row.height = meta.get("height")
    row.video_codec = meta.get("video_codec", "")
    row.audio_codec = meta.get("audio_codec", "")
    row.bitrate = meta.get("bitrate")
    subs = meta.get("subtitles") or []
    row.subtitles_json = json.dumps(subs, ensure_ascii=False)
    row.audio_tracks_json = json.dumps(meta.get("audio_tracks") or [],
                                       ensure_ascii=False)
    row.scan_root = root
    row.missing = False
    row.last_seen_at = now()
    row.updated_at = now()
    cover, backdrop = _find_art(path)
    if cover and not row.cover_path:
        row.cover_path = cover
    if backdrop and not row.backdrop_path:
        row.backdrop_path = backdrop


def _mark_missing(root: str, seen: set[str], truncated: bool) -> None:
    if truncated:
        return
    with SessionLocal() as db:
        rows = db.scalars(select(CinemaMedia).where(
            CinemaMedia.scan_root == root)).all()
        changed = 0
        for row in rows:
            if row.path not in seen and not row.missing:
                row.missing = True
                row.updated_at = now()
                changed += 1
        db.commit()
        _bump("missing", changed)


# ---------------------------------------------------------------------------
# Jellyfin .nfo sidecar metadata
# ---------------------------------------------------------------------------
def _sync_nfo_metadata(walked: dict[str, tuple[int, int]], root: str) -> None:
    """Apply `.nfo` metadata to every scanned file whose sidecar changed.

    Steady-state scans are stat-only: work happens when the video file itself
    was just re-probed (its filename-derived fields were re-applied), when the
    `.nfo` mtime differs from the stored one, or when a row has never been
    parsed (older databases / `.nfo` added later than the video).
    """
    if not walked:
        return
    paths = list(walked.keys())
    rows: dict[str, CinemaMedia] = {}
    with SessionLocal() as db:
        for start in range(0, len(paths), 400):
            for r in db.scalars(select(CinemaMedia).where(
                    CinemaMedia.path.in_(paths[start:start + 400]))).all():
                rows[r.path] = r
        applied = 0
        for path, (size, mtime_ns) in walked.items():
            row = rows.get(path)
            if row is None:
                continue  # freshly added row is handled on the next pass
            try:
                found = nfo_mod.load_for_video(path, root)
            except Exception:
                continue
            if found is None:
                continue
            info = found.get("video")
            series_info = found.get("series")
            video_changed = row.mtime_ns != mtime_ns
            if info is not None:
                nfo_changed = (row.nfo_mtime_ns != found["mtime_ns"] or
                               not row.nfo_path)
            else:
                nfo_changed = bool(row.nfo_path)
            # Series artwork inheritance: an episode without its own `.nfo`
            # still gets the `tvshow.nfo` poster until it has cover art.
            series_art_needed = series_info is not None and (
                not row.cover_path or _is_nfo_art(row.cover_path))
            if not (video_changed or nfo_changed or series_art_needed):
                continue
            _apply_nfo_row(row, found, root)
            applied += 1
        if applied:
            db.commit()
    if applied:
        _bump("nfo", applied)


def _apply_nfo_row(row: CinemaMedia, found: dict, root: str) -> None:
    """Write one parsed `.nfo` result (video + series) into a media row."""
    info = found.get("video")
    series_info = found.get("series")
    if info is None:
        # No per-video sidecar. When a `tvshow.nfo` exists, still inherit the
        # series artwork; otherwise forget a vanished link.
        if series_info is not None:
            _apply_series_art(row, series_info)
        else:
            row.nfo_path = ""
            row.nfo_mtime_ns = 0
        return
    row.nfo_path = info["nfo_path"]
    row.nfo_mtime_ns = found["mtime_ns"]
    if info.get("title"):
        row.title = _clamp(info["title"], 256)
        row.sort_title = _sort_key(row.title)
    if info.get("kind") == "episode":
        row.kind = "episode"
        show = info.get("showtitle") or (series_info or {}).get("title") or ""
        if show:
            row.series_name = _clamp(show, 256)
    if info.get("season") is not None:
        row.season = info["season"]
    if info.get("episode") is not None:
        row.episode = info["episode"]
    if info.get("year"):
        row.year = info["year"]
    if info.get("plot"):
        row.overview = info["plot"][:4000]
    if info.get("genres"):
        row.genres = "|" + "|".join(g.strip().lower()[:64]
                                    for g in info["genres"][:14] if g.strip()) + "|"
    if info.get("countries"):
        row.countries = "|" + "|".join(c.strip().lower()[:64]
                                       for c in info["countries"][:8] if c.strip()) + "|"
    if info.get("directors"):
        row.director = ", ".join(dict.fromkeys(info["directors"]))[:256]
    if info.get("cast"):
        row.cast_json = json.dumps(info["cast"], ensure_ascii=False)
    if info.get("rating") is not None:
        row.rating = info["rating"]
    if info.get("imdb_id"):
        row.imdb_id = info["imdb_id"]
    if info.get("tmdb_id"):
        row.tmdb_id = info["tmdb_id"]
    # Artwork: the episode's own thumbs first; when they cannot be resolved
    # (missing local file / dead URL) fall back to the `tvshow.nfo` poster.
    nfo_dir = os.path.dirname(info["nfo_path"])
    poster = (info["thumbs"]["posters"] or [""])[0]
    fanart = (info["thumbs"]["fanarts"] or [""])[0]
    poster_path = _nfo_artwork(poster, nfo_dir, "poster", info["nfo_path"])
    fanart_path = _nfo_artwork(fanart, nfo_dir, "backdrop", info["nfo_path"])
    if series_info is not None:
        series_dir = os.path.dirname(series_info["nfo_path"])
        if not poster_path:
            poster_path = _nfo_artwork(
                (series_info["thumbs"]["posters"] or [""])[0], series_dir,
                "poster", series_info["nfo_path"])
        if not fanart_path:
            fanart_path = _nfo_artwork(
                (series_info["thumbs"]["fanarts"] or [""])[0], series_dir,
                "backdrop", series_info["nfo_path"])
    if poster_path and (not row.cover_path or _is_nfo_art(row.cover_path)):
        row.cover_path = poster_path
    if fanart_path and (not row.backdrop_path or _is_nfo_art(row.backdrop_path)):
        row.backdrop_path = fanart_path
    row.updated_at = now()


def _apply_series_art(row: CinemaMedia, series_info: dict) -> None:
    """Give an episode the series poster/backdrop from `tvshow.nfo`."""
    nfo_dir = os.path.dirname(series_info["nfo_path"])
    poster = (series_info["thumbs"]["posters"] or [""])[0]
    fanart = (series_info["thumbs"]["fanarts"] or [""])[0]
    poster_path = _nfo_artwork(poster, nfo_dir, "poster", series_info["nfo_path"])
    if poster_path and (not row.cover_path or _is_nfo_art(row.cover_path)):
        row.cover_path = poster_path
    fanart_path = _nfo_artwork(fanart, nfo_dir, "backdrop", series_info["nfo_path"])
    if fanart_path and (not row.backdrop_path or _is_nfo_art(row.backdrop_path)):
        row.backdrop_path = fanart_path


def _is_nfo_art(path: str) -> bool:
    """Artwork downloaded by this module (safe to refresh on later scans)."""
    return os.path.basename(path or "").startswith("nfo_")


def _nfo_artwork(ref: str, nfo_dir: str, kind: str, cache_key: str) -> str:
    """Resolve one `<thumb>` reference to a local file path.

    Local relative paths are used as-is; URLs are downloaded once into the
    NEXUS data directory under a deterministic name (repeat scans reuse the
    cached file). Returns "" when the reference cannot be resolved.
    """
    ref = (ref or "").strip()
    if not ref:
        return ""
    local = nfo_mod.resolve_local_thumb(ref, nfo_dir)
    if local:
        return local
    if not _URL_RE.match(ref):
        return ""
    ext = ".jpg"
    tail = ref.split("?")[0].rsplit(".", 1)
    if len(tail) == 2 and tail[1].lower() in ("jpg", "jpeg", "png", "webp"):
        ext = "." + tail[1].lower()
    dest_dir = config.CINEMA_POSTER_DIR if kind == "poster" else config.CINEMA_BACKDROP_DIR
    dest = Path(dest_dir) / (nfo_mod.artwork_cache_name(cache_key, kind) + ext)
    if dest.is_file() and dest.stat().st_size > 0:
        return str(dest)
    return str(dest) if _download(ref, dest) else ""


# ---------------------------------------------------------------------------
# ffprobe
# ---------------------------------------------------------------------------
def _ffprobe_bin() -> str | None:
    for cand in (config.FFPROBE_BIN, "/usr/bin/ffprobe", "/usr/local/bin/ffprobe",
                 shutil.which("ffprobe") or ""):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def probe(path: str) -> dict:
    """Extract duration, streams, codecs and subtitle/audio track lists."""
    out: dict = {"duration_s": None, "width": None, "height": None,
                 "video_codec": "", "audio_codec": "", "bitrate": None,
                 "subtitles": [], "audio_tracks": []}
    ff = _ffprobe_bin()
    if not ff:
        return _append_sidecars(path, out)
    try:
        proc = subprocess.run(
            [ff, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", path],
            capture_output=True, timeout=20, check=False)
        if proc.returncode != 0:
            return _append_sidecars(path, out)
        data = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return _append_sidecars(path, out)
    fmt = data.get("format") or {}
    try:
        out["duration_s"] = round(float(fmt.get("duration")), 3)
    except (TypeError, ValueError):
        pass
    try:
        out["bitrate"] = int(float(fmt.get("bit_rate")))
    except (TypeError, ValueError):
        pass
    sub_i = 0
    aud_i = 0
    for st in data.get("streams") or []:
        ctype = (st.get("codec_type") or "").lower()
        codec = (st.get("codec_name") or "").lower()
        tags = st.get("tags") or {}
        lang = (tags.get("language") or "").lower()
        title = tags.get("title") or ""
        if ctype == "video":
            if not out["video_codec"]:
                out["video_codec"] = codec
                out["width"] = st.get("width")
                out["height"] = st.get("height")
        elif ctype == "audio":
            if not out["audio_codec"]:
                out["audio_codec"] = codec
            out["audio_tracks"].append({
                "index": aud_i, "stream_index": st.get("index"),
                "language": lang, "title": title, "codec": codec,
                "channels": st.get("channels"),
            })
            aud_i += 1
        elif ctype == "subtitle":
            out["subtitles"].append({
                "index": sub_i, "stream_index": st.get("index"),
                "language": lang, "title": title, "codec": codec,
                "embedded": True,
            })
            sub_i += 1
    return _append_sidecars(path, out)


def _append_sidecars(path: str, out: dict) -> dict:
    """Sidecar subtitle files live next to the video and do not need ffprobe."""
    sub_i = sum(1 for s in out.get("subtitles") or [] if s.get("embedded"))
    for sidecar in _sidecar_subtitles(path):
        sidecar["index"] = sub_i
        out["subtitles"].append(sidecar)
        sub_i += 1
    return out


def _safe_probe(item: tuple[str, int, int]) -> dict | None:
    path = item[0]
    try:
        return probe(path)
    except Exception:
        return None


def _sidecar_subtitles(path: str) -> list[dict]:
    directory = os.path.dirname(path)
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    out: list[dict] = []
    try:
        entries = os.listdir(directory)
    except OSError:
        return out
    for name in sorted(entries):
        low = name.lower()
        ext = os.path.splitext(low)[1]
        if ext not in SUBTITLE_EXTS:
            continue
        if not low.startswith(stem):
            continue
        rest = low[len(stem):].lstrip(" ._-")
        if rest and not re.match(r"^[a-z]{2,3}\.", rest):
            continue
        lang = "und"
        if rest:
            candidate = rest.split(".")[0]
            lang = _LANG_MAP.get(candidate, candidate[:3])
        out.append({
            "index": 0, "stream_index": None, "language": lang,
            "title": os.path.splitext(name)[0], "codec": SUBTITLE_EXTS[ext],
            "embedded": False, "file": os.path.join(directory, name),
            "ext": ext.lstrip("."),
        })
    return out


def _find_art(path: str) -> tuple[str, str]:
    directory = os.path.dirname(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    cover = ""
    backdrop = ""
    try:
        names = set(os.listdir(directory))
    except OSError:
        return "", ""
    for ext in IMAGE_EXTS:
        for cand in (f"poster{ext}", f"folder{ext}", f"cover{ext}",
                     f"{stem}{ext}", f"{stem}-poster{ext}", f"{stem}-thumb{ext}"):
            if cand.lower() in {n.lower() for n in names}:
                full = os.path.join(directory, cand)
                if os.path.isfile(full):
                    cover = cover or full
        for cand in (f"backdrop{ext}", f"fanart{ext}", f"{stem}-fanart{ext}"):
            if cand.lower() in {n.lower() for n in names}:
                full = os.path.join(directory, cand)
                if os.path.isfile(full):
                    backdrop = backdrop or full
    # Episodes: inherit the season/series poster from the parent folder.
    if not cover:
        parent = os.path.dirname(directory)
        if os.path.basename(directory).lower().startswith(("season", "s")):
            for ext in IMAGE_EXTS:
                for cand in (f"poster{ext}", f"folder{ext}"):
                    full = os.path.join(parent, cand)
                    if os.path.isfile(full):
                        cover = full
                        break
                if cover:
                    break
    return cover, backdrop


# ---------------------------------------------------------------------------
# title parsing
# ---------------------------------------------------------------------------
def _clean(text: str) -> str:
    text = text.replace("_", " ").replace(".", " ")
    text = re.sub(r"\s*[\(\[\{]\s*", " (", text)
    text = re.sub(r"\s*[\)\]\}]\s*", ") ", text)
    text = _TECH_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" -_")
    return text


def _sort_key(title: str) -> str:
    t = (title or "").lower()
    for prefix in ("the ", "a ", "an "):
        if t.startswith(prefix):
            return t[len(prefix):].strip()
    return t


def _parse_title(filename: str, parent_dir: str) -> dict:
    stem = os.path.splitext(filename)[0]
    base = stem
    year = None
    ym = _YEAR_RE.search(base)
    if ym:
        year = int(ym.group(1))
        base = base[: ym.start()] + base[ym.end():]
    ep = _EP_RE.search(stem)
    parent_name = os.path.basename(parent_dir.rstrip(os.sep))
    season_dir = _SEASON_DIR_RE.match(parent_name)
    if ep:
        season = int(ep.group(1) or ep.group(3) or 0) or None
        episode = int(ep.group(2) or ep.group(4) or 0) or None
        before = _clean(stem[: ep.start()])
        after = _clean(stem[ep.end():])
        series = before
        if (not series or len(series) < 2) and season_dir:
            series = _clean(os.path.basename(os.path.dirname(parent_dir)))
        if not series:
            series = _clean(parent_name)
        if season is None and season_dir:
            season = int(season_dir.group(1))
        return {"title": after or f"Episode {episode or 1}",
                "kind": "episode", "series_name": series or "Series",
                "season": season, "episode": episode, "year": year}
    title = _clean(base) or _clean(stem)
    return {"title": title, "kind": "movie", "series_name": "",
            "season": None, "episode": None, "year": year}


# ---------------------------------------------------------------------------
# queries
# ---------------------------------------------------------------------------
SORTS = {
    "title": (CinemaMedia.sort_title, "asc"),
    "added": (CinemaMedia.created_at, "desc"),
    "updated": (CinemaMedia.updated_at, "desc"),
    "year": (CinemaMedia.year, "desc"),
    "rating": (CinemaMedia.rating, "desc"),
    "size": (CinemaMedia.size, "desc"),
    "duration": (CinemaMedia.duration_s, "desc"),
}


def _pipe_values(raw: str) -> list[str]:
    return [v.strip() for v in (raw or "").split("|") if v.strip()]


def _pipe_match(column, value: str):
    return column.like(f"%|{value.strip().lower()}|%")


def query_library(db, q: str = "", genre: str = "", year: int | None = None,
                  kind: str = "", collection: str = "", sort: str = "title",
                  order: str = "", limit: int = 60, offset: int = 0,
                  include_hidden: bool = False, include_missing: bool = False,
                  country: str = "", director: str = "", actor: str = "",
                  favorite: bool = False, user_id: int | None = None,
                  ) -> tuple[list[CinemaMedia], int]:
    stmt = select(CinemaMedia)
    if not include_hidden:
        stmt = stmt.where(CinemaMedia.hidden.is_(False))
    if not include_missing:
        stmt = stmt.where(CinemaMedia.missing.is_(False))
    if q:
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(
            func.lower(CinemaMedia.title).like(needle),
            func.lower(CinemaMedia.series_name).like(needle),
            func.lower(CinemaMedia.overview).like(needle),
            func.lower(CinemaMedia.director).like(needle),
            func.lower(CinemaMedia.cast_json).like(needle),
        ))
    if genre:
        stmt = stmt.where(_pipe_match(CinemaMedia.genres, genre))
    if country:
        stmt = stmt.where(_pipe_match(CinemaMedia.countries, country))
    if director:
        stmt = stmt.where(func.lower(CinemaMedia.director).like(
            f"%{director.strip().lower()}%"))
    if actor:
        stmt = stmt.where(func.lower(CinemaMedia.cast_json).like(
            f"%{actor.strip().lower()}%"))
    if year:
        stmt = stmt.where(CinemaMedia.year == int(year))
    if kind in ("movie", "episode"):
        stmt = stmt.where(CinemaMedia.kind == kind)
    if collection:
        stmt = stmt.where(CinemaMedia.id.in_(
            select(CinemaCollectionItem.media_id).join(
                CinemaCollection,
                CinemaCollectionItem.collection_id == CinemaCollection.id
            ).where(CinemaCollection.slug == collection)))
    if favorite and user_id is not None:
        stmt = stmt.where(CinemaMedia.id.in_(
            select(CinemaFavorite.media_id).where(
                CinemaFavorite.user_id == user_id)))
    if sort == "watched":
        plays = func.coalesce(func.sum(CinemaHistory.play_count), 0).label("plays")
        watched = (select(CinemaHistory.media_id.label("media_id"), plays)
                   .group_by(CinemaHistory.media_id).subquery())
        stmt = stmt.outerjoin(watched, watched.c.media_id == CinemaMedia.id)
        col = watched.c.plays
        default_dir = "desc"
    else:
        col, default_dir = SORTS.get(sort, SORTS["title"])
    direction = (order or default_dir).lower()
    col = col.asc() if direction == "asc" else col.desc()
    stmt = stmt.order_by(col, CinemaMedia.id.asc())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.limit(max(1, min(500, limit))).offset(max(0, offset))).all()
    return rows, total


def facets(db, include_hidden: bool = True) -> dict:
    base = select(CinemaMedia.kind, CinemaMedia.genres, CinemaMedia.year,
                  CinemaMedia.countries, CinemaMedia.director,
                  CinemaMedia.cast_json, CinemaMedia.series_name)
    if not include_hidden:
        base = base.where(CinemaMedia.hidden.is_(False))
    rows = db.execute(base).all()
    genres: dict[str, int] = {}
    years: dict[int, int] = {}
    countries: dict[str, int] = {}
    directors: dict[str, int] = {}
    actors: dict[str, int] = {}
    movies = 0
    episodes = 0
    series: set[str] = set()
    for kind, genres_raw, year, countries_raw, director, cast_raw, series_name in rows:
        if kind == "movie":
            movies += 1
        else:
            episodes += 1
            if series_name:
                series.add(series_name.lower())
        for g in _pipe_values(genres_raw):
            key = g.lower()
            genres[key] = genres.get(key, 0) + 1
        if year:
            years[year] = years.get(year, 0) + 1
        for c in _pipe_values(countries_raw):
            key = c.lower()
            countries[key] = countries.get(key, 0) + 1
        if director:
            name = director.strip()
            directors[name] = directors.get(name, 0) + 1
        try:
            cast = json.loads(cast_raw or "[]")
        except ValueError:
            cast = []
        for person in cast if isinstance(cast, list) else []:
            name = (person.get("name") if isinstance(person, dict) else str(person)) or ""
            name = name.strip()
            if name:
                actors[name] = actors.get(name, 0) + 1
    return {"genres": sorted(genres.items()),
            "years": sorted(years.items(), reverse=True),
            "countries": sorted(countries.items(), key=lambda kv: (-kv[1], kv[0])),
            "directors": sorted(directors.items(), key=lambda kv: (-kv[1], kv[0]))[:200],
            "actors": sorted(actors.items(), key=lambda kv: (-kv[1], kv[0]))[:200],
            "counts": {"movie": movies, "episode": episodes,
                       "series": len(series), "total": len(rows)}}


def get_media(db, media_id: int, include_hidden: bool = False) -> CinemaMedia:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        raise HTTPException(404, "Media not found")
    if row.hidden and not include_hidden:
        raise HTTPException(404, "Media not found")
    if row.missing and not include_hidden:
        raise HTTPException(410, "File is missing from disk — run a scan")
    return row


def media_dict(row: CinemaMedia, prefix: str = "/api/cinema/v1",
               include_path: bool = False) -> dict:
    try:
        subs = json.loads(row.subtitles_json or "[]")
    except ValueError:
        subs = []
    try:
        tracks = json.loads(row.audio_tracks_json or "[]")
    except ValueError:
        tracks = []
    for s in subs:
        if s.get("embedded"):
            s["url"] = None
        else:
            s["url"] = f"{prefix}/media/{row.id}/subtitles/{s.get('index', 0)}"
    return {
        "id": row.id,
        "title": row.title,
        "sort_title": row.sort_title,
        "kind": row.kind,
        "series_name": row.series_name,
        "season": row.season,
        "episode": row.episode,
        "year": row.year,
        "overview": row.overview,
        "genres": [g for g in (row.genres or "").split("|") if g],
        "rating": row.rating,
        "tmdb_id": row.tmdb_id,
        "imdb_id": row.imdb_id,
        "duration_s": row.duration_s,
        "width": row.width,
        "height": row.height,
        "video_codec": row.video_codec,
        "audio_codec": row.audio_codec,
        "container": row.container,
        "bitrate": row.bitrate,
        "size": row.size,
        "hidden": row.hidden,
        "missing": row.missing,
        "poster_url": f"{prefix}/media/{row.id}/poster",
        "backdrop_url": (f"{prefix}/media/{row.id}/backdrop"
                         if row.backdrop_path else None),
        "stream_url": f"{prefix}/media/{row.id}/stream",
        "remux_url": f"{prefix}/media/{row.id}/remux",
        "subtitles": subs,
        "audio_tracks": tracks,
        "has_nfo": bool(row.nfo_path),
        "file": {
            "name": os.path.basename(row.path),
            "size": row.size,
            "container": row.container,
            "mtime": int(row.mtime_ns // 1_000_000_000) if row.mtime_ns else None,
            **({"path": row.path} if include_path else {}),
        },
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def art_file(row: CinemaMedia, kind: str = "poster") -> str | None:
    raw = row.cover_path if kind == "poster" else row.backdrop_path
    if not raw:
        return None
    try:
        p = Path(raw).resolve()
    except OSError:
        return None
    allowed = [Path(r).resolve() for r in config.CINEMA_ROOTS]
    allowed += [Path(config.CINEMA_POSTER_DIR).resolve(),
                Path(config.CINEMA_BACKDROP_DIR).resolve()]
    if not any(p == a or p.is_relative_to(a) for a in allowed):
        return None
    return str(p) if p.is_file() else None


# ---------------------------------------------------------------------------
# history / continue watching
# ---------------------------------------------------------------------------
def record_history(db, user_id: int, media_id: int, position_s: float,
                   duration_s: float, started: bool = False) -> CinemaHistory:
    row = db.scalar(select(CinemaHistory).where(
        CinemaHistory.user_id == user_id,
        CinemaHistory.media_id == media_id))
    if row is None:
        row = CinemaHistory(user_id=user_id, media_id=media_id,
                            position_s=0.0, duration_s=0.0, completed=False,
                            play_count=0)
        db.add(row)
    if row.play_count is None:
        row.play_count = 0
    if started:
        row.play_count += 1
        row.completed = False
    row.position_s = max(0.0, float(position_s or 0))
    row.duration_s = max(0.0, float(duration_s or 0))
    if row.duration_s > 0:
        pct = row.position_s / row.duration_s * 100.0
        if pct >= config.CINEMA_COMPLETED_PERCENT:
            row.completed = True
            if row.position_s >= row.duration_s - 5:
                row.position_s = 0.0
    row.updated_at = now()
    return row


def continue_watching(db, user_id: int, limit: int = 20) -> list[dict]:
    rows = db.execute(
        select(CinemaHistory, CinemaMedia)
        .join(CinemaMedia, CinemaMedia.id == CinemaHistory.media_id)
        .where(CinemaHistory.user_id == user_id,
               CinemaHistory.completed.is_(False),
               CinemaHistory.position_s >= config.CINEMA_HISTORY_MIN_POSITION_S,
               CinemaMedia.hidden.is_(False),
               CinemaMedia.missing.is_(False))
        .order_by(CinemaHistory.updated_at.desc())
        .limit(max(1, min(100, limit)))).all()
    out = []
    for hist, media in rows:
        item = media_dict(media)
        item["resume_position_s"] = hist.position_s
        item["resume_updated_at"] = hist.updated_at.isoformat() if hist.updated_at else None
        item["progress_percent"] = (round(hist.position_s / hist.duration_s * 100, 1)
                                    if hist.duration_s else 0)
        out.append(item)
    return out


def history_rows(db, user_id: int, limit: int = 50) -> list[dict]:
    rows = db.execute(
        select(CinemaHistory, CinemaMedia)
        .join(CinemaMedia, CinemaMedia.id == CinemaHistory.media_id)
        .where(CinemaHistory.user_id == user_id)
        .order_by(CinemaHistory.updated_at.desc())
        .limit(max(1, min(200, limit)))).all()
    out = []
    for hist, media in rows:
        out.append({
            "media": media_dict(media),
            "position_s": hist.position_s,
            "duration_s": hist.duration_s,
            "completed": hist.completed,
            "play_count": hist.play_count,
            "updated_at": hist.updated_at.isoformat() if hist.updated_at else None,
        })
    return out


# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------
def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or f"collection-{int(time.time())}"


def create_collection(db, name: str, description: str = "",
                      media_ids: list[int] | None = None) -> CinemaCollection:
    if db.scalar(select(CinemaCollection).where(CinemaCollection.name == name)):
        raise HTTPException(409, "Collection already exists")
    col = CinemaCollection(name=name[:128], slug=slugify(name),
                           description=description[:2000])
    db.add(col)
    db.flush()
    for pos, mid in enumerate(media_ids or []):
        if db.get(CinemaMedia, mid):
            db.add(CinemaCollectionItem(collection_id=col.id, media_id=mid,
                                        position=pos))
    db.commit()
    return col


def collection_from_folder(db, folder: str) -> CinemaCollection:
    folder = os.path.realpath(folder)
    if not path_allowed(folder):
        raise HTTPException(403, "Folder outside the cinema roots")
    rows = db.scalars(select(CinemaMedia).where(
        CinemaMedia.hidden.is_(False), CinemaMedia.missing.is_(False))).all()
    members = [m for m in rows
               if os.path.dirname(os.path.realpath(m.path)) == folder]
    if not members:
        raise HTTPException(404, "No media in that folder")
    name = os.path.basename(folder.rstrip(os.sep)) or "Collection"
    col = db.scalar(select(CinemaCollection).where(CinemaCollection.slug == slugify(name)))
    if col is None:
        col = create_collection(db, name, f"Auto-built from {folder}")
    for pos, m in enumerate(sorted(members, key=lambda x: (x.sort_title, x.id))):
        exists = db.scalar(select(CinemaCollectionItem).where(
            CinemaCollectionItem.collection_id == col.id,
            CinemaCollectionItem.media_id == m.id))
        if not exists:
            db.add(CinemaCollectionItem(collection_id=col.id, media_id=m.id,
                                        position=pos))
    db.commit()
    return col


def list_collections(db) -> list[dict]:
    rows = db.scalars(select(CinemaCollection).order_by(CinemaCollection.name)).all()
    counts = dict(db.execute(
        select(CinemaCollectionItem.collection_id, func.count())
        .group_by(CinemaCollectionItem.collection_id)).all())
    return [{"id": c.id, "name": c.name, "slug": c.slug,
             "description": c.description,
             "count": counts.get(c.id, 0)} for c in rows]


# ---------------------------------------------------------------------------
# TMDB enrichment (explicit, cached, never on scan)
# ---------------------------------------------------------------------------
def _proxied_urlopen(url: str, timeout: float = 12):
    """Open a URL directly, falling back to the VPN HTTP proxy.

    TMDB and image hosts are intermittent from Iran. When direct fails and the
    VPN proxy is healthy (it is started for VPN downloads anyway), retry the
    same request through it - media routing is never changed globally.
    """
    try:
        return urllib.request.urlopen(urllib.request.Request(url), timeout=timeout)
    except Exception as direct_err:
        proxy = (config.DOWNLOAD_PROXY_URL or "").strip()
        if not proxy:
            raise
        try:
            from ..telegram.vpnproxy import vpn_proxy
        except Exception:
            raise direct_err
        if not vpn_proxy.healthy():
            raise
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        return urllib.request.build_opener(handler).open(
            urllib.request.Request(url), timeout=timeout)


def _tmdb_get(path: str, params: dict | None = None) -> dict:
    if not config.TMDB_API_KEY:
        raise HTTPException(503, "TMDB is not configured (NEXUS_TMDB_API_KEY)")
    query = dict(params or {})
    query["api_key"] = config.TMDB_API_KEY
    url = "https://api.themoviedb.org/3" + path + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "NEXUS-Cinema/1.3"})
    try:
        with _proxied_urlopen(req.full_url, 12) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"TMDB error {e.code}") from e
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"TMDB unreachable: {e}") from e


def _download(url: str, dest: Path) -> bool:
    try:
        with _proxied_urlopen(url, 20) as r:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(r.read(8 * 1024 * 1024))
        return True
    except Exception:
        return False


def enrich_media(db, media_id: int) -> CinemaMedia:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        raise HTTPException(404, "Media not found")
    if row.kind == "episode":
        raise HTTPException(400, "Episodes keep file metadata; enrich the "
                                 "series folder or a movie instead")
    params = {"query": row.series_name or row.title}
    if row.year:
        params["year"] = row.year
    data = _tmdb_get("/search/movie", params)
    results = data.get("results") or []
    if not results:
        raise HTTPException(404, "No TMDB match")
    best = results[0]
    detail = _tmdb_get(f"/movie/{best['id']}", {"append_to_response": "credits"})
    row.title = detail.get("title") or row.title
    row.sort_title = _sort_key(row.title)
    row.overview = (detail.get("overview") or "")[:4000]
    row.year = int((detail.get("release_date") or "")[:4] or row.year or 0) or None
    row.rating = detail.get("vote_average")
    row.tmdb_id = detail.get("id")
    row.imdb_id = detail.get("imdb_id") or ""
    genres = [g.get("name", "") for g in detail.get("genres") or []]
    row.genres = "|" + "|".join(g.lower() for g in genres if g) + "|" if genres else ""
    countries = [c.get("name", "") for c in detail.get("production_countries") or []]
    countries = [c for c in countries if c]
    row.countries = ("|" + "|".join(c.lower() for c in countries) + "|") if countries else ""
    credits = detail.get("credits") or {}
    directors = [c.get("name", "") for c in credits.get("crew") or []
                 if (c.get("job") or "") == "Director" and c.get("name")]
    row.director = ", ".join(dict.fromkeys(directors))[:256]
    cast = [{"name": c.get("name", ""), "role": c.get("character", "") or ""}
            for c in (credits.get("cast") or [])[:16] if c.get("name")]
    row.cast_json = json.dumps(cast, ensure_ascii=False)
    if detail.get("runtime"):
        row.duration_s = float(detail["runtime"] * 60)
    poster = detail.get("poster_path")
    if poster:
        dest = Path(config.CINEMA_POSTER_DIR) / f"tmdb_{detail['id']}_poster.jpg"
        if _download(config.TMDB_IMAGE_BASE + poster, dest):
            row.cover_path = str(dest)
    backdrop = detail.get("backdrop_path")
    if backdrop:
        dest = Path(config.CINEMA_BACKDROP_DIR) / f"tmdb_{detail['id']}_backdrop.jpg"
        if _download("https://image.tmdb.org/t/p/w1280" + backdrop, dest):
            row.backdrop_path = str(dest)
    row.updated_at = now()
    db.commit()
    return row


# ---------------------------------------------------------------------------
# Auto-enrichment worker (Jellyfin-like covers without manual clicks)
# ---------------------------------------------------------------------------
# After each scan, every movie/series without poster art goes into a queue.
# A slow background thread works through it: TMDB when a key is configured,
# otherwise the Film2Media catalog image. The library UI immediately gets a
# deterministic SVG placeholder, so cards never look broken either way.
import queue as _queue_mod

_enrich_queue: "_queue_mod.Queue[int]" = _queue_mod.Queue()
_enrich_pending: set[int] = set()
_enrich_state = {"queued": 0, "running": False, "done": 0, "failed": 0,
                 "last_error": None, "worker_started": False}
_enrich_lock = threading.Lock()


def enrich_status() -> dict:
    return {**_enrich_state, "pending": _enrich_queue.qsize()}


def _enqueue(ids: list[int]) -> int:
    added = 0
    with _enrich_lock:
        for mid in ids:
            if mid in _enrich_pending:
                continue
            _enrich_pending.add(mid)
            _enrich_queue.put(mid)
            added += 1
        _enrich_state["queued"] += added
    if added:
        _enrich_pending_wake.set()
    return added


def enqueue_missing_art(limit: int = 400) -> int:
    """Queue every non-episode title that still has no poster art."""
    with SessionLocal() as db:
        rows = db.scalars(select(CinemaMedia.id).where(
            CinemaMedia.hidden.is_(False),
            CinemaMedia.missing.is_(False),
            CinemaMedia.kind == "movie",
            CinemaMedia.cover_path.is_(None)).limit(limit)).all()
        # movies whose cover file vanished from disk are retried too
        extra = [m.id for m in db.scalars(select(CinemaMedia).where(
            CinemaMedia.hidden.is_(False), CinemaMedia.kind == "movie",
            CinemaMedia.cover_path.is_not(None))).all()
            if m.cover_path and not os.path.isfile(m.cover_path)][: limit]
    return _enqueue(list(rows) + extra)


def _f2m_lookup(title: str, year: int | None, kind: str) -> dict | None:
    """Best Film2Media hit for a title; the catalog image becomes the poster."""
    if not config.CINEMA_ENRICH_FALLBACK_F2M:
        return None
    try:
        from . import online as online_catalog
        data = online_catalog.search(title.strip()[:80], limit=12)
        items = [i for i in data.get("items", []) if i.get("image")]
        if not items:
            return None

        def score(item: dict) -> float:
            s = 0.0
            name = (item.get("title") or "").lower()
            want = (title or "").lower()
            if want and want[:24] in name:
                s += 2.0
            if year and item.get("year") == year:
                s += 1.5
            if (kind == "series") == (item.get("kind") == "series"):
                s += 0.5
            try:
                s += min(float(item.get("rating") or 0) / 10.0, 1.0) * 0.5
            except (TypeError, ValueError):
                pass
            return s

        items.sort(key=score, reverse=True)
        return items[0]
    except Exception:
        return None


def auto_enrich_media(media_id: int) -> str:
    """Fetch metadata/artwork for one title. Returns the source used."""
    with SessionLocal() as db:
        row = db.get(CinemaMedia, media_id)
        if row is None or row.kind == "episode":
            return "skipped"
        if row.cover_path and os.path.isfile(row.cover_path):
            return "already"
        title = row.series_name or row.title
        source = "none"
        if config.TMDB_API_KEY:
            try:
                enrich_media(db, media_id)
                db.expire(row)
                source = "tmdb"
            except Exception:
                db.rollback()
                source = "none"
        if not (row.cover_path and os.path.isfile(row.cover_path)):
            hit = _f2m_lookup(title, row.year,
                              "series" if row.series_name else "movie")
            if hit:
                image = (hit.get("image") or "").strip()
                dest = Path(config.CINEMA_POSTER_DIR) / (
                    f"f2m_{hashlib.sha1(image.encode()).hexdigest()[:16]}.jpg")
                if image and _download(image, dest) and dest.stat().st_size > 1024:
                    row.cover_path = str(dest)
                    if source == "none":
                        source = "f2m"
                if not row.year and hit.get("year"):
                    row.year = hit["year"]
                if row.rating in (None, 0) and hit.get("rating"):
                    try:
                        row.rating = float(hit["rating"])
                    except (TypeError, ValueError):
                        pass
            elif source == "none":
                source = "not_found"
        row.updated_at = now()
        db.commit()
        return source


def _enrich_worker() -> None:
    _set_enrich(running=True)
    while True:
        try:
            media_id = _enrich_queue.get(timeout=5)
        except _queue_mod.Empty:
            _set_enrich(running=False)
            # idle: wait for the next enqueue without burning CPU
            _enrich_pending_wake.wait()
            _enrich_pending_wake.clear()
            _set_enrich(running=True)
            continue
        try:
            auto_enrich_media(media_id)
            with _enrich_lock:
                _enrich_state["done"] += 1
                _enrich_pending.discard(media_id)
        except Exception as e:
            with _enrich_lock:
                _enrich_state["failed"] += 1
                _enrich_state["last_error"] = str(e)[:200]
                _enrich_pending.discard(media_id)
        time.sleep(config.CINEMA_ENRICH_INTERVAL_S)


_enrich_pending_wake = threading.Event()
_enrich_worker_thread: threading.Thread | None = None


def _set_enrich(**kw) -> None:
    with _enrich_lock:
        _enrich_state.update(kw)


def start_enrich_worker() -> None:
    global _enrich_worker_thread
    if _enrich_state.get("worker_started"):
        return
    _enrich_state["worker_started"] = True
    _enrich_worker_thread = threading.Thread(target=_enrich_worker,
                                             name="cinema-enrich", daemon=True)
    _enrich_worker_thread.start()


def queue_enrichment(ids: list[int]) -> int:
    return _enqueue(ids)
