"""Online subtitle search and download.

Providers: OpenSubtitles (REST API) and Subdl. Each provider is isolated: a
failure or missing API key in one provider never stops the others. API keys are
read from the server environment and never sent to clients.

A downloaded subtitle is stored under the cinema data directory (never in the
media folders) and attached to the title through `cinema_media_subtitles`.
"""
from __future__ import annotations

import contextlib
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, select

from .. import config
from .models import CinemaMedia, CinemaMediaSubtitle

_LANGS = {"fa": "fa", "per": "fa", "pes": "fa", "persian": "fa", "farsi": "fa",
          "en": "en", "eng": "en", "english": "en", "ar": "ar", "ara": "ar",
          "arabic": "ar", "fr": "fr", "fre": "fr", "de": "de", "ger": "de",
          "es": "es", "spa": "es", "tr": "tr", "tur": "tr", "ru": "ru"}
SUBTITLE_EXTS = (".srt", ".vtt", ".ass", ".ssa", ".sub")
MAX_SUB_BYTES = 12 * 1024 * 1024
_TIME_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})([,.])(\d{3})")


def _norm_lang(value: str) -> str:
    v = (value or "").strip().lower()
    return _LANGS.get(v, v[:3] or "und")


def _lang_list(languages: str) -> list[str]:
    out: list[str] = []
    for part in (languages or "fa,en").replace(";", ",").split(","):
        code = _norm_lang(part)
        if code and code not in out and len(code) == 2:
            out.append(code)
    return out or ["fa", "en"]


def _opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(url: str, headers: dict, data: dict | None = None,
               timeout: float = 15) -> dict:
    body = None
    hdrs = dict(headers)
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=hdrs,
                                 method="POST" if body is not None else "GET")
    with _opener().open(req, timeout=timeout) as r:
        return json.loads(r.read(4 * 1024 * 1024).decode("utf-8", "replace") or "{}")


# ---------------------------------------------------------------------------
# OpenSubtitles
# ---------------------------------------------------------------------------
def _opensubtitles_headers() -> dict:
    return {
        "Api-Key": config.OPENSUBTITLES_API_KEY,
        "User-Agent": config.OPENSUBTITLES_USER_AGENT,
        "Accept": "application/json",
    }


def _opensubtitles_search(query: str, year: int | None, imdb_id: str,
                          langs: list[str], limit: int) -> list[dict]:
    if not config.OPENSUBTITLES_API_KEY:
        return []
    params: dict[str, str] = {"languages": ",".join(langs), "order_by": "download_count",
                              "order_direction": "desc", "per_page": str(min(limit, 50))}
    if imdb_id:
        digits = re.sub(r"[^0-9]", "", imdb_id)
        if digits:
            params["imdb_id"] = digits
    if query:
        params["query"] = query
    if year:
        params["year"] = str(year)
    url = config.OPENSUBTITLES_BASE + "/subtitles?" + urllib.parse.urlencode(params)
    data = _http_json(url, _opensubtitles_headers())
    out: list[dict] = []
    for row in data.get("data") or []:
        attrs = row.get("attributes") or {}
        files = attrs.get("files") or []
        file_id = files[0].get("file_id") if files and isinstance(files[0], dict) else None
        if not file_id:
            continue
        out.append({
            "provider": "opensubtitles",
            "id": str(file_id),
            "language": _norm_lang(attrs.get("language") or ""),
            "release": (attrs.get("release") or attrs.get("movie_name") or "")[:200],
            "title": (attrs.get("feature_details", {}) or {}).get("title") or attrs.get("movie_name") or "",
            "format": (files[0].get("file_name") or "").rsplit(".", 1)[-1].lower()[:8],
            "downloads": attrs.get("download_count") or 0,
            "hearing_impaired": bool(attrs.get("hearing_impaired")),
            "machine_translated": bool(attrs.get("machine_translated")),
            "url": "",
        })
    return out


def _opensubtitles_download(file_id: str) -> tuple[str, str]:
    data = _http_json(config.OPENSUBTITLES_BASE + "/download",
                      _opensubtitles_headers(), {"file_id": int(file_id)})
    link = data.get("link") or ""
    name = data.get("file_name") or ""
    if not link.startswith("https://"):
        raise HTTPException(502, "OpenSubtitles did not return a download link")
    return link, name


