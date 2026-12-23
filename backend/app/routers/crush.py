"""Crush control surface — status, snapshot refresh, session statistics.

Read-only by construction: Crush's SQLite file is never opened in place. The
root helper takes a consistent `.backup` copy and this module reads only that
copy. Control actions are limited to what is safe: refreshing the snapshot and
launching `crush` in the audited terminal as its owning user.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import psutil
from fastapi import APIRouter, Depends, HTTPException, Request

from .. import config, rbac
from ..adapters import crush as crush_db
from ..audit import audit_action

router = APIRouter(prefix="/api/crush", dependencies=[Depends(rbac.viewer)])

_ver = {"at": 0.0, "value": None, "error": None}


def _binary() -> dict:
    path = shutil.which(config.CRUSH_BIN) or str(
        config.CRUSH_HOME / ".local" / "bin" / config.CRUSH_BIN)
    return {"path": path, "present": os.path.exists(path) or bool(shutil.which(config.CRUSH_BIN))}


def _version() -> dict:
    """`crush --version`, cached for 5 minutes (spawning a Go binary is not free
    on this CPU, and the answer cannot change without a package change)."""
    if _ver["value"] and time.time() - _ver["at"] < 300:
        return {"version": _ver["value"], "error": _ver["error"]}
    exe = shutil.which(config.CRUSH_BIN) or str(
        config.CRUSH_HOME / ".local" / "bin" / config.CRUSH_BIN)
    try:
        p = subprocess.run([exe, "--version"], capture_output=True, text=True,
                           timeout=8, cwd="/",
                           env={"PATH": "/usr/local/bin:/usr/bin:/bin",
                                "HOME": str(config.CRUSH_HOME)})
        out = (p.stdout or p.stderr or "").strip().splitlines()
        _ver.update(at=time.time(), value=(out[0][:120] if out else None),
                    error=None if p.returncode == 0 else f"exit {p.returncode}")
    except (OSError, subprocess.TimeoutExpired) as e:
        _ver.update(at=time.time(), value=None, error=str(e)[:200])
    return {"version": _ver["value"], "error": _ver["error"]}


def _processes() -> dict:
    procs = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time",
                                  "memory_info", "username"]):
        try:
            i = p.info
            name = (i.get("name") or "").lower()
            cmd0 = (i.get("cmdline") or [""])[0]
            if name.startswith("crush") or os.path.basename(cmd0) == "crush":
                mi = i.get("memory_info")
                procs.append({"pid": i["pid"], "name": i.get("name") or "",
                              "cmd": " ".join(i.get("cmdline") or [])[:200],
                              "user": i.get("username") or "",
                              "rss": mi.rss if mi else 0,
                              "uptime_s": int(time.time() - (i.get("create_time") or time.time()))})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda r: r["rss"], reverse=True)
    return {"running": bool(procs), "processes": procs,
            "rss": sum(p["rss"] for p in procs)}


def _snapshot() -> dict:
    path = crush_db.SNAP_DB
    try:
        st = path.stat()
        return {"path": str(path), "size": st.st_size, "exists": True,
                "age_s": int(time.time() - st.st_mtime),
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))}
    except OSError:
        return {"path": str(path), "size": 0, "exists": False, "age_s": None,
                "created_at": None}


def _database() -> dict:
    src = Path(config.CRUSH_STATE)
    try:
        st = src.stat()
        return {"path": str(src), "exists": True, "size": st.st_size, "readable": True,
                "modified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))}
    except PermissionError:
        # /home/<user> is 0700: the service user cannot stat it. The helper can,
        # which is all the snapshot needs. Say so instead of claiming it's missing.
        return {"path": str(src), "exists": None, "readable": False, "size": 0,
                "modified_at": None,
                "note": "owned by the crush user (0700 home) — read through the privileged snapshot"}
    except OSError:
        return {"path": str(src), "exists": False, "readable": False, "size": 0,
                "modified_at": None}


def _status() -> dict:
    binp = _binary()
    return {
        "available": True,
        "user": config.CRUSH_USER,
        "binary": {**binp, **_version()},
        "database": _database(),
        "snapshot": _snapshot(),
        "process": _processes(),
        "stats": crush_db.stats(),
        "models": crush_db.configured_models(),
        "read_only": True,
        "note": ("NEXUS reads a point-in-time copy of Crush's database. "
                 "Crush writes are done by Crush itself or through its own CLI — "
                 "the panel never modifies crush.db."),
    }


@router.get("/status")
def status():
    return _status()


@router.post("/refresh")
def refresh(request: Request, user=Depends(rbac.operator)):
    """Take a fresh `.backup` snapshot now (safe while Crush is running)."""
    r = crush_db.available()
    audit_action(request, "crush.snapshot", target="crush-snapshot.db",
                 detail=(r.get("via") or "refresh"),
                 result="ok" if r.get("ok") else "error")
    if not r.get("ok"):
        raise HTTPException(502, r.get("error") or "snapshot failed")
    return {"ok": True, "status": _status()}


@router.get("/sessions")
def sessions(limit: int = 50):
    return crush_db.sessions(max(1, min(500, limit)))
