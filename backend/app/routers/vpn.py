"""VPN: subscription manager and node tester for the NEXUS VPN page.

Subscriptions are ordinary share-link lists (vless://, vmess://, trojan://,
ss://, hysteria2://, tuic://), either plain or base64, fetched by the server.
The server resolves subscription and node hostnames through public DNS
(8.8.8.8 / 1.1.1.1 via dig) when the local resolver is filtered.

Tests
  tcp  - TCP connect time to the node's host:port.
  real - starts a short-lived xray client with the node's outbound on a random
         loopback SOCKS port, fetches a small probe page through it and
         reports latency + exit IP. Uses /usr/local/bin/xray (never changes the
         running system xray service).
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import config, rbac
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import VpnSubscription

router = APIRouter(prefix="/api/vpn", dependencies=[Depends(rbac.admin)])

XRAY = config.XRAY_BIN
UA = "v2rayN/6.0"
PROBE_URL = "https://www.cloudflare.com/cdn-cgi/trace"
PUBLIC_DNS = ("8.8.8.8", "1.1.1.1")

# Last test results per node id: {node_id: {"tcp": {...}, "real": {...}}}
_RESULTS: dict[str, dict] = {}
_XRAY_VER: str | None = None

_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_IPV6 = re.compile(r"^[0-9a-fA-F:.]+$")


# ----------------------------------------------------------------- helpers ---
def _iso() -> str:
    return now().isoformat() + "Z"


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _dig(host: str, rrtype: str) -> list[str]:
    out: list[str] = []
    for srv in PUBLIC_DNS:
        try:
            r = subprocess.run(
                ["dig", "+short", "+time=3", "+tries=1", f"@{srv}", host, rrtype],
                capture_output=True, text=True, timeout=8)
        except Exception:
            continue
        for line in (r.stdout or "").splitlines():
            line = line.strip()
            if rrtype == "A" and _IPV4.match(line) and all(int(x) < 256 for x in line.split(".")):
                out.append(line)
            elif rrtype == "AAAA" and ":" in line and _IPV6.match(line):
                out.append(line)
        if out:
            break
    return list(dict.fromkeys(out))


def _resolve(host: str) -> list[str]:
    """Public-DNS resolution first (local resolvers may be filtered), system last."""
    if _is_ip(host):
        return [host]
    ips = _dig(host, "A")
    if not ips:
        ips = _dig(host, "AAAA")
    if not ips:
        try:
            ips = list(dict.fromkeys(ai[4][0] for ai in socket.getaddrinfo(host, None)))
        except OSError:
            pass
    return ips


def _b64d(data: str) -> bytes:
    s = re.sub(r"\s+", "", data).replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s)


def _xray_version() -> str | None:
    global _XRAY_VER
    if _XRAY_VER is None:
        try:
            r = subprocess.run([XRAY, "version"], capture_output=True, text=True, timeout=8)
            m = re.search(r"Xray\s+(\S+)", r.stdout or "")
            _XRAY_VER = m.group(1) if m else None
        except Exception:
            _XRAY_VER = None
    return _XRAY_VER


def _xray_present() -> bool:
    return os.path.isfile(XRAY) and os.access(XRAY, os.X_OK)


# ------------------------------------------------------- subscription fetch ---
def _fetch(url: str) -> tuple[str, dict, dict]:
    """Fetch a subscription URL. Returns (body_text, headers_lower, meta)."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(400, "Subscription link must start with http:// or https://")
    host = p.hostname
    port = p.port or (443 if p.scheme == "https" else 80)
    ips = _resolve(host)[:3] or [None]
    tmp = tempfile.mkdtemp(prefix="nexus-vpn-")
    last_err = "fetch failed"
    try:
        for ip in ips:
            hdr_f = os.path.join(tmp, "h")
            body_f = os.path.join(tmp, "b")
            cmd = ["curl", "-sS", "-L", "--connect-timeout", "6", "--max-time", "25",
                   "-A", UA, "-D", hdr_f, "-o", body_f, "-w", "%{http_code}"]
            if ip:
                cmd += ["--resolve", f"{host}:{port}:{ip}"]
            cmd.append(url)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
            except subprocess.TimeoutExpired:
                last_err = "fetch timed out"
                continue
            code = (r.stdout or "").strip()[-3:]
            if r.returncode != 0 or code != "200":
                last_err = (r.stderr or "").strip()[:200] or f"HTTP {code or '?'}"
                continue
            head = open(hdr_f, encoding="utf-8", errors="replace").read() if os.path.exists(hdr_f) else ""
            body = open(body_f, encoding="utf-8", errors="replace").read() if os.path.exists(body_f) else ""
            headers: dict[str, str] = {}
            for line in head.splitlines():
                if ":" in line and not line.lower().startswith("http/"):
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            meta = {"ip": ip}
            ui = {}
            for part in (headers.get("subscription-userinfo") or "").split(";"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    try:
                        ui[k.strip()] = int(float(v.strip()))
                    except ValueError:
                        pass
            meta["userinfo"] = ui
            title = headers.get("profile-title") or ""
            if title.startswith("base64:"):
                try:
                    title = _b64d(title[7:]).decode("utf-8", "replace")
                except Exception:
                    title = ""
            meta["title"] = title[:120]
            meta["interval_h"] = headers.get("profile-update-interval", "")
            return body, headers, meta
        raise HTTPException(502, f"Could not fetch the subscription: {last_err}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _links_from_body(body: str) -> list[str]:
    text = (body or "").strip()
    if "://" not in text:
        try:
            text = _b64d(text).decode("utf-8", "replace")
        except Exception:
            pass
    out = []
    for line in text.splitlines():
        line = line.strip()
        if "://" in line and not line.startswith("#"):
            out.append(line)
    return out[:400]


# --------------------------------------------------------------- node parse ---
def _split_hostport(s: str) -> tuple[str, int]:
    s = s.strip().strip("/")
    if s.startswith("["):
        host, _, rest = s[1:].partition("]")
        port = int(rest.lstrip(":") or 0)
        return host, port
    if s.count(":") > 1:
        return s, 0
    host, _, port = s.rpartition(":")
    try:
        return host, int(port)
    except ValueError:
        return s, 0


def _parse_link(link: str) -> dict | None:
    scheme, _, rest = link.partition("://")
    scheme = scheme.lower()
    try:
        if scheme in ("vless", "trojan", "hysteria2", "hy2", "hysteria", "tuic"):
            u = urllib.parse.urlsplit(link)
            if not u.hostname:
                return None
            q = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=False))
            host, port = u.hostname, int(u.port or 0)
            user = urllib.parse.unquote(u.username or "")
            if scheme == "tuic" and u.password:
                user = f"{user}:{urllib.parse.unquote(u.password)}"
            name = urllib.parse.unquote(u.fragment or "").strip()
            proto = {"hy2": "hysteria2"}.get(scheme, scheme)
            if proto == "vless":
                transport = (q.get("type") or "tcp").lower()
                security = (q.get("security") or "none").lower()
            elif proto == "trojan":
                transport = (q.get("type") or "tcp").lower()
                security = (q.get("security") or "tls").lower()
            elif proto == "hysteria2":
                transport = "quic"
                security = "tls"
            elif proto == "hysteria":
                transport = "quic"
                security = "tls"
            else:  # tuic
                transport = "quic"
                security = "tls"
            return {"protocol": proto, "name": name or f"{host}:{port}", "host": host, "port": port,
                    "user": user, "security": security, "transport": transport,
                    "sni": q.get("sni") or q.get("peer") or "", "flow": q.get("flow") or "",
                    "params": q}
        if scheme == "vmess":
            j = json.loads(_b64d(rest.split("#")[0]).decode("utf-8", "replace"))
            host = str(j.get("add") or "")
            port = int(j.get("port") or 0)
            if not host or not port:
                return None
            net = str(j.get("net") or "tcp").lower()
            tls = str(j.get("tls") or "").lower()
            q = {"type": net, "headerType": str(j.get("type") or ""), "host": str(j.get("host") or ""),
                 "path": str(j.get("path") or ""), "sni": str(j.get("sni") or ""),
                 "alpn": str(j.get("alpn") or ""), "fp": str(j.get("fp") or ""),
                 "scy": str(j.get("scy") or "auto"), "aid": str(j.get("aid") or "0")}
            return {"protocol": "vmess", "name": str(j.get("ps") or "").strip() or f"{host}:{port}",
                    "host": host, "port": port, "user": str(j.get("id") or ""),
                    "security": "tls" if tls in ("tls", "reality") else "none",
                    "transport": net, "sni": q["sni"], "flow": "", "params": q}
        if scheme == "ss":
            body = rest
            frag = ""
            if "#" in body:
                body, frag = body.split("#", 1)
            if "?" in body:
                body = body.split("?", 1)[0]
            name = urllib.parse.unquote(frag).strip()
            if "@" in body:
                cred, hostport = body.rsplit("@", 1)
                cred = urllib.parse.unquote(cred)
                if ":" not in cred:
                    cred = _b64d(cred).decode("utf-8", "replace")
            else:
                dec = _b64d(body).decode("utf-8", "replace")
                if "@" not in dec:
                    return None
                cred, hostport = dec.rsplit("@", 1)
            if ":" not in cred:
                return None
            method, password = cred.split(":", 1)
            host, port = _split_hostport(hostport)
            if not host or not port:
                return None
            return {"protocol": "ss", "name": name or f"{host}:{port}", "host": host, "port": port,
                    "user": password, "method": method, "security": "none", "transport": "tcp",
                    "sni": "", "flow": "", "params": {"method": method, "password": password}}
    except Exception:
        return None
    return None