# ---------------------------------------------------------------------------
# Subdl
# ---------------------------------------------------------------------------
def _subdl_search(query: str, year: int | None, langs: list[str],
                  limit: int) -> list[dict]:
    if not config.SUBDL_API_KEY or not query:
        return []
    params = {
        "api_key": config.SUBDL_API_KEY,
        "film_name": query,
        "languages": ",".join(l.upper() for l in langs),
        "subs_per_page": str(min(limit, 30)),
        "type": "movie",
    }
    if year:
        params["year"] = str(year)
    url = config.SUBDL_BASE + "/subtitles?" + urllib.parse.urlencode(params)
    data = _http_json(url, {"Accept": "application/json", "User-Agent": "NEXUS-Cinema/1.2"})
    out: list[dict] = []
    for row in data.get("subtitles") or []:
        if not isinstance(row, dict):
            continue
        rel = row.get("url") or ""
        if not rel:
            continue
        out.append({
            "provider": "subdl",
            "id": str(row.get("unpack_files") or row.get("sd_id") or rel)[:128],
            "language": _norm_lang(row.get("lang") or row.get("language") or ""),
            "release": (row.get("name") or row.get("release_name") or "")[:200],
            "title": row.get("film_name") or "",
            "format": "srt",
            "downloads": row.get("download_count") or 0,
            "hearing_impaired": False,
            "machine_translated": False,
            "url": rel if rel.startswith("/") else "",
        })
    return out


def _subdl_download(rel: str) -> tuple[str, str]:
    if not rel.startswith("/") or ".." in rel:
        raise HTTPException(400, "Invalid subtitle file reference")
    return config.SUBDL_DOWNLOAD_BASE + rel, rel.rsplit("/", 1)[-1]


# ---------------------------------------------------------------------------
# search / download / storage
# ---------------------------------------------------------------------------
def search(media: CinemaMedia | None, query: str, year: int | None,
           imdb_id: str, languages: str, limit: int = 30) -> dict:
    if media is not None:
        if not query:
            query = (media.series_name if media.kind == "episode" and media.series_name
                     else media.title)
        year = year or media.year
        imdb_id = imdb_id or media.imdb_id or ""
    query = (query or "").strip()[:160]
    if len(query) < 2 and not imdb_id:
        raise HTTPException(400, "Enter a title or an IMDb id")
    langs = _lang_list(languages)
    providers = []
    results: list[dict] = []

    def run(name: str, configured: bool, fn):
        entry = {"name": name, "configured": configured, "error": None}
        providers.append(entry)
        if not configured:
            entry["error"] = "API key not configured"
            return
        try:
            results.extend(fn())
        except HTTPException as e:
            entry["error"] = str(e.detail)[:200]
        except urllib.error.HTTPError as e:
            entry["error"] = f"Provider answered {e.code}"
        except Exception as e:  # a dead provider never breaks the search
            entry["error"] = f"{type(e).__name__}: {str(e)[:120]}"

    run("opensubtitles", bool(config.OPENSUBTITLES_API_KEY),
        lambda: _opensubtitles_search(query, year, imdb_id, langs, limit))
    run("subdl", bool(config.SUBDL_API_KEY),
        lambda: _subdl_search(query, year, langs, limit))
    seen = set()
    unique = []
    for r in results:
        key = (r["provider"], r["id"], r["language"], r["release"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    unique.sort(key=lambda r: (-int(r.get("downloads") or 0), r["language"]))
    return {"query": query, "year": year, "imdb_id": imdb_id,
            "languages": langs, "providers": providers, "results": unique[:limit]}


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1256", "windows-1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if "\ufffd" not in text:
                return text
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "replace")


def _fetch_subtitle_bytes(link: str, allowed_hosts: tuple[str, ...]) -> bytes:
    parsed = urllib.parse.urlparse(link)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h)
                                           for h in allowed_hosts):
        raise HTTPException(403, "Subtitle download host is not allowed")
    req = urllib.request.Request(link, headers={"User-Agent": "NEXUS-Cinema/1.2"})
    try:
        with _opener().open(req, timeout=25) as r:
            final = urllib.parse.urlparse(r.geturl())
            fhost = (final.hostname or "").lower()
            if final.scheme != "https" or not any(fhost == h or fhost.endswith("." + h)
                                                  for h in allowed_hosts):
                raise HTTPException(403, "Subtitle redirect target is not allowed")
            data = r.read(MAX_SUB_BYTES + 1)
    except HTTPException:
        raise
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Subtitle provider answered {e.code}") from e
    except Exception as e:
        raise HTTPException(502, f"Subtitle download failed: {e}") from e
    if len(data) > MAX_SUB_BYTES:
        raise HTTPException(413, "Subtitle file is too large")
    return data


