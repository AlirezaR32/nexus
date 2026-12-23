"""Services adapter — real systemd state, dynamic discovery, protected-units policy."""
from __future__ import annotations

import re

from .. import config, helper
from ..db import SessionLocal, now
from ..models import ServiceCache

UNIT_RE = re.compile(r"^[A-Za-z0-9_.@:\\-]+(\.service|\.socket|\.target|\.timer)?$")

_parse_show = helper._parse_show  # shared systemctl-show parser

def list_services() -> dict:
    ls = helper.systemctl_list_services()
    if ls.rc != 0 and not ls.out:
        # no systemd available (e.g. container) — honest degraded state
        return {"available": False,
                "error": ls.err.strip() or "systemctl not available in this environment",
                "units": [], "discovered_at": now().isoformat()}
    seen: list[str] = []
    desc: dict[str, str] = {}
    skipped_notfound = 0
    for line in ls.out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and parts[0].endswith(".service"):
            # "not-found" load state = leftover/removed units (e.g. stale
            # templates) — they are not real services and must not pollute
            # the stopped/unknown counts (v0.3.1 fix).
            if parts[1].lower() in ("not-found", "masked"):
                skipped_notfound += 1
                continue
            u = parts[0]
            if u not in seen:
                seen.append(u)
            desc[u] = parts[4] if len(parts) == 5 else ""
    show = helper.systemctl_show(seen[:200]) if seen else None
    details = _parse_show(show.out) if show and show.rc == 0 else {}
    units = []
    for u in seen:
        d = details.get(u, {})
        units.append({
            "unit": u,
            "description": d.get("Description") or desc.get(u, ""),
            "active": d.get("ActiveState", "unknown"),
            "sub": d.get("SubState", ""),
            "enabled": d.get("UnitFileState", ""),
            "memory_bytes": int(d.get("NMemoryCurrent") or 0) if d.get("NMemoryCurrent", "").isdigit() else 0,
            "protected": u in config.PROTECTED_UNITS,
        })
    # per-unit CPU and memory from the cgroup (cgroup v2) — real cost of each unit
    from . import resources
    try:
        usage = resources.cgroup_usage([u["unit"] for u in units
                                        if u["active"] == "active"])
    except Exception:
        usage = {}
    for x in units:
        u = usage.get(x["unit"]) or {}
        x["cpu"] = u.get("cpu")
        x["mem"] = u.get("mem") or x["memory_bytes"]
    try:
        with SessionLocal() as db:
            db.query(ServiceCache).delete()
            for x in units:
                db.add(ServiceCache(unit=x["unit"], description=x["description"][:256],
                                    active=x["active"], sub=x["sub"], enabled=x["enabled"],
                                    memory_bytes=x["memory_bytes"]))
            db.commit()
    except Exception:
        pass
    return {"available": True, "units": units, "discovered_at": now().isoformat(),
            "skipped_notfound": skipped_notfound}

def unit_valid(unit: str) -> bool:
    return bool(UNIT_RE.match(unit)) and ".." not in unit and not unit.startswith(".")

def do_action(unit: str, action: str) -> tuple[bool, str]:
    if not unit_valid(unit):
        return False, "Invalid unit name"
    if action not in ("start", "stop", "restart", "enable", "disable"):
        return False, "Invalid action"
    if unit in config.PROTECTED_UNITS and action in ("stop", "restart", "disable"):
        return False, (f"{unit} is protected by NEXUS policy "
                       f"(stop/restart/disable refused — remote access or core "
                       f"networking depends on it)")
    r = helper.systemctl_action(action, unit)
    if r.rc != 0:
        return False, (r.err or r.out or "systemctl failed").strip()[:1000]
    return True, (r.out or f"{action} {unit}: ok").strip()[:1000]

def logs(unit: str, lines: int = 200) -> dict:
    if not unit_valid(unit):
        return {"unit": unit, "lines": [], "truncated": False, "source": "none",
                "error": "Invalid unit name"}
    r = helper.journalctl(unit, lines)
    if r.rc != 0 and not r.out:
        return {"unit": unit, "lines": [], "truncated": False, "source": "journalctl",
                "error": (r.err or "journalctl unavailable").strip()[:300]}
    out_lines = [l for l in r.out.splitlines() if l.strip()]
    return {"unit": unit, "lines": out_lines[-lines:], "truncated": len(out_lines) >= lines,
            "source": r.via, "error": None}
