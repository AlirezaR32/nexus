"""Logs & audit adapter — journald queries, auth events, audit trail, app logs."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select

from .. import helper
from ..db import SessionLocal, now
from ..models import AuditLog


def journal(lines: int = 200, unit: str = "", priority: str = "", since: str = "") -> dict:
    lines = max(10, min(1000, lines))
    r = helper.journal_query(lines=lines, unit=unit, priority=priority, since=since)
    if r.rc != 0 and not r.out:
        return {"available": False, "lines": [],
                "error": (r.err or "journalctl unavailable").strip()[:300], "source": r.via}
    return {"available": True, "lines": [l for l in r.out.splitlines() if l.strip()],
            "error": None, "source": r.via}


def errors(lines: int = 200) -> dict:
    return journal(lines=lines, priority="err")


def auth_events(lines: int = 200) -> dict:
    """SSH/su/sudo authentication events from journald (real, not synthesized)."""
    out = journal(lines=lines * 2)
    if not out["available"]:
        return out
    keep = []
    needles = ("sshd[", "sudo:", "pam_unix", "su:", "session opened", "Failed password",
               "Accepted ", "authentication failure", "Invalid user")
    for line in out["lines"]:
        if any(n.lower() in line.lower() for n in needles):
            keep.append(line)
    return {"available": True, "lines": keep[-lines:], "error": None, "source": out["source"]}


def audit_trail(limit: int = 200, action: str = "", only_failures: bool = False) -> dict:
    with SessionLocal() as db:
        q = db.query(AuditLog).order_by(AuditLog.id.desc())
        if action:
            q = q.filter(AuditLog.action.startswith(action))
        if only_failures:
            q = q.filter(AuditLog.result != "ok")
        rows = q.limit(max(1, min(1000, limit))).all()
    return {"rows": [{"id": r.id, "ts": r.ts.isoformat(), "user": r.user,
                      "action": r.action, "target": r.target, "detail": r.detail,
                      "result": r.result} for r in rows]}


def audit_buckets(days: int = 7) -> dict:
    since = now() - dt.timedelta(days=max(1, min(90, days)))
    with SessionLocal() as db:
        rows = db.scalars(select(AuditLog).where(AuditLog.ts >= since)).all()
    buckets: dict[str, dict] = {}
    for r in rows:
        d = r.ts.strftime("%Y-%m-%d")
        b = buckets.setdefault(d, {"date": d, "total": 0, "denied": 0, "error": 0})
        b["total"] += 1
        if r.result == "denied":
            b["denied"] += 1
        elif r.result == "error":
            b["error"] += 1
    return {"days": days, "buckets": sorted(buckets.values(), key=lambda x: x["date"])}


def app_log(lines: int = 200) -> dict:
    """NEXUS' own service log (journald unit nexus)."""
    return journal(lines=lines, unit="nexus.service")
