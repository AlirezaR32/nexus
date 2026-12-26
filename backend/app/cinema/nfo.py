"""Jellyfin / Kodi `.nfo` metadata reader.

Jellyfin writes one `.nfo` XML file per title:

* movies        - `<Movie Name>.nfo` or `movie.nfo` next to the video
* episodes      - `<S01E05>.nfo` next to the video (+ `tvshow.nfo` in the
                  series root folder holding the series artwork)
* the `<thumb>` elements hold either an image URL or a local relative path

This module never writes to the media folders: downloaded artwork lands in
the NEXUS data directory (like the TMDB enricher), and everything is parsed
defensively - a broken or half-written `.nfo` must never fail a scan.
"""
from __future__ import annotations

import hashlib
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import config

_TEXT_TAGS = ("title", "originaltitle", "showtitle", "plot", "outline",
              "year", "season", "episode", "rating", "id", "tmdbid",
              "studio", "director", "premiered", "aired", "country")
_URL_RE = re.compile(r"^https?://", re.I)
_FILE_URL_RE = re.compile(r"^file://", re.I)


def candidates_for_video(video_path: str) -> list[str]:
    """`.nfo` files that may describe this video, in priority order."""
    directory = os.path.dirname(video_path)
    stem = os.path.splitext(os.path.basename(video_path))[0]
    out: list[str] = []
    for name in (f"{stem}.nfo", "movie.nfo"):
        full = os.path.join(directory, name)
        if full not in out:
            out.append(full)
    return out


def series_nfo_candidates(video_path: str, root: str) -> list[str]:
    """`tvshow.nfo` files walking up from the video folder to the scan root."""
    directory = os.path.dirname(os.path.realpath(video_path))
    stop = os.path.realpath(root)
    out: list[str] = []
    current = directory
    for _ in range(6):  # bounded by scan depth anyway
        candidate = os.path.join(current, "tvshow.nfo")
        out.append(candidate)
        if current == stop or os.path.dirname(current) == current:
            break
        current = os.path.dirname(current)
    return out


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return re.sub(r"\s+", " ", el.text or "").strip()


def _child_int(el: ET.Element, tag: str) -> int | None:
    raw = _text(el.find(tag))
    if not raw:
        return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def _child_float(el: ET.Element, tag: str) -> float | None:
    raw = _text(el.find(tag))
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _tag_text(root: ET.Element, tag: str) -> str:
    el = root.find(tag)
    return _text(el)


def _collect_text_list(root: ET.Element, tag: str) -> list[str]:
    out: list[str] = []
    for el in root.findall(tag):
        value = _text(el)
        if value:
            out.append(value)
    return out


def _thumbs(root: ET.Element) -> dict[str, list[str]]:
    """All `<thumb>` URLs/paths grouped: poster / fanart / banner."""
    posters: list[str] = []
    fanarts: list[str] = []
    banners: list[str] = []
    for el in root.findall("thumb"):
        url = _text(el)
        if not url:
            continue
        aspect = (el.get("aspect") or "").lower()
        if aspect in ("fanart", "backdrop", "clearart"):
            fanarts.append(url)
        elif aspect in ("banner",):
            banners.append(url)
        else:  # poster / keyart / untagged
            posters.append(url)
    fanart_el = root.find("fanart")
    if fanart_el is not None:
        for el in fanart_el.findall("thumb"):
            url = _text(el)
            if url:
                fanarts.append(url)
    return {"posters": posters, "fanarts": fanarts, "banners": banners}


def _cast(root: ET.Element) -> list[dict]:
    out: list[dict] = []
    for el in root.findall("actor"):
        name = _text(el.find("name"))
        if not name:
            continue
        out.append({"name": name[:120], "role": _text(el.find("role"))[:120]})
        if len(out) >= 24:
            break
    return out


def _strip_ids(value: str) -> str:
    """`imdb://tt123`, `tmdb://872` style values -> bare id."""
    v = (value or "").strip()
    if "://" in v:
        v = v.split("://", 1)[1]
    return v.strip()


def parse_xml(text: str) -> ET.Element | None:
    """Parse an `.nfo` body, tolerating junk before the XML root."""
    if not text:
        return None
    body = text
    idx = body.find("<")
    if idx > 0:
        body = body[idx:]
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        # Some .nfo files are plain-text links or HTML - not metadata.
        return None
    if root.tag.lower() not in ("movie", "episodedetails", "tvshow"):
        return None
    return root


