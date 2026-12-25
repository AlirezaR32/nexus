"""Downloads: aria2 bridge + per-download routing (direct/VPN).

Web and Telegram share this queue. aria2 runs locally; its secret never leaves
the server. v1.2 adds route metadata, duplicate prevention, priority, per-download
speed limits, retry and route changes. v1.4 adds a permanent download history:
terminal-state downloads are harvested once into download_history and survive
daemon restarts, purges and 'Clear finished'.
"""
from __future__ import annotations

import csv
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import config, security
from ..adapters import files as files_adapter
from ..audit import audit_action
from ..db import SessionLocal
from ..telegram.models import DownloadHistory, DownloadMeta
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


def _harvest_history() -> int:
    """Copy terminal-state downloads into the permanent history (once per gid).

    Called from the polled queue endpoint and the history endpoint, so history
    builds no matter which page is open. aria2 reports stopped results until a
    purge/restart; everything we see here is recorded, everything we recorded
    once is skipped by the unique gid constraint.
    """
    try:
        stopped = _rpc("aria2.tellStopped", [0, 400]) or []
    except HTTPException:
        return 0
    recorded = 0
    for item in stopped:
        gid = (item.get("gid") or "")[:64]
        status = item.get("status") or ""
        if not gid or status not in ("complete", "error", "removed"):
            continue
        try:
            with SessionLocal() as db:
                if db.scalar(select(DownloadHistory.id).where(
                        DownloadHistory.gid == gid)) is not None:
                    continue
                meta = db.scalar(select(DownloadMeta).where(
                    DownloadMeta.gid == gid))
                flist = item.get("files") or []
                fpath = (flist[0].get("path") or "") if flist else ""
                db.add(DownloadHistory(
                    gid=gid,
                    url=_item_url(item) or (meta.url if meta else ""),
                    name=_name(item)[:512],
                    dir=item.get("dir") or (meta.dir if meta else ""),
                    path=fpath,
                    size=int(item.get("totalLength") or 0),
                    downloaded=int(item.get("completedLength") or 0),
                    status=status,
                    error=(item.get("errorMessage") or "").strip()[:2000],
                    error_code=str(item.get("errorCode") or "")[:16],
                    route=meta.route if meta else "direct",
                    added_by=(meta.added_by if meta else "web")[:64],
                    title=(meta.title if meta else "")[:256],
                    started_at=meta.created_at if meta else None,
                ))
                db.commit()
                recorded += 1
        except Exception:
            # History must never break the queue: skip this gid, it will be
            # retried on the next poll while aria2 still reports the result.
            continue
    return recorded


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
    _harvest_history()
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


# ---------- permanent download history (v1.4) ----------

def _hist_row(r: DownloadHistory) -> dict:
    return {"id": r.id, "gid": r.gid, "url": r.url, "name": r.name or r.title
            or (os.path.basename(r.url) if r.url else r.gid),
            "title": r.title, "dir": r.dir, "path": r.path,
            "size": r.size, "downloaded": r.downloaded, "status": r.status,
            "error": r.error, "error_code": r.error_code, "route": r.route,
            "added_by": r.added_by,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}


HIST_STATUSES = ("complete", "error", "removed")


@router.get("/history")
def downloads_history(q: str = "", status: str = "",
                      limit: int = 200, offset: int = 0):
    """Searchable, paged permanent history + aggregate stats."""
    _harvest_history()
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    with SessionLocal() as db:
        stmt = select(DownloadHistory)
        count_stmt = select(func.count(DownloadHistory.id))
        if status in HIST_STATUSES:
            stmt = stmt.where(DownloadHistory.status == status)
            count_stmt = count_stmt.where(DownloadHistory.status == status)
        if q.strip():
            like = f"%{q.strip()[:120]}%"
            cond = or_(DownloadHistory.name.ilike(like),
                       DownloadHistory.title.ilike(like),
                       DownloadHistory.url.ilike(like),
                       DownloadHistory.dir.ilike(like))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)
        total = db.scalar(count_stmt) or 0
        rows = db.scalars(stmt.order_by(DownloadHistory.finished_at.desc())
                          .offset(offset).limit(limit)).all()
        stat_rows = db.execute(
            select(DownloadHistory.status,
                   func.count(DownloadHistory.id),
                   func.coalesce(func.sum(DownloadHistory.downloaded), 0))
            .group_by(DownloadHistory.status)).all()
    by_status = {s: {"count": c, "bytes": int(b)} for s, c, b in stat_rows}
    return {"items": [_hist_row(r) for r in rows], "total": total,
            "limit": limit, "offset": offset,
            "stats": {"all": sum(v["count"] for v in by_status.values()),
                      "bytes": sum(v["bytes"] for v in by_status.values()),
                      "by_status": by_status}}