def _clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", name or "").strip()[:90]


def _nodes_for(sub_id: int, sub_name: str, raw: str) -> list[dict]:
    out: list[dict] = []
    for link in _links_from_body(raw):
        p = _parse_link(link)
        if not p:
            continue
        nid = hashlib.sha1(f"{sub_id}|{link}".encode()).hexdigest()[:16]
        out.append({
            "id": nid, "sub_id": sub_id, "sub": sub_name,
            "name": _clean_name(p["name"]), "protocol": p["protocol"],
            "host": p["host"], "port": p["port"], "security": p["security"],
            "transport": p["transport"], "sni": p["sni"], "flow": p["flow"],
            "link": link,
        })
    return out


# -------------------------------------------------------------- xray config ---
def _stream(node: dict, address: str) -> dict:
    p = node["link_params"]
    net = (p.get("type") or p.get("net") or "tcp").lower()
    sec = (p.get("security") or p.get("tls") or "none").lower()
    sni = p.get("sni") or ""
    host = p.get("host") or ""
    path = p.get("path") or ""
    orig_host = node["host"]
    if net == "http":
        net = "h2"
    elif net == "mkcp":
        net = "kcp"
    elif net in ("httpupgrade",):
        net = "httpupgrade"
    stream: dict = {"network": net}
    if sec in ("tls", "xtls"):
        tls: dict = {"serverName": sni or host or orig_host}
        tls["fingerprint"] = p.get("fp") or "chrome"
        if p.get("alpn"):
            tls["alpn"] = [a.strip() for a in p["alpn"].split(",") if a.strip()]
        # Xray 26 removed allowInsecure: share links pin the certificate via pcs
        # (pinnedPeerCertSha256, hex) and optionally override the verification name
        # via vcn (verifyPeerCertByName). Both are plain strings in tlsSettings.
        pcs = p.get("pcs") or p.get("pinSHA256") or ""
        if pcs:
            tls["pinnedPeerCertSha256"] = pcs
        vcn = p.get("vcn") or ""
        if vcn:
            tls["verifyPeerCertByName"] = vcn
        stream["security"] = "tls"
        stream["tlsSettings"] = tls
    elif sec == "reality":
        stream["security"] = "reality"
        stream["realitySettings"] = {
            "serverName": sni or host or orig_host,
            "publicKey": p.get("pbk") or "",
            "shortId": p.get("sid") or "",
            "fingerprint": p.get("fp") or "chrome",
            "spiderX": p.get("spx") or "/",
        }
    if net == "ws":
        ws: dict = {"path": path or "/"}
        if host:
            ws["headers"] = {"Host": host}
        stream["wsSettings"] = ws
    elif net == "xhttp":
        xs: dict = {"path": path or "/"}
        if host:
            xs["host"] = host
        if p.get("mode"):
            xs["mode"] = p["mode"]
        if p.get("extra"):
            try:
                xs["extra"] = json.loads(p["extra"])
            except ValueError:
                pass
        stream["xhttpSettings"] = xs
    elif net == "grpc":
        gs: dict = {"serviceName": p.get("serviceName") or path or ""}
        if p.get("mode") == "multi":
            gs["multiMode"] = True
        if p.get("authority") or host:
            gs["authority"] = p.get("authority") or host
        stream["grpcSettings"] = gs
    elif net == "httpupgrade":
        hs: dict = {"path": path or "/"}
        if host:
            hs["host"] = host
        stream["httpupgradeSettings"] = hs
    elif net == "h2":
        hs = {"path": path or "/"}
        if host:
            hs["host"] = [host]
        stream["httpSettings"] = hs
    elif net == "tcp":
        if (p.get("headerType") or "").lower() == "http":
            req: dict = {"path": [path or "/"]}
            if host:
                req["headers"] = {"Host": [host]}
            stream["tcpSettings"] = {"header": {"type": "http", "request": req}}
    elif net == "kcp":
        stream["kcpSettings"] = {"header": {"type": p.get("headerType") or "none"}}
    return stream


