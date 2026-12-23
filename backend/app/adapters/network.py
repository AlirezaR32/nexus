"""Network + Tailscale + VPN(xray) adapters — real probes, structured output,
secrets never returned."""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import re
import time
import urllib.request

import psutil

from .. import config, helper

# ---- interfaces (rates from real counter deltas) ----
_last_io: dict[str, tuple[int, int, float]] = {}

def interfaces() -> dict:
    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    io = psutil.net_io_counters(pernic=True)
    now_t = time.time()
    out = []
    for name, addr_list in addrs.items():
        st = stats.get(name)
        rx_rate = tx_rate = 0.0
        c = io.get(name)
        if c:
            with io_lock:
                prev = _last_io.get(name)
                _last_io[name] = (c.bytes_recv, c.bytes_sent, now_t)
            if prev and now_t > prev[2]:
                d = now_t - prev[2]
                rx_rate = max(0, c.bytes_recv - prev[0]) / d
                tx_rate = max(0, c.bytes_sent - prev[1]) / d
        out.append({
            "name": name, "up": bool(st and st.isup),
            "mtu": st.mtu if st else 0,
            "mac": next((a.address for a in addr_list
                         if a.family == psutil.AF_LINK), ""),
            "ipv4": [f"{a.address}/{a.netmask}" for a in addr_list
                     if getattr(a.family, "name", str(a.family)) == "AF_INET"],
            "ipv6": [f"{a.address}/{a.netmask}" for a in addr_list
                     if getattr(a.family, "name", str(a.family)) == "AF_INET6"],
            "rx_bytes": c.bytes_recv if c else 0,
            "tx_bytes": c.bytes_sent if c else 0,
            "rx_rate": round(rx_rate), "tx_rate": round(tx_rate),
        })
    out.sort(key=lambda x: (x["name"] not in ("enp2s0", "tailscale0", "eth0"), x["name"]))
    return {"interfaces": out}

import threading
io_lock = threading.Lock()

def _parse_ss(out: str) -> list[dict]:
    ports = []
    for line in out.splitlines()[1:]:
        cols = line.split()
        if len(cols) < 4 or cols[0] != "LISTEN":
            continue
        local = cols[3]
        m = re.match(r"^(.*):(\d+)$", local)
        if not m:
            continue
        proc = ""
        pm = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
        if pm:
            proc = pm.group(1)
        ports.append({"proto": "tcp", "addr": m.group(1) or "*", "port": int(m.group(2)),
                      "process": proc})
    # dedupe identical rows
    seen, uniq = set(), []
    for p in ports:
        k = (p["proto"], p["addr"], p["port"], p["process"])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq

def ports() -> dict:
    r = helper.ss_ports()
    if r.rc != 0:
        return {"ports": [], "process_visibility": "unavailable",
                "error": (r.err or "ss failed").strip()[:200]}
    parsed = _parse_ss(r.out)
    vis = "full" if any(p["process"] for p in parsed) else "limited"
    return {"ports": parsed, "process_visibility": vis, "error": None}

def routes() -> dict:
    rl = []
    r = helper.ip_route()
    if r.rc == 0:
        for line in r.out.splitlines():
            c = line.split()
            entry = {"dst": c[1] if len(c) > 1 and c[0] == "default" else (c[0] if c else "")}
            if c[0] == "default":
                entry["dst"] = "default"
                entry["gateway"] = c[c.index("via") + 1] if "via" in c else ""
            elif "via" in c:
                entry["gateway"] = c[c.index("via") + 1]
            else:
                entry["gateway"] = ""
            entry["dev"] = c[c.index("dev") + 1] if "dev" in c else ""
            rl.append(entry)
    rules = []
    r2 = helper.ip_rule()
    if r2.rc == 0:
        for line in r2.out.splitlines():
            c = line.split()
            if not c or not c[0].isdigit():
                continue
            rules.append({"priority": int(c[0]), "raw": line.strip()})
    return {"routes": rl, "rules": rules}

# ---- public IP: real probe, cached ----
_pub_cache: dict = {"ip": None, "checked_at": 0.0, "source": "", "error": None}

def public_ip(force: bool = False) -> dict:
    if not force and _pub_cache["ip"] and time.time() - _pub_cache["checked_at"] < config.PUBLIC_IP_TTL_S:
        return {"ip": _pub_cache["ip"], "source": _pub_cache["source"],
                "checked_at": dt.datetime.fromtimestamp(_pub_cache["checked_at"],
                                                        dt.timezone.utc).isoformat()}
    for url, src in (("https://api.ipify.org", "ipify"), ("https://ifconfig.me/ip", "ifconfig.me")):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "nexus-panel/0.3"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                ip = resp.read(64).decode().strip()
                ipaddress.ip_address(ip)  # validate
                _pub_cache.update(ip=ip, source=src, checked_at=time.time(), error=None)
                return {"ip": ip, "source": src,
                        "checked_at": dt.datetime.fromtimestamp(time.time(),
                                                                dt.timezone.utc).isoformat()}
        except Exception as e:
            _pub_cache["error"] = f"{src}: {e}"
    return {"ip": None, "error": _pub_cache["error"] or "public IP probe failed",
            "checked_at": dt.datetime.now(dt.timezone.utc).isoformat()}