def _unpack(data: bytes, prefer_ext: str = "") -> tuple[bytes, str]:
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = [n for n in zf.namelist()
                         if not n.endswith("/") and n.lower().endswith(SUBTITLE_EXTS)]
                if not names:
                    raise HTTPException(422, "The archive contains no subtitle file")
                names.sort(key=lambda n: (0 if n.lower().endswith(prefer_ext or ".srt") else 1,
                                          len(n)))
                info = zf.getinfo(names[0])
                if info.file_size > MAX_SUB_BYTES:
                    raise HTTPException(413, "Subtitle file is too large")
                return zf.read(names[0]), os.path.splitext(names[0])[1].lower().lstrip(".")
        except zipfile.BadZipFile as e:
            raise HTTPException(422, "The downloaded archive is damaged") from e
    ext = (prefer_ext or ".srt").lower()
    if not ext.startswith("."):
        ext = "." + ext
    if ext not in SUBTITLE_EXTS:
        ext = ".srt"
    return data, ext.lstrip(".")


def store_selected(db, media: CinemaMedia, provider: str, provider_id: str,
                   url: str, language: str, release: str) -> dict:
    provider = (provider or "").lower().strip()
    lang = _norm_lang(language)
    if provider == "opensubtitles":
        if not config.OPENSUBTITLES_API_KEY:
            raise HTTPException(503, "OpenSubtitles is not configured on this server")
        if not re.fullmatch(r"\d{1,12}", provider_id or ""):
            raise HTTPException(400, "Invalid OpenSubtitles file id")
        try:
            link, name = _opensubtitles_download(provider_id)
        except urllib.error.HTTPError as e:
            raise HTTPException(502, f"OpenSubtitles answered {e.code}") from e
        data = _fetch_subtitle_bytes(link, ("opensubtitles.com", "opensubtitles.org"))
    elif provider == "subdl":
        if not config.SUBDL_API_KEY:
            raise HTTPException(503, "Subdl is not configured on this server")
        link, name = _subdl_download(url)
        data = _fetch_subtitle_bytes(link, ("subdl.com",))
    else:
        raise HTTPException(400, "Unknown subtitle provider")
    raw, ext = _unpack(data)
    text = _decode_text(raw)
    if ext == "sub" and not re.search(r"\d+\s*-->\s*\d+", text[:4000]):
        ext = "srt"
    folder = Path(config.CINEMA_SUBTITLE_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    existing = db.scalar(select(CinemaMediaSubtitle).where(
        CinemaMediaSubtitle.media_id == media.id,
        CinemaMediaSubtitle.provider == provider,
        CinemaMediaSubtitle.provider_id == provider_id))
    if existing is not None:
        row = existing
    else:
        row = CinemaMediaSubtitle(media_id=media.id, provider=provider,
                                  provider_id=provider_id, language=lang)
        db.add(row)
    row.language = lang
    row.label = (release or name or f"{provider} subtitle")[:200]
    row.release = (release or "")[:256]
    row.file_name = f"media_{media.id}_{provider}_{re.sub(r'[^A-Za-z0-9_-]', '', provider_id)[:40]}.{ext}"
    (folder / row.file_name).write_text(text, encoding="utf-8")
    db.commit()
    return external_dict(row, 0, "/api/cinema/v1")


def store_uploaded(db, media: CinemaMedia, filename: str, data: bytes,
                   language: str = "", label: str = "") -> dict:
    """Attach a subtitle file picked on a phone (or uploaded from the web).

    The phone chooses a local .srt/.vtt/.ass file, this stores it under the
    cinema data dir and registers it as an external track, so every device
    (including the TV) can select it like any other subtitle.
    """
    name = (filename or "subtitle.srt").strip()
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if f".{ext}" not in SUBTITLE_EXTS and ext != "txt":
        raise HTTPException(422, "Only .srt, .vtt, .ass/.ssa or .sub files are supported")
    if len(data) > MAX_SUB_BYTES:
        raise HTTPException(413, "Subtitle file is too large")
    raw, ext2 = _unpack(data, prefer_ext="." + ext if ext else ".srt")
    text = _decode_text(raw)
    if ext2 == "sub" and not re.search(r"\d+\s*-->\s*\d+", text[:4000]):
        ext2 = "srt"
    lang = _norm_lang(language) if language else "fa"
    safe_stem = re.sub(r"[^A-Za-z0-9_-]", "", os.path.splitext(name)[0])[:40] or "import"
    folder = Path(config.CINEMA_SUBTITLE_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time() * 1000) % 100000000
    file_name = f"media_{media.id}_upload_{safe_stem}_{stamp}.{ext2}"
    existing = db.scalar(select(CinemaMediaSubtitle).where(
        CinemaMediaSubtitle.media_id == media.id,
        CinemaMediaSubtitle.provider == "upload",
        CinemaMediaSubtitle.label == (label or name)[:200]))
    if existing is not None:
        row = existing
        old = external_file_path(row)
        if old is not None:
            with contextlib.suppress(OSError):
                old.unlink()
    else:
        row = CinemaMediaSubtitle(media_id=media.id, provider="upload",
                                  provider_id=f"upload-{stamp}", language=lang)
        db.add(row)
    row.language = lang
    row.label = (label or name)[:200]
    row.release = name[:256]
    row.file_name = file_name
    (folder / file_name).write_text(text, encoding="utf-8")
    db.commit()
    return external_dict(row, 0, "/api/cinema/v1")


def external_rows(db, media_id: int) -> list[CinemaMediaSubtitle]:
    return list(db.scalars(select(CinemaMediaSubtitle).where(
        CinemaMediaSubtitle.media_id == media_id).order_by(CinemaMediaSubtitle.id)).all())


def external_dict(row: CinemaMediaSubtitle, index: int, prefix: str = "/api/cinema/v1") -> dict:
    return {
        "index": index, "stream_index": None, "language": row.language,
        "title": row.label or row.release or row.provider,
        "codec": "webvtt" if (row.file_name or "").lower().endswith(".vtt") else "subrip",
        "embedded": False, "external": True,
        "provider": row.provider, "release": row.release,
        "url": f"{prefix}/media/{row.media_id}/subtitles/{index}?external=1",
    }


def external_file_path(row: CinemaMediaSubtitle) -> Path | None:
    name = os.path.basename(row.file_name or "")
    if not name:
        return None
    p = Path(config.CINEMA_SUBTITLE_DIR) / name
    try:
        p = p.resolve()
        root = Path(config.CINEMA_SUBTITLE_DIR).resolve()
    except OSError:
        return None
    if not p.is_relative_to(root) or not p.is_file():
        return None
    return p


def shift_text(text: str, delay_ms: int) -> str:
    """Move every SRT/VTT timestamp by delay_ms (positive = later)."""
    if not delay_ms:
        return text
    delta = delay_ms / 1000.0

    def repl(m: re.Match) -> str:
        h, mi, s, sep, ms = m.groups()
        total = int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000.0 + delta
        if total < 0:
            total = 0.0
        total_ms = int(round(total * 1000))
        hh, rem = divmod(total_ms, 3_600_000)
        mm, rem = divmod(rem, 60_000)
        ss, mmm = divmod(rem, 1000)
        return f"{hh:02d}:{mm:02d}:{ss:02d}{sep}{mmm:03d}"

    return _TIME_RE.sub(repl, text)


def serve_external(row: CinemaMediaSubtitle, delay_ms: int = 0) -> tuple[str, str]:
    p = external_file_path(row)
    if p is None:
        raise HTTPException(410, "Subtitle file is missing on the server")
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(403, f"Read refused: {e}") from e
    if p.suffix.lower() in (".srt", ".vtt"):
        text = shift_text(text, int(delay_ms or 0))
    if p.suffix.lower() == ".vtt":
        return text, "text/vtt; charset=utf-8"
    return text, "application/x-subrip; charset=utf-8"


def delete_for_media(db, media_id: int) -> None:
    rows = external_rows(db, media_id)
    for row in rows:
        p = external_file_path(row)
        if p is not None:
            try:
                p.unlink()
            except OSError:
                pass
    db.execute(delete(CinemaMediaSubtitle).where(CinemaMediaSubtitle.media_id == media_id))


def clean_label(text: str) -> str:
    return html.unescape(text or "").strip()
