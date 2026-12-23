"""Storage adapter — real block devices, usage, top consumers, Samba, Jellyfin."""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

import psutil

from .. import config, helper
from .services import _parse_show

def disks() -> dict:
    r = helper._run(["/bin/lsblk", "-J", "-b", "-o",
                     "NAME,PATH,SIZE,TYPE,FSTYPE,MOUNTPOINT,MOUNTPOINTS,MODEL,ROTA"], timeout=10)
    devices = []
    if r.rc == 0:
        try:
            data = json.loads(r.out)
            def walk(nodes, parent_model):
                for n in nodes:
                    mp = n.get("mountpoints")
                    if mp is None:
                        mp = [n.get("mountpoint")] if n.get("mountpoint") else []
                    mp = [m for m in mp if m]
                    devices.append({
                        "name": n.get("name", ""), "path": n.get("path", ""),
                        "size_bytes": n.get("size", 0), "type": n.get("type", ""),
                        "fstype": n.get("fstype") or "",
                        "mountpoints": mp,
                        "model": n.get("model") or parent_model,
                        "rota": bool(n.get("rota", False)),
                    })
                    walk(n.get("children", []) or [], n.get("model") or parent_model)
            walk(data.get("blockdevices", []), None)
        except json.JSONDecodeError:
            pass
    mounts, alerts = [], []
    for p in psutil.disk_partitions(all=False):
        if p.fstype in ("squashfs", "iso9660", "swap", "tmpfs", "devtmpfs", "proc",
                        "sysfs", "efivarfs", "overlay", "ramfs") or not p.mountpoint:
            continue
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
                           "message": f"{p.mountpoint} {u.percent:.0f}% full — "
                                      f"service writes will fail soon "
                                      f"({u.free / 2**30:.1f} GiB free)"})
        elif u.percent >= 90:
            alerts.append({"level": "warning", "mount": p.mountpoint,
                           "percent": round(u.percent, 1),
                           "message": f"{p.mountpoint} {u.percent:.0f}% full"})
    return {"blockdevices": devices, "mounts": mounts, "alerts": alerts}

def top_consumers(path: str, depth: int = 1) -> dict:
    depth = max(1, min(3, depth))
    if not path.startswith(tuple(config.FILE_ROOTS + ["/var", "/opt"])):
        return {"path": path, "depth": depth, "items": [], "via": "unavailable",
                "error": "path outside allowed roots"}
    r = helper.du_top(path, depth)
    if r.rc != 0:
        return {"path": path, "depth": depth, "items": [], "via": r.via,
                "error": (r.err or "du failed").strip()[:300]}
    items = []
    for line in r.out.splitlines():
        m = re.match(r"^\s*(\d+)\s+(.+)$", line)
        if m:
            items.append({"size_mb": int(m.group(1)), "path": m.group(2),
                          "name": m.group(2).rsplit("/", 1)[-1]})
    items.sort(key=lambda x: -x["size_mb"])
    return {"path": path, "depth": depth, "items": items[:40], "via": r.via, "error": None}

def samba() -> dict:
    conf_path = "/etc/samba/smb.conf"
    installed = Path("/usr/sbin/smbd").exists() or Path("/usr/bin/smbd").exists()
    show = helper.systemctl_show(["smbd.service"])
    d = _parse_show(show.out).get("smbd.service", {})
    shares = []
    text = ""
    try:
        text = Path(conf_path).read_text(encoding="utf-8", errors="replace")
        readable = True
    except OSError:
        if config.PRIVILEGED:
            rr = helper.run_privileged("read-file", conf_path, timeout=10)
            if rr.rc == 0:
                text = rr.out
                readable = True
            else:
                readable = False
        else:
            readable = False
    if readable and text:
        current = None
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            m = re.match(r"^\[([^\]]+)\]$", line)
            if m:
                if current and current["name"] not in ("global",):
                    shares.append(current)
                current = {"name": m.group(1), "path": "", "comment": "",
                           "read_only": False, "guest_ok": False}
                continue
            if current is None:
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                k, v = k.strip().lower(), v.strip()
                if k == "path":
                    current["path"] = v
                elif k == "comment":
                    current["comment"] = v
                elif k in ("read only", "readonly"):
                    current["read_only"] = v.lower().startswith("y")
                elif k in ("guest ok", "public"):
                    current["guest_ok"] = v.lower().startswith("y")
        if current and current["name"] != "global":
            shares.append(current)
    return {"installed": installed, "smbd_active": d.get("ActiveState") == "active",
            "shares": shares, "config_path": conf_path,
            "config_readable": bool(text),
            "note": None if text else
                    "smb.conf not readable by the service user (collection needs the "
                    "privileged helper)"}

def jellyfin() -> dict:
    show = helper.systemctl_show(["jellyfin.service"])
    d = _parse_show(show.out).get("jellyfin.service", {})
    active = d.get("ActiveState", "unknown")
    http_ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:8096/health", timeout=3) as resp:
            http_ok = resp.status == 200
    except Exception:
        http_ok = False
    data_dir = "/var/lib/jellyfin"
    usage = None
    try:
        u = psutil.disk_usage(data_dir)
        usage = {"total": u.total, "used": u.used, "free": u.free,
                 "percent": round(u.percent, 1)}
    except OSError:
        pass
    media_dirs = []
    for cand in ["/var/lib/jellyfin/root", "/home/alireza/media", "/srv/media",
                 "/mnt/media", "/media"]:
        p = Path(cand)
        if p.is_dir():
            try:
                media_dirs.append({"path": cand, "entries": len(list(p.iterdir()))})
            except OSError:
                media_dirs.append({"path": cand, "entries": None})
    return {"installed": bool(d or Path(data_dir).exists()),
            "active": active, "active_state": active, "http_ok": http_ok,
            "data_dir": data_dir, "usage": usage, "media_dirs": media_dirs,
            "note": "media library paths finalize after the privileged discovery re-run"}
