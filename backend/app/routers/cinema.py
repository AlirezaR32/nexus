"""Cinema: local media library, Jellyfin source, TMDB covers, scheduled downloads.

The page is meant to be usable on a TV: large cards, focus-friendly. It reuses
the existing file streaming (/api/files/raw) and aria2 download engine.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import config, security
from ..adapters import files as files_adapter
from ..audit import audit_action

router = APIRouter(prefix="/api/cinema", dependencies=[Depends(security.current_user)])

VIDEO_EXTS = {
    ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm", ".mpg", ".mpeg",
    ".flv", ".wmv", ".ogv", ".3gp",
}
COVER_DIR = Path(config.DATA_DIR) / "cinema" / "covers"

VIDEO_EXTS_SET = VIDEO_EXTS


import json as _json

SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".cache", ".npm", ".venv",
             "venv", ".local", ".config"}


def _list_dir(path: str):
    """List a directory. Direct first; fall back to the privileged helper when
    the service user cannot read it (e.g. /home/alireza/media)."""
    try:
        with os.scandir(path) as it:
            out = []
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                import stat as _st
                kind = ("dir" if _st.S_ISDIR(st.st_mode) else
                        "file" if _st.S_ISREG(st.st_mode) else "other")
                out.append({"name": e.name, "type": kind,
                            "size": st.st_size if kind == "file" else 0,
                            "mtime": int(st.st_mtime)})
            return out
    except (PermissionError, OSError):
        pass
    # privileged helper
    try:
        from .. import helper
        r = helper.files_list(path)
        if r.rc == 0:
            data = _json.loads(r.out)
            return data.get("items", [])
    except Exception:
        pass
    return []


def _scan_videos(root: str, depth: int = 6, limit: int = 800) -> list[dict]:
    out: list[dict] = []
    try:
        rp = files_adapter._resolve(root)
    except HTTPException:
        return out
    if not os.path.isdir(rp) and not os.path.exists(rp):
        # may still be listable via helper
        pass
    # recursive walk (depth-limited), using _list_dir for permission safety
    stack = [(rp, 0)]
    while stack and len(out) < limit:
        dirpath, d = stack.pop()
        if d > depth:
            continue
        entries = _list_dir(dirpath)
        for e in entries:
            name = e.get("name")
            if not name or name.startswith("."):
                continue
            kind = e.get("type")
            full = os.path.join(dirpath, name)
            if kind == "dir":
                if name in SKIP_DIRS:
                    continue
                stack.append((full, d + 1))
            elif kind == "file":
                ext = os.path.splitext(name)[1].lower()
                if ext not in VIDEO_EXTS:
                    continue
                out.append({
                    "name": name,
                    "path": full,
                    "size": int(e.get("size") or 0),
                    "mtime": int(e.get("mtime") or 0),
                    "ext": ext.lstrip("."),
                    "play_url": "/api/files/raw?path=" + urllib.parse.quote(full, safe=""),
                    "stream_url": "/api/files/stream?path=" + urllib.parse.quote(full, safe=""),
                })
                if len(out) >= limit:
                    break
    out.sort(key=lambda x: -x["mtime"])
    return out


@router.get("")
def cinema_home(path: str | None = None, depth: int = 6):
    roots = [path] if path else list(config.FILE_ROOTS)
    items: list[dict] = []
    for r in roots:
        items.extend(_scan_videos(r, depth=depth))
    # de-dupe by path
    seen = set()
    uniq = []
    for it in items:
        if it["path"] in seen:
            continue
        seen.add(it["path"])
        uniq.append(it)
    uniq.sort(key=lambda x: -x["mtime"])
    return {
        "roots": list(config.FILE_ROOTS),
        "count": len(uniq),
        "items": uniq[:500],
        "jellyfin_configured": bool(config.JELLYFIN_API_KEY),
        "tmdb_configured": bool(config.TMDB_API_KEY),
    }


@router.get("/jellyfin/status")
def cinema_jellyfin_status():
    try:
        import urllib.request as _u
        with _u.urlopen(config.JELLYFIN_URL.rstrip("/") + "/health", timeout=3) as r:
            http_ok = r.status == 200
    except Exception:
        http_ok = False
    return {
        "url": config.JELLYFIN_URL,
        "api_key_set": bool(config.JELLYFIN_API_KEY),
        "http_ok": http_ok,
    }


def _jf_request(path: str, timeout: float = 8):
    if not config.JELLYFIN_API_KEY:
        raise HTTPException(503, "Jellyfin API key not configured (NEXUS_JELLYFIN_API_KEY)")
    url = config.JELLYFIN_URL.rstrip("/") + path
    req = urllib.request.Request(url, headers={"X-Emby-Token": config.JELLYFIN_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise HTTPException(e.code, f"Jellyfin: {e.read().decode(errors='replace')[:200]}")
    except Exception as e:
        raise HTTPException(503, f"Jellyfin not reachable: {e}")


@router.get("/jellyfin/libraries")
def cinema_jellyfin_libraries():
    data = _jf_request("/Library/VirtualFolders")
    out = []
    for it in (data or []):
        out.append({
            "name": it.get("Name") or it.get("name"),
            "collection_type": it.get("CollectionType"),
            "item_id": it.get("ItemId"),
            "locations": it.get("Locations") or [],
        })
    return {"items": out}


@router.get("/jellyfin/items")
def cinema_jellyfin_items(parent: str | None = None, limit: int = 60,
                          item_types: str = "Movie,Episode,Video"):
    params = {
        "Recursive": "true",
        "IncludeItemTypes": item_types,
        "Fields": "Overview,RunTimeTicks,ProductionYear,ImageTags,Genres",
        "Limit": str(max(1, min(200, limit))),
        "SortBy": "DateCreated",
        "SortOrder": "Descending",
    }
    if parent:
        params["ParentId"] = parent
    qs = urllib.parse.urlencode(params)
    data = _jf_request("/Items?" + qs)
    items = []
    for it in (data.get("Items") or []):
        iid = it.get("Id")
        img = ""
        if it.get("ImageTags", {}).get("Primary"):
            img = (config.JELLYFIN_URL.rstrip("/") + f"/Items/{iid}/Images/Primary"
                   + "?fillWidth=300&quality=90&api_key=" + urllib.parse.quote(config.JELLYFIN_API_KEY))
        run = it.get("RunTimeTicks")
        dur = int(run / 10000000) if run else None
        items.append({
            "id": iid,
            "name": it.get("Name"),
            "type": it.get("Type"),
            "year": it.get("ProductionYear"),
            "overview": (it.get("Overview") or "")[:400],
            "duration_s": dur,
            "genres": it.get("Genres") or [],
            "image_url": img,
            "play_url": config.JELLYFIN_URL.rstrip("/") + f"/web/index.html#!/details?id={iid}",
        })
    return {"total": data.get("TotalRecordCount", len(items)), "items": items}


class DownloadIn(BaseModel):
    urls: str = Field(min_length=1, max_length=20000)
    dir: str | None = Field(default=None, max_length=4096)


@router.post("/download")
def cinema_download(body: DownloadIn, request: Request):
    security.require_same_origin(request)
    # reuse aria2 bridge by importing downloads module
    from . import downloads as dl
    uris = dl._uris(body.urls)
    target = dl._safe_dir(body.dir or config.ARIA2_DIR)
    gids = [dl._rpc("aria2.addUri", [[u], {"dir": target}]) for u in uris]
    audit_action(request, "cinema.download", target=target[:256], detail=f"{len(gids)} url(s)")
    return {"ok": True, "gids": gids, "dir": target}


class CoverIn(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    year: int | None = None


@router.post("/cover")
def cinema_cover(body: CoverIn, request: Request):
    if not config.TMDB_API_KEY:
        raise HTTPException(503, "TMDB API key not configured (NEXUS_TMDB_API_KEY)")
    security.require_same_origin(request)
    # search TMDB
    q = urllib.parse.quote(body.title)
    url = f"https://api.themoviedb.org/3/search/movie?api_key={config.TMDB_API_KEY}&query={q}"
    if body.year:
        url += f"&year={body.year}"
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        raise HTTPException(502, f"TMDB search failed: {e}")
    results = data.get("results") or []
    if not results:
        raise HTTPException(404, "No TMDB match")
    m = results[0]
    poster = m.get("poster_path")
    cover_path = ""
    if poster:
        COVER_DIR.mkdir(parents=True, exist_ok=True)
        img_url = config.TMDB_IMAGE_BASE + poster
        dest = COVER_DIR / f"tmdb_{m.get('id')}.jpg"
        try:
            with urllib.request.urlopen(img_url, timeout=10) as r:
                dest.write_bytes(r.read())
            cover_path = str(dest)
        except Exception:
            cover_path = ""
    audit_action(request, "cinema.cover", target=body.title[:256], detail=f"tmdb={m.get('id')}")
    return {
        "tmdb_id": m.get("id"),
        "title": m.get("title"),
        "overview": (m.get("overview") or "")[:400],
        "year": (m.get("release_date") or "")[:4],
        "poster_path": poster,
        "cover_path": cover_path,
        "cover_url": ("/api/cinema/cover-file?path=" + urllib.parse.quote(cover_path, safe="")
                     if cover_path else ""),
    }


@router.get("/cover-file")
def cinema_cover_file(path: str):
    # Only files inside the cover cache are served; resolve first so a sibling
    # directory such as "covers_backup" cannot pass a string-prefix check.
    try:
        p = Path(path).resolve()
    except Exception:
        raise HTTPException(400, "bad path")
    cover_root = COVER_DIR.resolve()
    if not p.is_relative_to(cover_root):
        raise HTTPException(403, "outside cover dir")
    if not p.is_file():
        raise HTTPException(404, "not found")
    from fastapi.responses import FileResponse
    return FileResponse(p)
