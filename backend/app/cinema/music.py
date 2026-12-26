"""Persian music catalog (Radio Javan public JSON API).

The desktop-app endpoint needs no API key and answers from Iranian ISPs, so it
fits the rest of the stack: the server only translates JSON, players fetch the
actual HLS audio directly from the CDN. Every call degrades to a clean 503 so
a blocked host never turns into a broken UI - the section simply reports
"unavailable".
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from fastapi import HTTPException

from .. import config

_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US",
    "x-rj-user-agent": "Radio Javan/5.2.0 (Desktop) com.radioJavan.rj.desktop",
    "User-Agent": config.MUSIC_USER_AGENT,
}


def _api(endpoint: str, params: dict | None = None) -> dict:
    url = config.MUSIC_API_BASE + "/" + endpoint
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=_HEADERS)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=config.MUSIC_TIMEOUT_S) as r:
            return json.loads(r.read(8 * 1024 * 1024).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise HTTPException(404, "Track not found") from e
        raise HTTPException(503, "Music source is not reachable from this "
                                 f"server (HTTP {e.code})") from e
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(503, f"Music source unreachable: {e}") from e


def _short_track(item: dict) -> dict | None:
    """Normalize the compact search-hit shape (id / artist / song / thumbnail)."""
    if not isinstance(item, dict):
        return None
    track_id = item.get("id") or item.get("item")
    if track_id in (None, ""):
        return None
    return {
        "id": str(track_id),
        "artist": (item.get("artist") or "").strip(),
        "song": (item.get("song") or item.get("name") or "").strip(),
        "thumbnail": item.get("thumbnail") or item.get("cover") or "",
        "album": item.get("album") if isinstance(item.get("album"), str) else "",
        "date": item.get("date") or "",
    }


def _song_dict(data: dict) -> dict:
    """Normalize one track. Radio Javan serves a direct MP3 in `link`; older
    responses (and some podcasts) expose an HLS playlist in `hls_link`.
    Either is playable through the server relay, so accept both."""
    hls = (data.get("hls_link") or "").strip()
    direct = (data.get("link") or "").strip()
    stream_url = hls or direct
    track = {
        "id": str(data.get("id") or data.get("item") or ""),
        "artist": (data.get("artist") or "").strip(),
        "song": (data.get("song") or "").strip(),
        "album": data.get("album") if isinstance(data.get("album"), str) else "",
        "date": data.get("date") or "",
        "duration_s": float(data.get("duration") or 0) or None,
        "thumbnail": data.get("thumbnail") or "",
        "hls_url": stream_url,
        "audio_kind": "hls" if stream_url.lower().endswith((".m3u8", ".mpd")) or "m3u8" in stream_url.lower() else "direct",
        "plays": int(data.get("plays") or 0),
        "lyric": (data.get("lyric") or "").strip(),
    }
    if not track["hls_url"]:
        raise HTTPException(404, "This track has no playable stream")
    return track


def search(query: str) -> dict:
    q = (query or "").strip()
    if len(q) < 2:
        raise HTTPException(400, "Query must be at least 2 characters")
    data = _api("search", {"query": q})
    tracks = []
    for item in data.get("mp3s") or []:
        track = _short_track(item)
        if track and track["song"]:
            tracks.append(track)
    return {"query": q, "items": tracks[:50],
            "available": bool(tracks), "source": config.MUSIC_API_BASE}


def trending_searches() -> dict:
    data = _api("search_trending")
    terms = [t for t in (data if isinstance(data, list) else data.get("terms") or [])
             if isinstance(t, str) and t.strip()]
    return {"terms": terms[:24]}


def song(track_id: str) -> dict:
    tid = (track_id or "").strip()
    if not tid.isdigit():
        raise HTTPException(400, "Track id must be numeric")
    data = _api("mp3", {"id": tid})
    if not isinstance(data, dict) or not data:
        raise HTTPException(404, "Track not found")
    return _song_dict(data)


def status() -> dict:
    return {"source": config.MUSIC_API_BASE, "enabled": bool(config.MUSIC_API_BASE)}