# ---- Tailscale ----
def tailscale_status() -> dict:
    r = helper._run(["/usr/bin/tailscale", "status", "--json"], timeout=15)
    if r.rc != 0:
        r2 = helper._run(["/usr/sbin/tailscale", "status", "--json"], timeout=15)
        if r2.rc != 0:
            return {"installed": False,
                    "error": (r.err or r2.err or "tailscale not found").strip()[:200]}
        r = r2
    try:
        data = json.loads(r.out)
    except json.JSONDecodeError:
        return {"installed": False, "error": "tailscale returned unparsable output"}
    self_n = data.get("Self") or {}
    expiry = self_n.get("KeyExpiry", "")
    days = None
    if expiry:
        try:
            exp = dt.datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            days = max(0, (exp - dt.datetime.now(dt.timezone.utc)).days)
        except ValueError:
            pass
    peers = []
    for p in (data.get("Peer") or {}).values():
        peers.append({
            "hostname": p.get("HostName", ""),
            "dns_name": p.get("DNSName", ""),
            "ips": p.get("TailscaleIPs", []),
            "online": bool(p.get("Online")),
            "last_seen_iso": p.get("LastSeen") or "",
        })
    peers.sort(key=lambda x: (not x["online"], x["hostname"]))
    tn = data.get("CurrentTailnet") or {}
    return {"installed": True,
            "state": data.get("BackendState", ""),
            "version": data.get("Version", "").split(",")[0] or "",
            "self": {"hostname": self_n.get("HostName", ""),
                     "dns_name": self_n.get("DNSName", ""),
                     "ips": self_n.get("TailscaleIPs", []),
                     "key_expiry_iso": expiry, "key_expiry_days": days},
            "peers": peers,
            "magicdns_enabled": bool(tn.get("MagicDNSEnabled")),
            "tailnet": tn.get("Name", "")}

# ---- VPN: xray (structure only — raw config never leaves the backend) ----
def _find_xray_config() -> tuple[str, bool]:
    """config path from `systemctl cat xray.service` ExecStart; readable flag."""
    r = helper._run(["/bin/systemctl", "cat", "xray.service"], timeout=10)
    if r.rc != 0 and config.PRIVILEGED:
        r = helper.run_privileged("cat-unit", "xray.service", timeout=10)
    path = ""
    for line in r.out.splitlines():
        line = line.strip()
        if line.startswith("ExecStart="):
            toks = line.split()
            for i, t in enumerate(toks):
                if t in ("-c", "--config") and i + 1 < len(toks):
                    path = toks[i + 1]
                elif t.startswith("-c") and len(t) > 2:
                    path = t[2:]
                elif t.startswith("--config="):
                    path = t.split("=", 1)[1]
    readable = False
    if path:
        try:
            with open(path, "rb"):
                readable = True
        except OSError:
            readable = False
    return path, readable

def _config_structure(path: str, readable: bool) -> dict:
    """Returns ONLY tags/protocol/port/listen — never uuids, keys, addresses."""
    if readable:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                cfg = json.load(f)
            return _extract_structure(cfg)
        except (json.JSONDecodeError, OSError):
            pass
    if config.PRIVILEGED:
        r = helper.run_privileged("json-struct", path, timeout=10)
        if r.rc == 0:
            try:
                return json.loads(r.out)
            except json.JSONDecodeError:
                pass
    return {"inbounds": [], "outbounds": []}

def _extract_structure(cfg: dict) -> dict:
    return {
        "inbounds": [{"tag": i.get("tag", ""), "protocol": i.get("protocol", ""),
                      "port": i.get("port", 0), "listen": i.get("listen", "")}
                     for i in cfg.get("inbounds", [])],
        "outbounds": [{"tag": o.get("tag", ""), "protocol": o.get("protocol", "")}
                      for o in cfg.get("outbounds", [])],
    }

def xray_status(validate: bool = False) -> dict:
    show = helper.systemctl_show(["xray.service"])
    d = helper._parse_show(show.out).get("xray.service", {})
    active = d.get("ActiveState", "unknown")
    binary = helper._run(["/usr/bin/bash", "-c", "command -v xray || true"], timeout=5)
    binp = binary.out.strip() or ""
    path, readable = _find_xray_config()
    out = {
        "installed": bool(binp or d),
        "binary": binp,
        "unit": "xray.service",
        "active": active == "active",
        "active_state": active,
        "config_path": path or None,
        "config_readable": readable,
        **(_config_structure(path, readable) if path
           else {"inbounds": [], "outbounds": []}),
        "validation": None,
        "probed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    socks = next((i["port"] for i in out["inbounds"] if i["protocol"] == "socks"), None)
    http = next((i["port"] for i in out["inbounds"] if i["protocol"] == "http"), None)
    out["local_proxy"] = {"socks": socks, "http": http}
    if validate and path:
        vr = helper.xray_validate(path)
        out["validation"] = {"ok": vr.rc == 0,
                             "output": (vr.out or vr.err or "").strip()[:2000],
                             "via": vr.via}
    return out