def _outbound(node: dict, address: str) -> dict | None:
    p = node["link_params"]
    proto = node["protocol"]
    port = int(node["port"])
    if proto == "vless":
        ob = {"protocol": "vless", "settings": {"vnext": [{"address": address, "port": port, "users": [{
            "id": node["user"], "encryption": p.get("encryption") or "none",
            "flow": p.get("flow") or ""}]}]}, "streamSettings": _stream(node, address)}
    elif proto == "vmess":
        ob = {"protocol": "vmess", "settings": {"vnext": [{"address": address, "port": port, "users": [{
            "id": node["user"], "alterId": int(p.get("aid") or 0),
            "security": p.get("scy") or "auto"}]}]}, "streamSettings": _stream(node, address)}
    elif proto == "trojan":
        ob = {"protocol": "trojan", "settings": {"servers": [{"address": address, "port": port,
              "password": node["user"]}]}, "streamSettings": _stream(node, address)}
    elif proto == "ss":
        ob = {"protocol": "shadowsocks", "settings": {"servers": [{"address": address, "port": port,
              "method": p.get("method") or node.get("method"), "password": p.get("password") or node["user"]}]},
              "streamSettings": {"network": "tcp"}}
    else:
        return None
    return ob


# --------------------------------------------------------------------- tests ---
def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _tcp_test(node: dict) -> dict:
    host, port = node["host"], int(node["port"])
    ips = _resolve(host)
    if not ips:
        return {"ok": False, "ms": None, "ip": None, "error": f"Cannot resolve {host}", "at": _iso()}
    last = "connect failed"
    for ip in ips[:3]:
        t0 = time.time()
        try:
            with socket.create_connection((ip, port), timeout=3):
                return {"ok": True, "ms": int((time.time() - t0) * 1000), "ip": ip,
                        "error": None, "at": _iso()}
        except OSError as e:
            last = f"{ip}:{port} — {e.strerror or e}"
    return {"ok": False, "ms": None, "ip": None, "error": last[:200], "at": _iso()}


