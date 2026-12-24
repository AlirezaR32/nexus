"""Downloads: aria2 JSON-RPC bridge for the NEXUS Downloads page.

aria2 runs as a local service on 127.0.0.1:6800 with a secret token. The token
never leaves the server: the browser talks to NEXUS, NEXUS talks to aria2.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import config, security
from ..adapters import files as files_adapter
from ..audit import audit_action

router = APIRouter(prefix="/api/downloads", dependencies=[Depends(security.current_user)])


def _rpc(method: str, params: list | None = None, timeout: float = 12):
    if not config.ARIA2_SECRET:
        raise HTTPException(503, "aria2 is not configured (no NEXUS_ARIA2_SECRET)")
    payload = json.dumps({
        "jsonrpc": "2.0", "id": "nexus", "method": method,
        "params": [f"token:{config.ARIA2_SECRET}", *(params or [])],
    }).encode()
    req = urllib.request.Request(config.ARIA2_RPC, data=payload,
                                 headers={"Content-Type": "application/json"})
    raw = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        # aria2 answers 400 with a JSON error body - keep its own message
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
    """Only folders inside the file-manager roots, and they must exist."""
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
    if bt.get("name"):
        return bt["name"]
    return item.get("gid", "?")


def _shape(item: dict, fallback: str) -> dict:
    files = item.get("files") or []
    path = (files[0].get("path") or "") if files else ""
    total = int(item.get("totalLength") or 0)
    done = int(item.get("completedLength") or 0)
    speed = int(item.get("downloadSpeed") or 0)
    eta = int((total - done) / speed) if speed > 0 and total > done else None
    return {
        "gid": item.get("gid"),
        "status": item.get("status") or fallback,
        "name": _name(item),
        "path": path,
        "dir": item.get("dir") or "",
        "size": total,
        "done": done,
        "percent": round(done * 100.0 / total, 1) if total else 0.0,
        "speed": speed,
        "eta_s": eta,
        "connections": int(item.get("connections") or 0),
        "error": (item.get("errorMessage") or "").strip() or None,
        "error_code": item.get("errorCode"),
    }


def _queue() -> list[dict]:
    out: list[dict] = []
    for it in (_rpc("aria2.tellActive") or []):
        out.append(_shape(it, "active"))
    for it in (_rpc("aria2.tellWaiting", [0, 200]) or []):
        out.append(_shape(it, "waiting"))
    for it in (_rpc("aria2.tellStopped", [0, 50]) or []):
        out.append(_shape(it, "stopped"))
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
    return {
        "engine": {
            "version": (_rpc("aria2.getVersion") or {}).get("version"),
            "rpc": config.ARIA2_RPC,
            "dir": config.ARIA2_DIR,
            "limit": int(opt.get("max-overall-download-limit") or 0),
            "vpn_proxy": config.DOWNLOAD_PROXY_URL,
            "vpn_available": bool(config.DOWNLOAD_PROXY_URL),
        },
        "stats": {
            "speed": int(stat.get("downloadSpeed") or 0),
            "active": int(stat.get("numActive") or 0),
            "waiting": int(stat.get("numWaiting") or 0),
            "stopped": int(stat.get("numStopped") or 0),
        },
        "dirs": sorted(set(dirs)),
        "items": _queue(),
    }


class AddIn(BaseModel):
    urls: str = Field(min_length=1, max_length=20000)
    dir: str | None = Field(default=None, max_length=4096)
    via_vpn: bool = False


def _uris(text: str) -> list[str]:
    uris = [u.strip() for u in text.replace("\r", "\n").split("\n") if u.strip()]
    for u in uris:
        if not (u.startswith("http://") or u.startswith("https://")
                or u.startswith("ftp://")):
            raise HTTPException(400, f"Not a download link: {u[:80]}")
        if len(u) > 4000:
            raise HTTPException(400, "Link is too long")
    return uris[:20]


@router.post("")
def downloads_add(body: AddIn, request: Request):
    security.require_same_origin(request)
    uris = _uris(body.urls)
    target = _safe_dir(body.dir or config.ARIA2_DIR)
    opts = _add_opts(target, body.via_vpn)
    gids = [_rpc("aria2.addUri", [[u], opts]) for u in uris]
    audit_action(request, "downloads.add", target=target[:256],
                 detail=f"{len(gids)} url(s) via_vpn={body.via_vpn}")
    return {"ok": True, "gids": gids, "dir": target}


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
    """Stop the download and drop it from the list. A partial file stays."""
    security.require_same_origin(request)
    st = _rpc("aria2.tellStatus", [body.gid, ["status"]]) or {}
    if (st.get("status") or "") in ("active", "waiting", "paused"):
        _rpc("aria2.forceRemove", [body.gid])
    try:
        _rpc("aria2.removeDownloadResult", [body.gid])
    except HTTPException:
        pass
    audit_action(request, "downloads.remove", target=body.gid)
    return {"ok": True}


@router.post("/clear")
def downloads_clear(request: Request):
    """Remove every finished/failed/stopped entry from the list."""
    security.require_same_origin(request)
    _rpc("aria2.purgeDownloadResult")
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