def parse_file(nfo_path: str) -> dict | None:
    """Read one `.nfo` file into a normalised dict (None when unusable)."""
    try:
        raw = Path(nfo_path).read_bytes()
    except OSError:
        return None
    if len(raw) > 4 * 1024 * 1024:
        return None
    for encoding in ("utf-8", "utf-8-sig", "cp1256", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None
    root = parse_xml(text)
    if root is None:
        return None
    kind = {"movie": "movie", "episodedetails": "episode",
            "tvshow": "series"}[root.tag.lower()]
    info: dict = {
        "kind": kind,
        "nfo_path": nfo_path,
        "title": _tag_text(root, "title") or _tag_text(root, "originaltitle"),
        "originaltitle": _tag_text(root, "originaltitle"),
        "showtitle": _tag_text(root, "showtitle"),
        "year": _child_int(root, "year"),
        "season": _child_int(root, "season"),
        "episode": _child_int(root, "episode"),
        "plot": _tag_text(root, "plot") or _tag_text(root, "outline"),
        "genres": _collect_text_list(root, "genre"),
        "countries": _collect_text_list(root, "country"),
        "studios": _collect_text_list(root, "studio")[:3],
        "directors": _collect_text_list(root, "director")[:3],
        "cast": _cast(root),
        "rating": _child_float(root, "rating"),
        "thumbs": _thumbs(root),
    }
    # Aired/premiered dates often carry the real year for episodes.
    if not info["year"]:
        for tag in ("premiered", "aired"):
            raw = _tag_text(root, tag)
            m = re.search(r"(19|20)\d{2}", raw)
            if m:
                try:
                    info["year"] = int(m.group(0))
                except ValueError:
                    pass
                break
    # ids
    unique = {}
    for el in root.findall("uniqueid"):
        utype = (el.get("type") or el.get("default") or "").lower()
        value = _text(el)
        if value:
            unique[utype or "unknown"] = value
    imdb = _strip_ids(_tag_text(root, "id"))
    if imdb.startswith("tt"):
        unique.setdefault("imdb", imdb)
    info["imdb_id"] = _strip_ids(unique.get("imdb", ""))
    try:
        info["tmdb_id"] = int(_strip_ids(unique.get("tmdb", ""))) or None
    except ValueError:
        info["tmdb_id"] = _child_int(root, "tmdbid")
    return info


def load_for_video(video_path: str, root: str) -> dict | None:
    """Best `.nfo` metadata for a video: its own file first, then `tvshow.nfo`.

    Returns `{"video": info|None, "series": info|None, "mtime_ns": int,
    "series_mtime_ns": int}` - `None` fields mean no usable `.nfo`.
    """
    video_info: dict | None = None
    video_mtime = 0
    for candidate in candidates_for_video(video_path):
        if not os.path.isfile(candidate):
            continue
        info = parse_file(candidate)
        if info is not None:
            video_info = info
            try:
                video_mtime = os.stat(candidate).st_mtime_ns
            except OSError:
                video_mtime = 0
            break
    series_info: dict | None = None
    series_mtime = 0
    for candidate in series_nfo_candidates(video_path, root):
        if not os.path.isfile(candidate):
            continue
        info = parse_file(candidate)
        if info is not None:
            series_info = info
            try:
                series_mtime = os.stat(candidate).st_mtime_ns
            except OSError:
                series_mtime = 0
            break
    return {"video": video_info, "series": series_info,
            "mtime_ns": video_mtime, "series_mtime_ns": series_mtime}


def resolve_local_thumb(ref: str, nfo_dir: str) -> str | None:
    """A `<thumb>` that points at a local file instead of a URL."""
    value = (ref or "").strip()
    if _FILE_URL_RE.match(value):
        value = value[len("file://"):]
    if _URL_RE.match(value):
        return None
    value = value.replace("\\", os.sep)
    candidate = value if os.path.isabs(value) else os.path.join(nfo_dir, value)
    candidate = os.path.realpath(candidate)
    if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
        return candidate
    return None


def artwork_cache_name(nfo_path: str, kind: str) -> str:
    digest = hashlib.sha1(os.path.realpath(nfo_path).encode("utf-8",
                                                            "surrogateescape")).hexdigest()[:12]
    return f"nfo_{digest}_{kind}"