def _log_tail(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f.read().splitlines() if ln.strip()]
    except OSError:
        return ""
    return (" | ".join(lines[-2:]))[:220]


def _log_error(path: str) -> str:
    """Last meaningful xray error line (skips startup/accept noise)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f.read().splitlines() if ln.strip()]
    except OSError:
        return ""
    keys = ("[Error]", "failed", "x509", "refused", "reset by peer", "EOF", "timeout")
    hits = [ln for ln in lines if any(k in ln for k in keys)
            and "deprecated" not in ln]
    if not hits:
        return ""
    ln = re.sub(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}(\.\d+)?\s+", "", hits[-1])
    ln = re.sub(r"^\[[^\]]+\]\s*", "", ln)
    return ln[:240]


def _real_test(node: dict) -> dict:
    if not _xray_present():
        return {"ok": False, "ms": None, "exit_ip": None, "error": "xray binary not found", "at": _iso()}
    if node["protocol"] not in ("vless", "vmess", "trojan", "ss"):
        return {"ok": False, "ms": None, "exit_ip": None,
                "error": f"Real test is not supported for {node['protocol']} — use TCP test", "at": _iso()}
    ips = _resolve(node["host"])
    if not ips:
        return {"ok": False, "ms": None, "exit_ip": None,
                "error": f"Cannot resolve {node['host']}", "at": _iso()}
    ob = _outbound(node, ips[0])
    if ob is None:
        return {"ok": False, "ms": None, "exit_ip": None, "error": "Unsupported node", "at": _iso()}
    port = _free_port()
    cfg = {
        "log": {"loglevel": "warning"},
        "inbounds": [{"listen": "127.0.0.1", "port": port, "protocol": "socks",
                      "settings": {"udp": False, "auth": "noauth"}}],
        "outbounds": [ob],
    }
    tmp = tempfile.mkdtemp(prefix="nexus-vpntest-")
    cfg_path = os.path.join(tmp, "config.json")
    log_path = os.path.join(tmp, "xray.log")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    proc = None
    logf = None
    try:
        logf = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen([XRAY, "run", "-c", cfg_path], stdout=logf, stderr=logf)
        ready = False
        deadline = time.time() + 4.0
        while time.time() < deadline and proc.poll() is None:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    ready = True
                    break
            except OSError:
                time.sleep(0.1)
        if not ready:
            err = _log_tail(log_path) or "xray did not start"
            return {"ok": False, "ms": None, "exit_ip": None, "error": err, "at": _iso()}
        last_err = "probe failed"
        for attempt in (1, 2):
            t0 = time.time()
            try:
                r = subprocess.run(
                    ["curl", "-sS", "-m", "8", "-x", f"socks5h://127.0.0.1:{port}", "-A", UA,
                     "-w", "\n%{http_code}", PROBE_URL],
                    capture_output=True, text=True, timeout=12)
            except subprocess.TimeoutExpired:
                last_err = "probe timed out — the node accepted the connection but no traffic came back"
                continue
            ms = int((time.time() - t0) * 1000)
            out = (r.stdout or "").strip()
            lines = out.splitlines()
            code = lines[-1].strip() if lines else ""
            body = "\n".join(lines[:-1])
            m = re.search(r"^ip=(\S+)", body, re.M)
            if r.returncode == 0 and code == "200" and m:
                return {"ok": True, "ms": ms, "exit_ip": m.group(1), "error": None, "at": _iso()}
            cer = (r.stderr or "").strip()
            if r.returncode == 28 or "timed out" in cer.lower():
                last_err = "probe timed out — the node accepted the connection but no traffic came back"
            else:
                last_err = cer[:200] or f"probe answered HTTP {code or '?'}"
            if attempt == 1:
                time.sleep(0.3)
        err = _log_error(log_path) or last_err
        return {"ok": False, "ms": None, "exit_ip": None, "error": err, "at": _iso()}
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if logf is not None:
            try:
                logf.close()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ storage ---
def _sub_json(row: VpnSubscription) -> dict:
    try:
        ui = json.loads(row.userinfo or "{}")
    except ValueError:
        ui = {}
    p = urllib.parse.urlsplit(row.url or "")
    masked = f"{p.scheme}://{p.netloc}/…" if p.netloc else (row.url or "")
    return {"id": row.id, "name": row.name, "title": row.title, "url": masked,
            "url_host": p.netloc, "userinfo": ui, "error": row.error or None,
            "fetched_at": (row.fetched_at.isoformat() + "Z") if row.fetched_at else None,
            "created_at": row.created_at.isoformat() + "Z" if row.created_at else None}


def _all_nodes() -> tuple[list[VpnSubscription], list[dict], dict[int, dict]]:
    with SessionLocal() as db:
        rows = db.scalars(select(VpnSubscription).order_by(VpnSubscription.id)).all()
        nodes: list[dict] = []
        counts: dict[int, dict] = {}
        for r in rows:
            ns = _nodes_for(r.id, r.name, r.raw or "")
            nodes += ns
            protos: dict[str, int] = {}
            for n in ns:
                protos[n["protocol"]] = protos.get(n["protocol"], 0) + 1
            counts[r.id] = {"nodes": len(ns), "protocols": protos}
    return rows, nodes, counts


def _public_node(n: dict) -> dict:
    p = dict(n["link_params"])
    keep = {}
    for k in ("type", "security", "headerType", "host", "mode", "sni", "alpn", "fp", "flow", "serviceName"):
        if p.get(k):
            keep[k] = p[k]
    return {"id": n["id"], "sub_id": n["sub_id"], "sub": n["sub"], "name": n["name"],
            "protocol": n["protocol"], "host": n["host"], "port": n["port"],
            "security": n["security"], "transport": n["transport"], "sni": n["sni"],
            "flow": n["flow"], "params": keep}


def _with_link_params(n: dict) -> dict:
    p = _parse_link(n["link"])
    n2 = dict(n)
    n2["link_params"] = (p or {}).get("params", {})
    n2["user"] = (p or {}).get("user", "")
    if p and p.get("method"):
        n2["method"] = p["method"]
    return n2


# ------------------------------------------------------------------ routes ---
@router.get("")
def vpn_list():
    rows, nodes, counts = _all_nodes()
    ids = {n["id"] for n in nodes}
    results = {k: v for k, v in _RESULTS.items() if k in ids}
    subs = []
    for r in rows:
        s = _sub_json(r)
        s.update(counts.get(r.id, {"nodes": 0, "protocols": {}}))
        subs.append(s)
    return {
        "subs": subs,
        "nodes": [_public_node(_with_link_params(n)) for n in nodes],
        "results": results,
        "engine": {"xray": XRAY, "present": _xray_present(), "version": _xray_version(),
                   "probe": PROBE_URL},
    }


class SubIn(BaseModel):
    url: str = Field(min_length=8, max_length=4000)
    name: str | None = Field(default=None, max_length=96)


@router.post("/subs")
def add_sub(body: SubIn, request: Request):
    url = body.url.strip()
    with SessionLocal() as db:
        if db.scalar(select(VpnSubscription).where(VpnSubscription.url == url)):
            raise HTTPException(409, "This subscription is already added")
    raw, _headers, meta = _fetch(url)
    nodes = _nodes_for(0, "", raw)
    if not nodes:
        raise HTTPException(400, "No VPN links found at this address (expected vless/vmess/trojan/ss links)")
    host = urllib.parse.urlsplit(url).hostname or "subscription"
    name = (body.name or "").strip()[:96] or (meta.get("title") or "").strip()[:96] or host
    with SessionLocal() as db:
        row = VpnSubscription(name=name, url=url, title=meta.get("title") or "", raw=raw,
                              userinfo=json.dumps(meta.get("userinfo") or {}),
                              fetched_at=now(), error="")
        db.add(row)
        db.commit()
        db.refresh(row)
        sid = row.id
        summary = _sub_json(row)
    audit_action(request, "vpn.subscribe", target=host, detail=f"{len(nodes)} nodes")
    return {"ok": True, "id": sid, "nodes": len(nodes), "sub": summary}


@router.post("/subs/{sid}/refresh")
def refresh_sub(sid: int, request: Request):
    with SessionLocal() as db:
        row = db.get(VpnSubscription, sid)
        if row is None:
            raise HTTPException(404, "Subscription not found")
        url = row.url
    try:
        raw, _headers, meta = _fetch(url)
    except HTTPException as e:
        with SessionLocal() as db:
            row = db.get(VpnSubscription, sid)
            if row is not None:
                row.error = str(e.detail)[:500]
                db.commit()
        raise
    nodes = _nodes_for(sid, "", raw)
    with SessionLocal() as db:
        row = db.get(VpnSubscription, sid)
        if row is None:
            raise HTTPException(404, "Subscription not found")
        row.raw = raw
        row.title = meta.get("title") or row.title
        row.error = ""
        row.userinfo = json.dumps(meta.get("userinfo") or {})
        row.fetched_at = now()
        db.commit()
        summary = _sub_json(row)
    audit_action(request, "vpn.refresh", target=f"sub:{sid}", detail=f"{len(nodes)} nodes")
    return {"ok": True, "id": sid, "nodes": len(nodes), "sub": summary}


@router.delete("/subs/{sid}")
def delete_sub(sid: int, request: Request):
    with SessionLocal() as db:
        row = db.get(VpnSubscription, sid)
        if row is None:
            raise HTTPException(404, "Subscription not found")
        name = row.name
        db.delete(row)
        db.commit()
    for nid in [k for k in _RESULTS]:
        _RESULTS.pop(nid, None)
    audit_action(request, "vpn.remove", target=name)
    return {"ok": True}


class TestIn(BaseModel):
    ids: list[str] | None = Field(default=None, max_length=200)
    mode: str = Field(default="tcp", pattern="^(tcp|real)$")


@router.post("/test")
def run_test(body: TestIn, request: Request):
    _rows, nodes, _counts = _all_nodes()
    if body.ids:
        wanted = set(body.ids)
        targets = [n for n in nodes if n["id"] in wanted]
    else:
        targets = nodes
    targets = targets[:80]
    if not targets:
        raise HTTPException(400, "No nodes to test")
    if body.mode == "real" and not _xray_present():
        raise HTTPException(503, f"xray binary not found at {XRAY}")

    def work(n: dict) -> tuple[str, dict]:
        node = _with_link_params(n)
        res = _tcp_test(node) if body.mode == "tcp" else _real_test(node)
        return n["id"], res

    # real tests each spawn an xray client; this host is a small board, so keep
    # the fan-out low (4+ parallel clients made healthy nodes time out)
    workers = 12 if body.mode == "tcp" else 2
    out: dict[str, dict] = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for nid, res in ex.map(work, targets):
            _RESULTS.setdefault(nid, {})[body.mode] = res
            out[nid] = res
    ok = sum(1 for r in out.values() if r.get("ok"))
    audit_action(request, f"vpn.test.{body.mode}", target=f"{len(targets)} nodes",
                 detail=f"{ok} ok")
    return {"ok": ok, "total": len(targets), "mode": body.mode, "results": out}