class HistIdIn(BaseModel):
    id: int = Field(ge=1, le=10**9)


@router.post("/history/delete")
def history_delete(body: HistIdIn, request: Request):
    security.require_same_origin(request)
    with SessionLocal() as db:
        row = db.scalar(select(DownloadHistory).where(DownloadHistory.id == body.id))
        if row is None:
            raise HTTPException(404, "History entry not found")
        gid = row.gid
        db.delete(row)
        db.commit()
    # drop the daemon result too, or the next poll would re-harvest the entry
    try:
        _rpc("aria2.removeDownloadResult", [gid])
    except HTTPException:
        pass
    audit_action(request, "downloads.history_delete", target=str(body.id))
    return {"ok": True}


@router.post("/history/clear")
def history_clear(request: Request):
    security.require_same_origin(request)
    # purge daemon results first so harvest cannot resurrect the rows
    try:
        _rpc("aria2.purgeDownloadResult")
    except HTTPException:
        pass
    with SessionLocal() as db:
        n = db.query(DownloadHistory).delete()
        db.commit()
    audit_action(request, "downloads.history_clear", detail=f"{n} rows")
    return {"ok": True, "deleted": n}


class HistRetryIn(BaseModel):
    id: int = Field(ge=1, le=10**9)
    route: str | None = Field(default=None, pattern="^(direct|vpn|default)?$")


@router.post("/history/retry")
def history_retry(body: HistRetryIn, request: Request):
    """Re-download a finished item from history using its stored url/dir/route."""
    security.require_same_origin(request)
    with SessionLocal() as db:
        row = db.scalar(select(DownloadHistory).where(DownloadHistory.id == body.id))
        if row is None:
            raise HTTPException(404, "History entry not found")
        if not row.url:
            raise HTTPException(400, "This entry has no source link stored "
                                     "(bit-torrent or link-less entry)")
        url, target_dir, base_route = row.url, row.dir, row.route
        added_by, title = row.added_by, row.title
    dup = _find_duplicate(url)
    if dup:
        raise HTTPException(409, "This link is already in the queue")
    route = _resolve_route(body.route or base_route)
    if route == "vpn":
        vpn_proxy.ensure()
    gid = _add_uri(url, target_dir or config.ARIA2_DIR, route,
                   added_by or "web:history", title or "")
    audit_action(request, "downloads.history_retry", target=str(body.id),
                 detail=f"new={gid} route={route}")
    return {"ok": True, "gid": gid, "route": route}


@router.get("/history/export")
def history_export(q: str = "", status: str = ""):
    """CSV export of the (optionally filtered) download history."""
    _harvest_history()
    with SessionLocal() as db:
        stmt = select(DownloadHistory)
        if status in HIST_STATUSES:
            stmt = stmt.where(DownloadHistory.status == status)
        if q.strip():
            like = f"%{q.strip()[:120]}%"
            stmt = stmt.where(or_(DownloadHistory.name.ilike(like),
                                  DownloadHistory.title.ilike(like),
                                  DownloadHistory.url.ilike(like),
                                  DownloadHistory.dir.ilike(like)))
        rows = db.scalars(stmt.order_by(DownloadHistory.finished_at.desc())
                          .limit(20000)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["finished_at", "status", "name", "size_bytes", "downloaded_bytes",
                "route", "added_by", "dir", "url", "error", "gid"])
    for r in rows:
        w.writerow([r.finished_at.isoformat() if r.finished_at else "",
                    r.status, r.name or r.title, r.size, r.downloaded,
                    r.route, r.added_by, r.dir, r.url, r.error, r.gid])
    stamp = ""
    try:
        from ..db import now as _now
        stamp = _now().strftime("%Y%m%d-%H%M%S")
    except Exception:
        stamp = "export"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="nexus-download-history-{stamp}.csv"'})
