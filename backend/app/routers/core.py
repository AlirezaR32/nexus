"""Core routers: health, auth, overview, metrics history, settings, audit."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import config, rbac, security
from ..adapters import system
from ..audit import audit, audit_action
from ..db import SessionLocal, init_db, now
from ..models import (Agent, ApprovalRequest, AuditLog, ServiceCache, Setting,
                      SessionRecord, User)

router = APIRouter(prefix="/api")
_started = time.time()


@router.get("/health")
def health():
    return {"ok": True, "version": config.APP_VERSION, "uptime_s": int(time.time() - _started)}


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    security.require_same_origin(request)
    ip = request.client.host if request.client else ""
    if not security.ip_allowed(ip):
        raise HTTPException(403, "This network is not allowed to reach NEXUS")
    if not security.login_allowed(ip):
        audit("auth.login", user=body.username, result="denied", detail="rate limited")
        raise HTTPException(429, "Too many failed attempts — try again in 15 minutes")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == body.username))
        if user is None or not user.active or not security.verify_password(
                body.password, user.pw_hash):
            security.login_failed(ip)
            audit("auth.login", user=body.username, result="denied", detail=f"ip={ip}")
            raise HTTPException(401, "Invalid username or password")
        token = security.create_session(db, user.id, ip=ip,
                                        user_agent=request.headers.get("user-agent", ""))
        user.last_login_at = now()
        role = getattr(user, "role", "admin")
        db.commit()
    security.set_cookie(response, token)
    security.clear_login_failures(ip)
    audit("auth.login", user=user.username, detail=f"ip={ip}")
    return {"ok": True, "username": user.username, "role": role}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    security.require_same_origin(request)
    security.revoke_session(request)
    security.clear_cookie(response)
    audit_action(request, "auth.logout")
    return {"ok": True}


class PasswordIn(BaseModel):
    current: str = Field(min_length=1, max_length=256)
    new: str = Field(min_length=8, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request,
                    user: User = Depends(security.current_user)):
    """Any signed-in user may rotate their own password (the admin account also
    writes the new value into /etc/nexus/nexus.env so the two cannot diverge)."""
    security.require_same_origin(request)
    if not security.verify_password(body.current, user.pw_hash):
        raise HTTPException(400, "Current password is incorrect")
    with SessionLocal() as db:
        u = db.get(User, user.id)
        if u is None:
            raise HTTPException(404, "User not found")
        u.pw_hash = security.hash_password(body.new)
        db.commit()
    env_synced = None
    if user.username == "admin":
        from .. import helper
        env_synced = helper.set_env_admin_password(body.new).ok
    audit_action(request, "user.password", target=user.username)
    return {"ok": True, "env_synced": env_synced}


@router.get("/auth/me")
def me(request: Request, user: User = Depends(security.current_user)):
    return {"username": user.username, "role": rbac.role_of(user),
            "created_at": user.created_at.isoformat(),
            "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None}


@router.get("/overview")
def overview(user: User = Depends(security.current_user)):
    from ..adapters import network
    from ..adapters import crush as crush_db
    from ..adapters import providers as prov
    s = system.snapshot()
    with SessionLocal() as db:
        rows = db.query(ServiceCache).all()
        agents = db.query(Agent).all()
        pending = db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending").count()
        sessions = db.query(SessionRecord).count()
    running = sum(1 for r in rows if r.active == "active")
    failed = sum(1 for r in rows if r.active == "failed")
    stopped = sum(1 for r in rows if r.active == "inactive")
    unknown = max(0, len(rows) - running - failed - stopped)
    ts = network.tailscale_status()
    if ts.get("installed"):
        ts_sum = {"installed": True, "state": ts.get("state"),
                  "ip": (ts.get("self") or {}).get("ips", [None])[0],
                  "key_expiry_days": (ts.get("self") or {}).get("key_expiry_days"),
                  "peers_online": sum(1 for p in ts.get("peers", []) if p.get("online")),
                  "peers_total": len(ts.get("peers", []))}
    else:
        ts_sum = {"installed": False, "error": ts.get("error")}
    _, alerts = system.real_disks()
    for sensor in (s.get("temps") or {}).get("sensors") or []:
        crit = sensor.get("critical")
        if crit and sensor["value"] >= crit:
            alerts.append({"level": "critical", "mount": "", "percent": 0,
                           "message": f"{sensor['label']} at {sensor['value']}°C "
                                      f"(critical threshold {crit}°C)"})
    c = crush_db.stats()
    from ..adapters import resources
    usage = resources.cgroup_usage([r.unit for r in rows if r.active == "active"],
                                   scope="overview")
    service_cpu = sorted(
        ({"unit": u, "cpu": v["cpu"] or 0.0, "mem": v["mem"]} for u, v in usage.items()),
        key=lambda x: (x["cpu"], x["mem"]), reverse=True)[:6]
    try:
        me_proc = __import__("psutil").Process()
        mi = me_proc.memory_info()
        self_info = {"pid": me_proc.pid, "rss": mi.rss, "cpu": me_proc.cpu_percent(interval=None),
                     "threads": me_proc.num_threads(),
                     "uptime_s": int(time.time() - me_proc.create_time())}
    except Exception:
        self_info = None
    return {**{k: s[k] for k in ("cpu", "mem", "disks", "net", "temps", "uptime_s",
                                 "boot_iso")},
            "service_cpu": service_cpu,
            "self": self_info,
            "tailscale": ts_sum,
            "services_summary": {"running": running, "stopped": stopped,
                                 "failed": failed, "unknown": unknown,
                                 "available": bool(rows)},
            "agents": {"registered": len(agents), "pending_approvals": pending},
            "sessions": {"indexed": sessions, "crush": c.get("sessions", 0),
                         "tokens_in": c.get("tokens_in", 0),
                         "tokens_out": c.get("tokens_out", 0)},
            "providers": {"count": len(getattr(prov, "list_all", lambda: [])()),
                          "unhealthy": sum(1 for p in prov.list_all()
                                           if p["health"] not in ("ok", "unknown"))},
            "warnings": alerts,
            "os": system.os_info(),
            "version": config.APP_VERSION,
            "processes": len(__import__("psutil").pids()),
            "load": [round(x, 2) for x in system.os_getloadavg()]}


@router.get("/metrics/history")
def metrics_history(points: int = 120, user: User = Depends(security.current_user)):
    return system.history(points)


@router.get("/audit")
def audit_list(limit: int = 100, action: str = "",
               user: User = Depends(security.current_user)):
    with SessionLocal() as db:
        q = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(
            max(1, min(500, limit)))
        if action:
            q = q.filter(AuditLog.action == action)
        rows = q.all()
    return {"rows": [{"ts": r.ts.isoformat(), "user": r.user, "action": r.action,
                      "target": r.target, "detail": r.detail, "result": r.result}
                     for r in rows]}


def bootstrap_admin() -> str | None:
    """Create the admin account on first boot. Returns note for the log."""
    import os
    import secrets
    with SessionLocal() as db:
        if db.scalar(select(User)) is not None:
            return _sync_admin_password()
        password = os.environ.get("NEXUS_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        db.add(User(username="admin", pw_hash=security.hash_password(password), role="admin"))
        db.commit()
    note = ("Bootstrap admin 'admin' created with NEXUS_ADMIN_PASSWORD"
            if os.environ.get("NEXUS_ADMIN_PASSWORD")
            else f"Bootstrap admin 'admin' created with generated password: {password}")
    audit("bootstrap.admin", detail="first-run admin account created")
    return note


def _sync_admin_password() -> str | None:
    """NEXUS_ADMIN_PASSWORD is authoritative at startup. Before v1.0.1 it was only
    read when the user table was empty, so editing nexus.env silently did nothing
    (and the old hash kept winning). The UI writes the same value back into the
    env file, so the two sources cannot drift apart.
    """
    import os
    pw = os.environ.get("NEXUS_ADMIN_PASSWORD")
    if not pw:
        return None
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.username == "admin"))
        if u is None or security.verify_password(pw, u.pw_hash):
            return None
        u.pw_hash = security.hash_password(pw)
        db.commit()
    audit("auth.password_sync", user="admin",
          detail="admin password applied from NEXUS_ADMIN_PASSWORD at startup")
    return "admin password re-applied from NEXUS_ADMIN_PASSWORD (env is authoritative on start)"
