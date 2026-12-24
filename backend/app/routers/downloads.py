"""Downloads: aria2 bridge + per-download routing (direct/VPN).

Web and Telegram share this queue. aria2 runs locally; its secret never leaves
the server. v1.2 adds route metadata, duplicate prevention, priority, per-download
speed limits, retry and route changes.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import config, security
from ..adapters import files as files_adapter
from ..audit import audit_action
from ..db import SessionLocal
from ..telegram.models import DownloadMeta
from ..telegram.service import default_download_route
from ..telegram.vpnproxy import vpn_proxy

router = APIRouter(prefix="/api/downloads", dependencies=[Depends(security.current_user)])


def _rpc(method: str, params: list | None = None, timeout: float = 12):
    if not config.ARIA2_SECRET:
        raise HTTPException(503, "aria2 is not configured (no NEXUS_ARIA2_SECRET)")
    payload = json.dumps({"jsonrpc": "2.0", "id": "nexus", "method": method,
                         "params": [f"token:{config.ARIA2_SECRET}", *(params or [])]}).encode()
    req = urllib.request.Request(config.ARIA2_RPC, data=payload,
                               headers={"Content-Type": "application/json"})
    raw = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
    except (urllib.error.URLError, OSError) as e:
        raise HTTPException(503, f"Download engine not reachable: {e}") from e
    try:
        body = json.loads(raw or "{}")
    except ValueError:
        raise HTTPException(502, f"Download engine sent an unexpected answer: {raw[:120]}")
    if body.get("error"):
        raise HTTPException(400, f"Download engine: {body['error'].get('message', 'error')}")
    return body.get("result")


def _safe_dir(path: str) -> str:
    try:
        rp = files_adapter._resolve(path)
    except HTTPException:
        raise HTTPException(403, "Folder outside the allowed roots")
    if not os.path.isdir(rp):
        raise HTTPException(400, "Folder does not exist - create it in Files first")
    return rp


def _add_opts(target: str, via_vpn: bool = False) -> dict:
    """aria2 per-download options. VPN pins this file to the local xray proxy."""
    opts: dict = {"dir": target}
    if via_vpn:
        if not config.DOWNLOAD_PROXY_URL:
            raise HTTPException(503, "VPN proxy is not configured (NEXUS_DOWNLOAD_PROXY_URL)")
        opts["all-proxy"] = config.DOWNLOAD_PROXY_URL
    return opts


def _name(item: dict) -> str:
    files = item.get("files") or []
    if files:
        p = (files[0].get("path") or "").rstrip("/")
        if p:
            return os.path.basename(p)
    bt = (item.get("bittorrent") or {}).get("info") or {}
    return bt.get("name") or item.get("gid", "?")


def _item_url(item: dict) -> str:
    for f in item.get("files") or []:
        for u in f.get("uris") or []:
            if u.get("uri"):
                return u["uri"]
    return ""


def _resolve_route(route: str) -> str:
    route = (route or "default").lower()
    return route if route in ("direct", "vpn") else default_download_route()


def _add_uri(url: str, target_dir: str, route: str, added_by: str,
             title: str = "") -> str:
    options = {"dir": target_dir, "continue": "true",
               "allow-overwrite": "false", "auto-file-renaming": "true"}
    proxy_url = ""
    if route == "vpn":
        proxy_url = vpn_proxy.ensure()
        options["all-proxy"] = proxy_url
    gid = _rpc("aria2.addUri", [[url], options])
    meta = {
        "url": url,
        "title": (title or os.path.basename(
            urllib.parse.urlparse(url).path or ""))[:256],
        "route": route, "requested_route": route,
        "added_by": added_by[:64], "dir": target_dir,
        "proxy_url": proxy_url[:128],
    }
    with SessionLocal() as db:
        # aria2 gids are unique per daemon run; be idempotent anyway so a
        # reused gid can never break the request.
        row = db.scalar(select(DownloadMeta).where(DownloadMeta.gid == gid))
        if row is None:
            db.add(DownloadMeta(gid=gid, **meta))
        else:
            for k, v in meta.items():
                setattr(row, k, v)
        db.commit()
    return gid


def _find_duplicate(url: str) -> str | None:
    try:
        items = [*( _rpc("aria2.tellActive") or []),
                 *( _rpc("aria2.tellWaiting", [0, 200]) or [])]
    except HTTPException:
        return None
    for item in items:
        if _item_url(item) == url:
            return item.get("gid")
    with SessionLocal() as db:
        row = db.scalar(select(DownloadMeta).where(
            DownloadMeta.url == url).order_by(DownloadMeta.id.desc()))
        if row is not None:
            try:
                st = _rpc("aria2.tellStatus", [row.gid, ["status"]]) or {}
                if (st.get("status") or "") in ("active", "waiting", "paused"):
                    return row.gid
            except HTTPException:
                return None
    return None


def _meta(gid: str) -> DownloadMeta | None:
    with SessionLocal() as db:
        return db.scalar(select(DownloadMeta).where(DownloadMeta.gid == gid))


def _shape(item: dict, fallback: str, meta: DownloadMeta | None = None) -> dict:
    files = item.get("files") or []
    path = (files[0].get("path") or "") if files else ""
    total = int(item.get("totalLength") or 0)
    done = int(item.get("completedLength") or 0)
    speed = int(item.get("downloadSpeed") or 0)
    eta = int((total - done) / speed) if speed > 0 and total > done else None
    route = meta.route if meta else "direct"
    actual = route
    if route == "vpn":
        try:
            opts = _rpc("aria2.getOption", [item.get("gid")]) or {}
            actual = "vpn" if opts.get("all-proxy") else "direct"
            if actual == "vpn" and not vpn_proxy.healthy():
                actual = "vpn_unavailable"
        except HTTPException:
            actual = "unknown"
    return {"gid": item.get("gid"), "status": item.get("status") or fallback,
            "name": _name(item), "path": path, "dir": item.get("dir") or "",
            "size": total, "done": done,
            "percent": round(done * 100.0 / total, 1) if total else 0.0,
            "speed": speed, "eta_s": eta,
            "connections": int(item.get("connections") or 0),
            "error": (item.get("errorMessage") or "").strip() or None,
            "error_code": item.get("errorCode"), "url": _item_url(item),
            "route": route,
            "requested_route": meta.requested_route if meta else route,
            "actual_route": actual,
            "route_status": ("unavailable" if actual == "vpn_unavailable" else
                             "active" if actual in ("direct", "vpn") else "unknown"),
            "title": meta.title if meta else "",
            "added_by": meta.added_by if meta else "",
            "created_at": meta.created_at.isoformat() if meta and meta.created_at else None}


def _queue() -> list[dict]:
    metas = {}
    with SessionLocal() as db:
        for row in db.scalars(select(DownloadMeta)).all():
            metas[row.gid] = row
    out = []
    for it in (_rpc("aria2.tellActive") or []):
        out.append(_shape(it, "active", metas.get(it.get("gid"))))
    for it in (_rpc("aria2.tellWaiting", [0, 200]) or []):
        out.append(_shape(it, "waiting", metas.get(it.get("gid"))))
    for it in (_rpc("aria2.tellStopped", [0, 50]) or []):
        out.append(_shape(it, "stopped", metas.get(it.get("gid"))))
    return out


@router.get("")
def downloads_list():
    stat = _rpc("aria2.getGlobalStat") or {}
    opt = _rpc("aria2.getGlobalOption") or {}
    dirs = [config.ARIA2_DIR, *[r.rstrip("/") for r in config.FILE_ROOTS]]
    try:
        media = "/home/alireza/media"
        for d in sorted(os.listdir(media))[:12]:
            full = os.path.join(media, d)
            if os.path.isdir(full):
                dirs.append(full)
    except OSError:
        pass
    return {"engine": {"version": (_rpc("aria2.getVersion") or {}).get("version"),
                       "rpc": config.ARIA2_RPC, "dir": config.ARIA2_DIR,
                       "limit": int(opt.get("max-overall-download-limit") or 0),
                       "vpn_proxy": config.DOWNLOAD_PROXY_URL,
                       "vpn_available": bool(config.DOWNLOAD_PROXY_URL)},
            "stats": {"speed": int(stat.get("downloadSpeed") or 0),
                      "active": int(stat.get("numActive") or 0),
                      "waiting": int(stat.get("numWaiting") or 0),
                      "stopped": int(stat.get("numStopped") or 0)},
            "dirs": sorted(set(dirs)), "items": _queue(),
            "default_route": default_download_route(), "vpn": vpn_proxy.status()}


class AddIn(BaseModel):
    urls: str = Field(min_length=1, max_length=20000)
    dir: str | None = Field(default=None, max_length=4096)
    route: str = Field(default="default", pattern="^(direct|vpn|default)$")
    # Convenience boolean kept for the Downloads page introduced on 1.1:
    # via_vpn=true with no explicit route pins this download to the VPN.
    via_vpn: bool = False
    title: str | None = Field(default=None, max_length=256)
    added_by: str | None = Field(default=None, max_length=64)


def _uris(text: str) -> list[str]:
    uris = [u.strip() for u in text.replace("\r", "\n").split("\n") if u.strip()]
    for u in uris:
        if not (u.startswith("http://") or u.startswith("https://")
                or u.startswith("ftp://")):
            raise HTTPException(400, f"Not a download link: {u[:80]}")
        if len(u) > 4000:
            raise HTTPException(400, "Link is too long")
    return uris[:20]


def _resolve_request_route(body: AddIn) -> str:
    """Merge the explicit route selector and the legacy via_vpn flag."""
    if body.route in ("direct", "vpn"):
        return body.route
    return "vpn" if body.via_vpn else default_download_route()


@router.post("")
def downloads_add(body: AddIn, request: Request):
    security.require_same_origin(request)
    uris = _uris(body.urls)
    target = _safe_dir(body.dir or config.ARIA2_DIR)
    route = _resolve_request_route(body)
    if route == "vpn":
        vpn_proxy.ensure()
    gids, duplicates = [], []
    for u in uris:
        existing = _find_duplicate(u)
        if existing:
            duplicates.append({"url": u, "gid": existing})
            continue
        gids.append(_add_uri(u, target, route,
                            f"web:{getattr(request.state, 'username', '')}",
                            body.title or ""))
    audit_action(request, "downloads.add", target=target[:256],
                 detail=f"{len(gids)} url(s) route={route} via_vpn={body.via_vpn} duplicates={len(duplicates)}")
    return {"ok": True, "gids": gids, "dir": target, "route": route,
            "duplicates": duplicates}


@router.post("/add-one")
def downloads_add_one(body: AddIn, request: Request):
    security.require_same_origin(request)
    url = body.urls.strip()
    target = _safe_dir(body.dir or config.ARIA2_DIR)
    route = _resolve_request_route(body)
    if _find_duplicate(url):
        raise HTTPException(409, "This link is already in the queue")
    gid = _add_uri(url, target, route, body.added_by or "web", body.title or "")
    audit_action(request, "downloads.add", target=target[:256], detail=f"route={route}")
    return {"ok": True, "gid": gid, "dir": target, "route": route}


class GidIn(BaseModel):
    gid: str = Field(min_length=1, max_length=64)


@router.post("/pause")
def downloads_pause(body: GidIn, request: Request):
    security.require_same_origin(request)
    try:
        _rpc("aria2.pause", [body.gid])
    except HTTPException:
        _rpc("aria2.forcePause", [body.gid])
    audit_action(request, "downloads.pause", target=body.gid)
    return {"ok": True}


@router.post("/resume")
def downloads_resume(body: GidIn, request: Request):
    security.require_same_origin(request)
    _rpc("aria2.unpause", [body.gid])
    audit_action(request, "downloads.resume", target=body.gid)
    return {"ok": True}


@router.post("/remove")
def downloads_remove(body: GidIn, request: Request):
    security.require_same_origin(request)
    st = _rpc("aria2.tellStatus", [body.gid, ["status"]]) or {}
    if (st.get("status") or "") in ("active", "waiting", "paused"):
        _rpc("aria2.forceRemove", [body.gid])
    try:
        _rpc("aria2.removeDownloadResult", [body.gid])
    except HTTPException:
        pass
    with SessionLocal() as db:
        row = db.scalar(select(DownloadMeta).where(DownloadMeta.gid == body.gid))
        if row is not None:
            db.delete(row)
            db.commit()
    audit_action(request, "downloads.remove", target=body.gid)
    return {"ok": True}


@router.post("/clear")
def downloads_clear(request: Request):
    security.require_same_origin(request)
    _rpc("aria2.purgeDownloadResult")
    with SessionLocal() as db:
        for row in db.scalars(select(DownloadMeta)).all():
            try:
                st = _rpc("aria2.tellStatus", [row.gid, ["status"]]) or {}
                if (st.get("status") or "") in ("complete", "error", "removed"):
                    db.delete(row)
            except HTTPException:
                db.delete(row)
        db.commit()
    audit_action(request, "downloads.clear")
    return {"ok": True}


@router.post("/pause-all")
def downloads_pause_all(request: Request):
    security.require_same_origin(request)
    _rpc("aria2.pauseAll")
    audit_action(request, "downloads.pause_all")
    return {"ok": True}


@router.post("/resume-all")
def downloads_resume_all(request: Request):
    security.require_same_origin(request)
    _rpc("aria2.unpauseAll")
    audit_action(request, "downloads.resume_all")
    return {"ok": True}


class LimitIn(BaseModel):
    limit: int = Field(ge=0, le=1000000000)


@router.post("/limit")
def downloads_limit(body: LimitIn, request: Request):
    security.require_same_origin(request)
    _rpc("aria2.changeGlobalOption", [{"max-overall-download-limit": str(body.limit)}])
    audit_action(request, "downloads.limit", detail=str(body.limit))
    return {"ok": True, "limit": body.limit}


class SpeedIn(BaseModel):
    gid: str = Field(min_length=1, max_length=64)
    limit: int = Field(ge=0, le=1000000000)


@router.post("/speed")
def downloads_speed(body: SpeedIn, request: Request):
    security.require_same_origin(request)
    _rpc("aria2.changeOption", [body.gid, {"max-download-limit": str(body.limit)}])
    audit_action(request, "downloads.speed", target=body.gid, detail=str(body.limit))
    return {"ok": True, "limit": body.limit}


class PriorityIn(BaseModel):
    gid: str = Field(min_length=1, max_length=64)
    direction: str = Field(pattern="^(top|up|down|bottom)$")


@router.post("/priority")
def downloads_priority(body: PriorityIn, request: Request):
    security.require_same_origin(request)
    how, pos = {"top": ("POS_SET", 0), "bottom": ("POS_END", 0),
                "up": ("POS_CUR", -1), "down": ("POS_CUR", 1)}[body.direction]
    _rpc("aria2.changePosition", [body.gid, pos, how])
    audit_action(request, "downloads.priority", target=body.gid, detail=body.direction)
    return {"ok": True}


class RetryIn(BaseModel):
    gid: str = Field(min_length=1, max_length=64)
    route: str | None = Field(default=None, pattern="^(direct|vpn|default)?$")


@router.post("/retry")
def downloads_retry(body: RetryIn, request: Request):
    security.require_same_origin(request)
    meta = _meta(body.gid)
    if meta is None:
        raise HTTPException(404, "Download metadata not found")
    st = _rpc("aria2.tellStatus", [body.gid, ["status"]]) or {}
    if (st.get("status") or "") in ("active", "waiting"):
        raise HTTPException(409, "Download is still active — pause it first")
    route = _resolve_route(body.route or meta.route)
    gid = _add_uri(meta.url, meta.dir or config.ARIA2_DIR, route,
                   meta.added_by, meta.title)
    # The re-added download must not linger next to its paused/error/stopped
    # predecessor: drop the old daemon entry and its result row.
    for cleanup in ("aria2.remove", "aria2.removeDownloadResult"):
        try:
            _rpc(cleanup, [body.gid])
        except HTTPException:
            pass
    with SessionLocal() as db:
        old = db.scalar(select(DownloadMeta).where(DownloadMeta.gid == body.gid))
        if old is not None:
            db.delete(old)
        db.commit()
    audit_action(request, "downloads.retry", target=body.gid, detail=f"new={gid}")
    return {"ok": True, "gid": gid, "route": route}


class RouteIn(BaseModel):
    gid: str = Field(min_length=1, max_length=64)
    route: str = Field(pattern="^(direct|vpn)$")


@router.post("/route")
def downloads_route(body: RouteIn, request: Request):
    """aria2 cannot change a GID's proxy, so a stopped download is re-queued."""
    security.require_same_origin(request)
    meta = _meta(body.gid)
    if meta is None:
        raise HTTPException(404, "Download metadata not found")
    st = _rpc("aria2.tellStatus", [body.gid, ["status"]]) or {}
    if (st.get("status") or "") == "active":
        raise HTTPException(409, "Pause the download before changing its route")
    if body.route == "vpn":
        vpn_proxy.ensure()
    try:
        _rpc("aria2.remove", [body.gid])
    except HTTPException:
        pass
    try:
        _rpc("aria2.removeDownloadResult", [body.gid])
    except HTTPException:
        pass
    gid = _add_uri(meta.url, meta.dir or config.ARIA2_DIR, body.route,
                   meta.added_by, meta.title)
    with SessionLocal() as db:
        old = db.scalar(select(DownloadMeta).where(DownloadMeta.gid == body.gid))
        if old is not None:
            db.delete(old)
        db.commit()
    audit_action(request, "downloads.route", target=body.gid,
                 detail=f"{body.route} new_gid={gid}")
    return {"ok": True, "gid": gid, "route": body.route,
            "note": "aria2 issued a new GID"}
