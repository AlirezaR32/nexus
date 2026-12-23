"""Administration API — users/roles, backups, network posture, settings."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import config, rbac, security
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import Setting, User

router = APIRouter(prefix="/api/admin", dependencies=[Depends(rbac.admin)])


# ------------------------------------------------------------------ users ----
@router.get("/users")
def users():
    with SessionLocal() as db:
        rows = db.scalars(select(User).order_by(User.id)).all()
        return {"users": [{"id": u.id, "username": u.username,
                           "role": getattr(u, "role", "admin"), "active": bool(u.active),
                           "created_at": u.created_at.isoformat(),
                           "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}
                          for u in rows]}


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=200)
    role: str = Field(default="viewer", pattern="^(admin|operator|viewer)$")


@router.post("/users")
def create_user(body: UserIn, request: Request):
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == body.username)):
            raise HTTPException(409, "username exists")
        db.add(User(username=body.username, pw_hash=security.hash_password(body.password),
                    role=body.role))
        db.commit()
    audit_action(request, "user.create", target=body.username, detail=f"role={body.role}")
    return {"ok": True}


class UserPatch(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|operator|viewer)$")
    active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, request: Request, me=Depends(rbac.admin)):
    with SessionLocal() as db:
        u = db.get(User, uid)
        if u is None:
            raise HTTPException(404, "user not found")
        if u.id == me.id and body.active is False:
            raise HTTPException(400, "you cannot disable your own account")
        if body.role:
            u.role = body.role
        if body.active is not None:
            u.active = body.active
        if body.password:
            u.pw_hash = security.hash_password(body.password)
        db.commit()
        if body.active is False or body.password:
            security.revoke_all(uid)
        env_synced = None
        if body.password and u.username == "admin":
            from .. import helper
            r = helper.set_env_admin_password(body.password)
            env_synced = r.ok
    audit_action(request, "user.update", target=str(uid),
                 detail=json.dumps({k: v for k, v in body.model_dump().items() if k != "password" and v is not None}))
    return {"ok": True, "env_synced": env_synced}


@router.delete("/users/{uid}")
def delete_user(uid: int, request: Request, me=Depends(rbac.admin)):
    if uid == me.id:
        raise HTTPException(400, "you cannot delete your own account")
    with SessionLocal() as db:
        u = db.get(User, uid)
        if u is None:
            raise HTTPException(404, "user not found")
        name = u.username
        db.delete(u)
        db.commit()
    security.revoke_all(uid)
    audit_action(request, "user.delete", target=name)
    return {"ok": True}


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=8, max_length=200)


@router.post("/password")
def change_own(body: PasswordIn, request: Request, me=Depends(rbac.admin)):
    if not security.verify_password(body.current, me.pw_hash):
        raise HTTPException(400, "current password is incorrect")
    with SessionLocal() as db:
        u = db.get(User, me.id)
        u.pw_hash = security.hash_password(body.new)
        db.commit()
    # keep /etc/nexus/nexus.env in sync: the env value is re-applied at startup
    from .. import helper
    env = helper.set_env_admin_password(body.new)
    audit_action(request, "user.password", target=me.username,
                 detail="env synced" if env.ok else "env sync failed (DB is authoritative until fixed)")
    return {"ok": True, "env_synced": env.ok}


# ---------------------------------------------------------------- backups ----
def _backup_dir() -> Path:
    d = config.BACKUP_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.get("/backups")
def backups():
    d = _backup_dir()
    items = []
    for p in sorted(d.glob("nexus-backup-*.tar.gz"), reverse=True)[:50]:
        st = p.stat()
        items.append({"name": p.name, "size": st.st_size,
                      "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                  time.gmtime(st.st_mtime))})
    return {"backups": items, "dir": str(d),
            "db_size": config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0}


@router.post("/backups")
def create_backup(request: Request):
    """Consistent SQLite backup + settings, then tar. Never touches user media."""
    d = _backup_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tmp = d / f"tmp-{stamp}"
    tmp.mkdir(parents=True, exist_ok=True)
    dst_db = tmp / "nexus.db"
    try:
        src = sqlite3.connect(str(config.DB_PATH))
        out = sqlite3.connect(str(dst_db))
        with out:
            src.backup(out)
        out.close()
        src.close()
    except sqlite3.Error as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise HTTPException(500, f"database backup failed: {e}") from e
    meta = {"version": config.APP_VERSION, "created_at": now().isoformat(),
            "host": os.uname().nodename if hasattr(os, "uname") else "debian"}
    (tmp / "backup.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    archive = d / f"nexus-backup-{stamp}.tar.gz"
    rc = subprocess.run(["/bin/tar", "-czf", str(archive), "-C", str(tmp), "."],
                        capture_output=True, text=True)
    shutil.rmtree(tmp, ignore_errors=True)
    if rc.returncode != 0:
        raise HTTPException(500, f"tar failed: {rc.stderr[:300]}")
    for old in sorted(d.glob("nexus-backup-*.tar.gz"))[:-10]:
        old.unlink(missing_ok=True)
    audit_action(request, "backup.create", target=archive.name,
                 detail=f"{archive.stat().st_size} bytes")
    return {"ok": True, "name": archive.name, "size": archive.stat().st_size}


@router.post("/backups/{name}/verify")
def verify_backup(name: str, request: Request):
    if "/" in name or not name.startswith("nexus-backup-"):
        raise HTTPException(400, "bad backup name")
    p = _backup_dir() / name
    if not p.exists():
        raise HTTPException(404, "backup not found")
    rc = subprocess.run(["/bin/tar", "-tzf", str(p)], capture_output=True, text=True)
    audit_action(request, "backup.verify", target=name,
                 result="ok" if rc.returncode == 0 else "error")
    return {"ok": rc.returncode == 0,
            "entries": len(rc.stdout.splitlines()),
            "error": None if rc.returncode == 0 else rc.stderr[:300]}


# ------------------------------------------------------------ system info ----
@router.get("/system")
def system_info():
    from ..adapters import network, storage, services
    from ..adapters import system as sysadapter
    fw = {"available": False, "detail": "no firewall tool detected"}
    for tool, args in (("ufw", ["status"]), ("nft", ["list", "ruleset"]),
                       ("iptables", ["-S"])):
        if shutil.which(tool):
            r = subprocess.run([tool, *args], capture_output=True, text=True, timeout=8)
            fw = {"available": r.returncode == 0, "tool": tool,
                  "detail": (r.stdout or r.stderr or "").strip()[:1500]}
            break
    jelly = services.list_services()
    jf = next((u for u in jelly.get("units", []) if u["unit"].startswith("jellyfin")), None)
    return {
        "os": sysadapter.os_info(),
        "hostname": os.uname().nodename if hasattr(os, "uname") else "",
        "kernel": sysadapter.os_info().get("kernel"),
        "allowlist": {"public": config.ALLOW_PUBLIC, "nets": config.ALLOWED_NETS},
        "protected_units": config.PROTECTED_UNITS,
        "firewall": fw,
        "jellyfin": jf,
        "tailscale": network.tailscale_status(),
        "disks": storage.disks(),
        "data_dir": str(config.DATA_DIR),
        "backup_dir": str(config.BACKUP_DIR),
        "version": config.APP_VERSION,
    }


# --------------------------------------------------------------- settings ----
@router.get("/settings")
def get_settings():
    out = {"metrics_interval_s": config.METRICS_INTERVAL_S,
           "metrics_retention_days": config.METRICS_RETENTION_DAYS}
    with SessionLocal() as db:
        for row in db.query(Setting).all():
            out[row.key] = row.value
    return out


class SettingsIn(BaseModel):
    metrics_interval_s: int | None = Field(default=None, ge=2, le=60)
    metrics_retention_days: int | None = Field(default=None, ge=1, le=90)
    notify_email: str | None = Field(default=None, max_length=120)


@router.post("/settings")
def set_settings(body: SettingsIn, request: Request):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    with SessionLocal() as db:
        for k, v in updates.items():
            row = db.get(Setting, k)
            if row is None:
                db.add(Setting(key=k, value=str(v)))
            else:
                row.value = str(v)
        db.commit()
    audit_action(request, "settings.update", target=",".join(updates))
    return get_settings()
