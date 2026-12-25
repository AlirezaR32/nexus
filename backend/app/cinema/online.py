"""Film2Media online catalog.

The site exposes a Meilisearch-backed `/quick-search?q=` JSON endpoint and
WordPress post pages whose download buttons are direct media URLs. NEXUS only
reads this catalog from the admin panel; files are downloaded by aria2 and enter
the local library on the next scan.

Only the configured base host and its mirrors are ever requested. A mirror list
is tried in order because the primary domain sometimes blocks datacenter IPs.
"""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import HTTPException

from .. import config

_ANCHOR_RE = re.compile(
    r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_OG_TITLE_RE = re.compile(
    r"<meta[^>]+property=[\"']og:title[\"'][^>]+content=[\"']([^\"']*)[\"']",
    re.IGNORECASE)
_OG_IMAGE_RE = re.compile(
    r"<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']*)[\"']",
    re.IGNORECASE)
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_QUALITY_RE = re.compile(r"کیفیت\s*[:：]?\s*([^<\n\r]*)", re.UNICODE)
_ENCODER_RE = re.compile(r"انکودر\s*[:：]?\s*([^<\n\r]*)", re.UNICODE)
_DOWNLOAD_TEXT = "دانلود"
_SUBTITLE_TEXT = "زیرنویس"


def bases() -> list[str]:
    out = [config.FILM2MEDIA_BASE.rstrip("/")]
    for m in config.FILM2MEDIA_MIRRORS:
        m = m.rstrip("/")
        if m and m not in out:
            out.append(m)
    return out


def _hosts() -> set[str]:
    return {urllib.parse.urlparse(b).hostname or "" for b in bases()}


def _headers(base: str) -> dict:
    return {
        "User-Agent": config.FILM2MEDIA_USER_AGENT,
        "Referer": base + "/",
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "fa,en;q=0.8",
    }


def _get(url: str, base: str, timeout: float | None = None) -> tuple[bytes, str]:
    timeout = timeout or config.FILM2MEDIA_TIMEOUT_S
    req = urllib.request.Request(url, headers=_headers(base))
    # Film2Media is reached directly; a host-level HTTP proxy must not intercept
    # loopback test servers or LAN mirror lookups.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.read(8 * 1024 * 1024), r.geturl()
    except urllib.error.HTTPError as e:
        body = e.read(200).decode("utf-8", "replace")
        raise HTTPException(
            502, f"Film2Media answered {e.code} for this server "
                 f"({'blocked' if e.code == 403 else body[:80]}). "
                 f"Try another mirror via NEXUS_FILM2MEDIA_MIRRORS.") from e
    except (urllib.error.URLError, OSError) as e:
        raise HTTPException(502, f"Film2Media unreachable: {e}") from e


def _get_any(url_path: str, timeout: float | None = None) -> tuple[bytes, str, str]:
    last: Exception | None = None
    for base in bases():
        try:
            data, final = _get(urllib.parse.urljoin(base + "/", url_path), base, timeout)
            return data, final, base
        except HTTPException as e:
            last = e
            continue
    raise last or HTTPException(502, "Film2Media unreachable")


def _search_url(query: str, limit: int) -> str:
    return "/quick-search?" + urllib.parse.urlencode({"q": query, "limit": limit})


def _normalize_hit(hit: dict, base: str) -> dict | None:
    data = hit.get("_formatted") if isinstance(hit.get("_formatted"), dict) else {}
    merged = {**hit, **data}
    post_id = merged.get("post_id") or merged.get("id") or ""
    if not post_id:
        return None
    kind = "series" if merged.get("type") == "series" else "movie"
    raw_url = merged.get("url") or ""
    raw_image = merged.get("image") or ""
    year = merged.get("year")
    try:
        year = int(year) if year else None
    except (TypeError, ValueError):
        year = None
    return {
        "id": f"{merged.get('type', 'post')}_{post_id}",
        "post_id": str(post_id),
        "kind": kind,
        "title": merged.get("title") or "",
        "title_fa": merged.get("title_fa") or "",
        "year": year,
        "rating": merged.get("rating"),
        "image": urllib.parse.urljoin(base + "/", raw_image) if raw_image else "",
        "url": urllib.parse.urljoin(base + "/", raw_url) if raw_url else "",
        "imdb_id": merged.get("imdb_id") or "",
        "meta": merged.get("meta_data") or "",
        "dubbed": bool(int(merged.get("is_dubbled") or 0)),
        "hardsub": bool(int(merged.get("is_hardsub") or 0)),
        "members_only": bool(int(merged.get("is_members_only") or 0)),
        "votes": merged.get("votes"),
    }


def search(query: str, limit: int = 30) -> dict:
    q = (query or "").strip()
    if len(q) < 2:
        raise HTTPException(400, "Query must be at least 2 characters")
    limit = max(1, min(50, limit))
    raw, _final, base = _get_any(_search_url(q, limit))
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise HTTPException(502, "Film2Media search returned invalid JSON")
    hits = data if isinstance(data, list) else data.get("hits") or []
    items = []
    seen = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        item = _normalize_hit(hit, base)
        if item and item["url"] not in seen:
            seen.add(item["url"])
            items.append(item)
    return {"query": q, "items": items[:limit], "source": base}


def validate_post_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url or "")
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "Post URL must be http(s)")
    if parsed.hostname not in _hosts():
        raise HTTPException(403, "Post URL host is not an allowed Film2Media host")
    if parsed.username or parsed.password:
        raise HTTPException(400, "Credentials in URLs are not allowed")
    return url


