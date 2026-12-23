"""System metrics — real values from psutil/procfs only. In-memory ring buffer
(P4-friendly: no disk writes per sample) + 60s SQLite rollup with retention."""
from __future__ import annotations

import collections
import datetime as dt
import platform
import threading
import time

import psutil

from .. import config
from ..db import SessionLocal, now
from ..models import MetricsRollup

_hist: collections.deque = collections.deque(maxlen=720)  # 5s default → 1h
_lock = threading.Lock()
_last_net: dict[str, tuple[int, int, float]] = {}
_threads_started = False


def _cpu_model() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()

def _read_temps() -> dict:
    """Every real hwmon sensor exposed by the kernel, plus the CPU one by label.
    Empty means the hardware has no readable sensor — never fabricated."""
    sensors: list[dict] = []
    try:
        data = psutil.sensors_temperatures() or {}
    except Exception:
        data = {}
    for chip, entries in data.items():
        for e in entries:
            try:
                val = round(float(e.current), 1)
            except (TypeError, ValueError):
                continue
            label = (e.label or chip).strip() or chip
            sensors.append({"chip": chip, "label": label, "value": val,
                            "high": getattr(e, "high", None),
                            "critical": getattr(e, "critical", None)})
    if not sensors:
        return {"available": False, "reading": None, "label": None, "sensors": []}
    cpu = next((s for s in sensors
                if any(k in s["label"].lower() for k in ("cpu", "core", "package"))),
               sensors[0])
    return {"available": True, "reading": cpu["value"], "label": cpu["label"],
            "chip": cpu["chip"], "sensors": sensors}

def _net_rates() -> tuple[float, float, list[str]]:
    """bytes/s since last sample, computed from real counter deltas."""
    now_t = time.time()
    counters = psutil.net_io_counters(pernic=True)
    rx = tx = 0.0
    names = sorted(counters)
    with _lock:
        for name, c in counters.items():
            prev = _last_net.get(name)
            _last_net[name] = (c.bytes_recv, c.bytes_sent, now_t)
            if prev and now_t > prev[2]:
                dt_s = now_t - prev[2]
                rx += max(0, c.bytes_recv - prev[0]) / dt_s
                tx += max(0, c.bytes_sent - prev[1]) / dt_s
    return rx, tx, [n for n in names if n not in ("lo",)]

def real_disks() -> tuple[list[dict], list[dict]]:
    """(mounts, alerts) — real usage only; skips virtual filesystems."""
    skip_fs = {"squashfs", "iso9660", "swap", "tmpfs", "devtmpfs", "proc",
               "sysfs", "efivarfs", "overlay", "ramfs", "cgroup", "cgroup2",
               "mqueue", "hugetlbfs", "bpf", "tracefs", "debugfs", "fusectl", "fuseblk.lxd"}
    mounts, alerts = [], []
    seen: set[tuple[str, str]] = set()
    # Shortest mountpoints first so "/" and "/home" win over their bind mounts
    # (/etc, /usr, /var/tmp …), which otherwise repeat the same block device.
    parts = sorted((p for p in psutil.disk_partitions(all=False) if p.mountpoint),
                   key=lambda p: (len(p.mountpoint), p.mountpoint))
    for p in parts:
        if p.fstype in skip_fs or not p.mountpoint:
            continue
        key = (p.device, p.fstype)
        if key in seen:
            continue
        seen.add(key)
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        mounts.append({"device": p.device, "mount": p.mountpoint, "fstype": p.fstype,
                       "total": u.total, "used": u.used, "free": u.free,
                       "percent": round(u.percent, 1)})
        if u.percent >= 95:
            alerts.append({"level": "critical", "mount": p.mountpoint,
                           "percent": round(u.percent, 1),
                           "message": f"Filesystem {u.percent:.0f}% full "
                                      f"({u.free / 2**30:.1f} GiB free)"})
        elif u.percent >= 90:
            alerts.append({"level": "warning", "mount": p.mountpoint,
                           "percent": round(u.percent, 1),
                           "message": f"Filesystem {u.percent:.0f}% full"})
    return mounts, alerts

def snapshot() -> dict:
    cpu = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    mounts, _alerts = real_disks()
    rx, tx, ifaces = _net_rates()
    return {
        "cpu": {"percent": cpu, "cores": psutil.cpu_count(logical=True),
                "load": [round(x, 2) for x in os_getloadavg()], "model": _cpu_model()},
        "mem": {"total": mem.total, "used": mem.used, "available": mem.available,
                "percent": round(mem.percent, 1),
                "swap_total": swap.total, "swap_used": swap.used},
        "disks": mounts,
        "net": {"rx_rate": round(rx), "tx_rate": round(tx), "interfaces": ifaces},
        "temps": _read_temps(),
        "uptime_s": int(time.time() - psutil.boot_time()),
        "boot_iso": dt.datetime.fromtimestamp(psutil.boot_time(), dt.timezone.utc).isoformat(),
        "ts": now().isoformat(),
    }

def os_getloadavg():
    try:
        return __import__("os").getloadavg()
    except OSError:
        return [0.0, 0.0, 0.0]

def os_info() -> dict:
    distro = ""
    try:
        with open("/etc/os-release", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    distro = line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return {"distro": distro or platform.freedesktop_os_release().get("PRETTY_NAME", ""),
            "kernel": platform.release()}

def push_history() -> None:
    s = snapshot()
    _hist.append({"ts": int(time.time()), "cpu": s["cpu"]["percent"],
                  "mem": s["mem"]["percent"], "net_rx": s["net"]["rx_rate"],
                  "net_tx": s["net"]["tx_rate"],
                  "temp": s["temps"]["reading"]})

def history(points: int = 120) -> dict:
    pts = list(_hist)[-max(1, min(720, points)):]
    return {"interval_s": config.METRICS_INTERVAL_S, "points": pts}

def _rollup_loop() -> None:
    while True:
        time.sleep(60)
        try:
            push_history()
            s = _hist[-1] if _hist else None
            if s:
                home = next((d for d in snapshot()["disks"] if d["mount"] == "/home"), None)
                with SessionLocal() as db:
                    db.add(MetricsRollup(cpu_percent=s["cpu"], mem_percent=s["mem"],
                                         disk_percent_home=home["percent"] if home else 0,
                                         net_rx_bps=s["net_rx"], net_tx_bps=s["net_tx"]))
                    db.commit()
                    cutoff = now() - dt.timedelta(days=config.METRICS_RETENTION_DAYS)
                    db.query(MetricsRollup).filter(MetricsRollup.ts < cutoff).delete()
                    db.commit()
        except Exception:
            pass

def _sampler_loop() -> None:
    while True:
        time.sleep(config.METRICS_INTERVAL_S)
        try:
            push_history()
        except Exception:
            pass

def start_threads() -> None:
    global _threads_started
    if _threads_started:
        return
    _threads_started = True
    push_history()
    threading.Thread(target=_sampler_loop, daemon=True, name="nexus-sampler").start()
    threading.Thread(target=_rollup_loop, daemon=True, name="nexus-rollup").start()
