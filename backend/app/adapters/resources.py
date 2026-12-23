"""Per-service resource usage from cgroup v2 (Debian 12), sampled by delta.

`systemctl show` gives memory but no CPU percentage; the cgroup's cpu.stat
counter is the cheap, exact source. The previous sample is kept in memory so a
poll every few seconds turns the monotonic counter into a percentage of one
core (the same convention as top: 100% == one thread saturated).
"""
from __future__ import annotations

import time
from pathlib import Path

import psutil

CG = Path("/sys/fs/cgroup")
# scope -> unit -> (monotonic, usage_usec). Separate scopes so the overview poll
# and the services table do not fragment each other's delta window.
_prev: dict[str, dict[str, tuple[float, int]]] = {}


def _nproc() -> int:
    return psutil.cpu_count(logical=True) or 1


def cgroup_usage(units: list[str], scope: str = "services") -> dict[str, dict]:
    """unit name -> {"cpu": percent of one core, "mem": bytes} for live units.

    Units without a cgroup (not running, or cgroup-less services) are omitted.
    The first call after a restart returns cpu=None because no delta exists yet.
    """
    mono = time.monotonic()
    nproc = _nproc()
    out: dict[str, dict] = {}
    bank = _prev.setdefault(scope, {})
    prev = dict(bank)
    bank.clear()
    for unit in units:
        base = CG / "system.slice" / unit
        try:
            stat = (base / "cpu.stat").read_text()
        except OSError:
            continue
        usec = None
        for line in stat.splitlines():
            if line.startswith("usage_usec "):
                try:
                    usec = int(line.split()[1])
                except (IndexError, ValueError):
                    usec = None
                break
        if usec is None:
            continue
        try:
            mem = int((base / "memory.current").read_text().strip())
        except (OSError, ValueError):
            mem = 0
        cpu = None
        old = prev.get(unit)
        if old and mono > old[0] + 0.2:
            delta = max(0, usec - old[1]) / 1_000_000.0
            cpu = round(delta / (mono - old[0]) * 100.0 / nproc, 1)
        bank[unit] = (mono, usec)
        out[unit] = {"cpu": cpu, "mem": mem}
    return out


def top_processes(limit: int = 20, sort: str = "cpu") -> list[dict]:
    """Host top-N with a real CPU delta (psutil caches per-process baselines)."""
    rows = []
    for p in psutil.process_iter(["pid", "name", "username", "cmdline",
                                  "memory_info", "status", "create_time"]):
        try:
            i = p.info
            mi = i.get("memory_info")
            rows.append({
                "pid": i["pid"], "name": (i.get("name") or "")[:48],
                "user": i.get("username") or "", "cmd": " ".join(i.get("cmdline") or [])[:180],
                "rss": mi.rss if mi else 0, "cpu": p.cpu_percent(interval=None),
                "status": i.get("status") or "", "created": i.get("create_time") or 0,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    key = "cpu" if sort == "cpu" else "rss"
    rows.sort(key=lambda r: r[key], reverse=True)
    return rows[:max(1, limit)]