def _clean_text(fragment: str) -> str:
    text = _TAG_RE.sub(" ", fragment or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _nearest_section(html_text: str, pos: int) -> str:
    window = html_text[max(0, pos - 4000):pos]
    dubbed = window.rfind("دوبله فارسی")
    hardsub = window.rfind("زیرنویس فارسی")
    if dubbed == -1 and hardsub == -1:
        return ""
    return "dubbed" if dubbed > hardsub else "hardsub"


def parse_post(page_html: str, page_url: str) -> dict:
    """Extract grouped download links from a post page.

    The theme renders links as plain anchors whose visible text contains the
    Persian word for "download"; quality and encoder labels sit in the text just
    before each anchor. The parser is tolerant: if a label is missing it falls
    back to the filename.
    """
    title = ""
    m = _OG_TITLE_RE.search(page_html)
    if m:
        title = html.unescape(m.group(1)).strip()
    if not title:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", page_html, re.IGNORECASE | re.DOTALL)
        if m:
            title = _clean_text(m.group(1))
    poster = ""
    m = _OG_IMAGE_RE.search(page_html)
    if m:
        poster = urllib.parse.urljoin(page_url, html.unescape(m.group(1)).strip())

    groups: dict[str, dict] = {}
    seen: set[str] = set()
    for match in _ANCHOR_RE.finditer(page_html):
        href = html.unescape(match.group(1)).strip()
        text = _clean_text(match.group(2))
        if not href or href.startswith("#"):
            continue
        if _DOWNLOAD_TEXT not in text and "download" not in text.lower():
            continue
        if _SUBTITLE_TEXT in text or "مشکل" in text or "باکس" in text:
            continue
        if not re.match(r"^https?://", href, re.IGNORECASE):
            continue
        if href in seen:
            continue
        seen.add(href)
        before = page_html[max(0, match.start() - 1200):match.start()]
        quality = ""
        mq = list(_QUALITY_RE.finditer(before))
        if mq:
            fragment = mq[-1].group(1)
            cut = fragment.find("انکودر")
            if cut != -1:
                fragment = fragment[:cut]
            quality = _clean_text(fragment)[:80]
        encoder = ""
        me = list(_ENCODER_RE.finditer(before))
        if me:
            encoder = _clean_text(me[-1].group(1))[:80]
        section = _nearest_section(page_html, match.start())
        if not section:
            path = urllib.parse.urlparse(href).path.upper()
            if "/DUB/" in path:
                section = "dubbed"
            elif "/SUB/" in path:
                section = "hardsub"
            else:
                section = "other"
        filename = Path(urllib.parse.urlparse(href).path).name
        if not quality:
            quality = filename.rsplit(".", 1)[0][:80]
        groups.setdefault(section, {"key": section, "links": []})
        groups[section]["links"].append({
            "url": href,
            "quality": quality,
            "encoder": encoder,
            "filename": filename,
        })

    labels = {"dubbed": "Persian dubbed", "hardsub": "Hardcoded Persian subtitle",
              "other": "Other versions"}
    sections = []
    for key in ("dubbed", "hardsub", "other"):
        if key in groups and groups[key]["links"]:
            sections.append({"key": key, "label": labels[key],
                             "links": groups[key]["links"]})
    year = None
    ym = _YEAR_RE.search(title)
    if ym:
        year = int(ym.group(1))
    return {"title": title, "year": year, "poster": poster,
            "sections": sections, "source_url": page_url}


def post(url: str) -> dict:
    validate_post_url(url)
    raw, final, base = _get_any(url)
    page = raw.decode("utf-8", "replace")
    data = parse_post(page, final)
    if not data["sections"]:
        raise HTTPException(
            404, "No download links found. The post may be members-only, "
                 "removed, or the page layout changed.")
    data["base"] = base
    return data


# ---------------------------------------------------------------------------
# Catalog browsing: archive pages (movies / series / genres / sort / pages).
# The layout matches the WordPress theme used by Film2Media: each card is an
# `<article class="entry">` with a stretched-link anchor, an `entry-title` h2,
# a poster image, a `x.x / 10` rating and an `entry-ganers` genre block.
# ---------------------------------------------------------------------------
_ARTICLE_RE = re.compile(r"<article class=\"entry\">([\s\S]*?)</article>", re.IGNORECASE)
_STRETCHED_LINK_RE = re.compile(
    r"<a[^>]*href=\"([^\"]+)\"[^>]*class=\"[^\"]*stretched-link", re.IGNORECASE)
_ENTRY_TITLE_RE = re.compile(r"<h2 class=\"entry-title\">([\s\S]*?)</h2>", re.IGNORECASE)
_IMG_SRC_RE = re.compile(r"<img[^>]*\ssrc=\"([^\"]+)\"", re.IGNORECASE)
_RATING_RE = re.compile(r"<strong[^>]*>([\d.]+)</strong>\s*/\s*10", re.IGNORECASE)
_GENRES_BLOCK_RE = re.compile(r"<div class=\"entry-ganers\">([\s\S]*?)</div>", re.IGNORECASE)
_GENRE_LINK_RE = re.compile(
    r"<a[^>]+href=\"[^\"]*/genres/([^/?\"]+)/[^\"]*\"[^>]*>([\s\S]*?)</a>", re.IGNORECASE)
_GENRE_PAGE_RE = re.compile(
    r"<li><a href=\"[^\"]*/genres/([^/?\"]+)/\?type=(movie|series)\">([\s\S]*?)</a>"
    r"\s*(?:\((\d+)\))?", re.IGNORECASE)
_NEXT_PAGE_RE = re.compile(r"<link[^>]+rel=\"next\"", re.IGNORECASE)
_SEARCH_NEXT_RE = re.compile(r"<a[^>]*class=\"[^\"]*page-numbers", re.IGNORECASE)

SORT_OPTIONS = ("newest", "modified", "popular", "imdb_rate", "release")

_GENRE_SLUG_FA = {
    "action": "اکشن", "adventure": "ماجراجویی", "animation": "انیمیشن",
    "anime": "انیمه", "biography": "زندگی‌نامه", "comedy": "کمدی",
    "crime": "جنایی", "documentary": "مستند", "drama": "درام",
    "family": "خانوادگی", "fantasy": "فانتزی", "history": "تاریخی",
    "horror": "ترسناک", "music": "موسیقی", "mystery": "معمایی",
    "romance": "عاشقانه", "sci-fi": "علمی تخیلی", "short": "کوتاه",
    "sport": "ورزشی", "thriller": "هیجانی", "war": "جنگی", "western": "وسترن",
}


def _decode_entities(text: str) -> str:
    text = html.unescape(text or "")
    return re.sub(r"\s+", " ", text).strip()


def _entry_year(fragment: str, title: str) -> int | None:
    for candidate in (title, _clean_text(fragment)[:200]):
        m = _YEAR_RE.search(candidate or "")
        if m:
            return int(m.group(1))
    return None


def _parse_catalog_entries(page_html: str, base: str,
                           fallback_kind: str | None = None) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for match in _ARTICLE_RE.finditer(page_html):
        block = match.group(1)
        link_m = _STRETCHED_LINK_RE.search(block)
        title_m = _ENTRY_TITLE_RE.search(block)
        if not link_m or not title_m:
            continue
        url = urllib.parse.urljoin(base + "/", html.unescape(link_m.group(1)).strip())
        title = _decode_entities(title_m.group(1))
        if not url or not title or url in seen:
            seen.add(url)
            continue
        poster_m = _IMG_SRC_RE.search(block)
        rating_m = _RATING_RE.search(block)
        genres_m = _GENRES_BLOCK_RE.search(block)
        genres: list[str] = []
        if genres_m:
            for gm in _GENRE_LINK_RE.finditer(genres_m.group(1)):
                name = _decode_entities(gm.group(2))
                if name and name not in genres:
                    genres.append(name)
        kind = fallback_kind or ("series" if "/series/" in url else "movie")
        items.append({
            "post_id": "",
            "kind": kind,
            "title": title,
            "title_fa": "",
            "year": _entry_year(block, title),
            "rating": float(rating_m.group(1)) if rating_m else None,
            "image": urllib.parse.urljoin(base + "/", html.unescape(poster_m.group(1)).strip())
                     if poster_m else "",
            "url": url,
            "imdb_id": "",
            "meta": "",
            "genres": genres,
            "dubbed": False,
            "hardsub": False,
            "members_only": False,
            "votes": None,
        })
        seen.add(url)
    return items


def _archive_path(kind: str, genre: str, sortby: str, page: int) -> str:
    kind = kind if kind in ("movie", "series") else "movie"
    if genre:
        path = f"/genres/{urllib.parse.quote(genre.strip())}/?type={kind}"
    else:
        path = f"/{kind}s/"
    path += "&" if "?" in path else "?"
    return path + urllib.parse.urlencode({
        "sortby": sortby if sortby in SORT_OPTIONS else "newest",
        "paged": max(1, page)})


def browse(kind: str = "movie", genre: str = "", sortby: str = "newest",
           page: int = 1) -> dict:
    """Browse the catalog archive: latest/popular movies or series, per genre."""
    raw, final, base = _get_any(_archive_path(kind, genre, sortby, page))
    page_html = raw.decode("utf-8", "replace")
    items = _parse_catalog_entries(page_html, base,
                                   "series" if kind == "series" else "movie")
    return {"kind": kind, "genre": genre, "sortby": sortby, "page": page,
            "items": items, "has_more": bool(_NEXT_PAGE_RE.search(page_html)),
            "source": base}


def genres() -> dict:
    """Genre slugs for movies and series from the archive sidebar."""
    raw, _final, base = _get_any("/")
    page_html = raw.decode("utf-8", "replace")
    buckets: dict[str, list[dict]] = {"movie": [], "series": []}
    for gm in _GENRE_PAGE_RE.finditer(page_html):
        slug = gm.group(1).strip()
        kind = "series" if gm.group(2).lower().startswith("series") else "movie"
        name = _decode_entities(gm.group(3))
        count = int(gm.group(4)) if gm.group(4) else None
        if not slug:
            continue
        entry = {"slug": slug, "name": _GENRE_SLUG_FA.get(slug, name or slug),
                 "count": count}
        if entry["name"] not in [g["name"] for g in buckets[kind]]:
            buckets[kind].append(entry)
    return {"movie": buckets["movie"], "series": buckets["series"],
            "source": base}


def search_pages(query: str, page: int = 1, limit: int = 30) -> dict:
    """Search with a JSON-first strategy and an archive fallback.

    The Meilisearch quick-search endpoint is fast but occasionally gated; the
    WordPress `?s=` search always answers, so both paths share one result shape.
    """
    q = (query or "").strip()
    if len(q) < 2:
        raise HTTPException(400, "Query must be at least 2 characters")
    try:
        data = search(q, limit)
        if data["items"]:
            data["page"] = 1
            data["has_more"] = False
            return data
    except HTTPException as quick_err:
        raw, final, base = _get_any("/?" + urllib.parse.urlencode(
            {"s": q, "paged": max(1, page)}))
        page_html = raw.decode("utf-8", "replace")
        items = _parse_catalog_entries(page_html, base)
        if not items:
            raise quick_err
        return {"query": q, "items": items[:limit], "page": max(1, page),
                "has_more": bool(_SEARCH_NEXT_RE.search(page_html)),
                "source": base}
    # quick-search answered but empty: fall through to the archive search
    raw, final, base = _get_any("/?" + urllib.parse.urlencode(
        {"s": q, "paged": max(1, page)}))
    page_html = raw.decode("utf-8", "replace")
    items = _parse_catalog_entries(page_html, base)
    return {"query": q, "items": items[:limit], "page": max(1, page),
            "has_more": bool(_SEARCH_NEXT_RE.search(page_html)),
            "source": base}
