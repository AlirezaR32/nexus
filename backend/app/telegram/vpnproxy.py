"""Per-download VPN routing via a local xray HTTP proxy.

aria2 does not support SOCKS, so the selected node is exposed as an HTTP proxy on
127.0.0.1:<port>. Each aria2 download receives its own `all-proxy`; the server's
default route is never changed. If the proxy dies, VPN downloads are paused and
never re-routed to direct.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse

from fastapi import HTTPException

from .. import config

PROXY_HOST = "127.0.0.1"
DEFAULT_PROXY_PORT = 10809


def _port_from_url() -> int:
    try:
        parsed = urllib.parse.urlparse((config.DOWNLOAD_PROXY_URL or "").strip())
        return parsed.port or DEFAULT_PROXY_PORT
    except (ValueError, AttributeError):
        return DEFAULT_PROXY_PORT


class VpnProxyManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc = None
        self._port = DEFAULT_PROXY_PORT
        self._node_id = ""
        self._status = "unconfigured"
        self._error = ""
        self._healthy = False
        self._config_dir = ""

    def configure(self, node_id: str, port: int | None = None) -> dict:
        with self._lock:
            effective_port = int(port) if port else _port_from_url()
            changed = node_id != self._node_id or effective_port != self._port
            self._node_id = node_id or ""
            self._port = effective_port
            if changed:
                self._stop_locked()
                self._status = "unconfigured" if not node_id else "stopped"
        return self.status()

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            if not self._node_id:
                url = (config.DOWNLOAD_PROXY_URL or "").strip()
                return {"configured": bool(url), "running": bool(url),
                        "healthy": bool(url), "status": "external" if url else "unconfigured",
                        "node_id": "", "port": self._port, "proxy_url": url,
                        "error": "", "xray": self._xray_present()}
            if not running and self._status not in ("error", "unavailable"):
                self._status = "stopped"
            return {"configured": True, "running": running,
                    "healthy": bool(running and self._healthy),
                    "status": self._status, "node_id": self._node_id,
                    "port": self._port,
                    "proxy_url": f"http://{PROXY_HOST}:{self._port}" if running else "",
                    "error": self._error, "xray": self._xray_present()}

    def healthy(self) -> bool:
        with self._lock:
            if self._node_id:
                return bool(self._proc is not None and self._proc.poll() is None
                            and self._healthy)
            # External mode: a system-level xray service owns the port; NEXUS
            # only forwards its URL and cannot be held responsible for it.
            return bool((config.DOWNLOAD_PROXY_URL or "").strip())

    def ensure(self) -> str:
        with self._lock:
            if self._node_id:
                if not self._xray_present():
                    raise HTTPException(503, "xray is not installed; VPN routing is unavailable")
                if self._proc is None or self._proc.poll() is not None or not self._healthy:
                    self._start_locked()
                return f"http://{PROXY_HOST}:{self._port}"
            # External mode: no node selected in NEXUS, the admin runs the
            # proxy (e.g. a systemd xray) and points NEXUS at it.
            url = (config.DOWNLOAD_PROXY_URL or "").strip()
            if not url:
                raise HTTPException(503, "VPN routing needs either a selected node "
                                "in the Telegram panel or NEXUS_DOWNLOAD_PROXY_URL")
            return url

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _xray_present(self) -> bool:
        try:
            from ..routers import vpn
            return vpn._xray_present()
        except Exception:
            return os.path.isfile(config.XRAY_BIN) and os.access(config.XRAY_BIN, os.X_OK)

    def _node(self):
        from ..routers import vpn
        _rows, nodes, _counts = vpn._all_nodes()
        for node in nodes:
            if str(node.get("id")) == str(self._node_id):
                return vpn._with_link_params(node)
        return None

    def _start_locked(self) -> None:
        from ..routers import vpn
        node = self._node()
        if node is None:
            self._status, self._error = "error", "Selected VPN node no longer exists"
            raise HTTPException(409, self._error)
        ips = vpn._resolve(node["host"])
        if not ips:
            self._status, self._error = "error", f"Cannot resolve {node['host']}"
            raise HTTPException(502, self._error)
        outbound = vpn._outbound(node, ips[0])
        if outbound is None:
            self._status, self._error = "error", "Unsupported VPN node protocol"
            raise HTTPException(409, self._error)
        self._stop_locked()
        self._config_dir = tempfile.mkdtemp(prefix="nexus-vpn-proxy-")
        cfg_path = os.path.join(self._config_dir, "config.json")
        log_path = os.path.join(self._config_dir, "xray.log")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"log": {"loglevel": "warning"},
                       "inbounds": [{"listen": PROXY_HOST, "port": self._port,
                                    "protocol": "http", "settings": {}}],
                       "outbounds": [outbound]}, f)
        logf = open(log_path, "a", encoding="utf-8")
        try:
            self._proc = subprocess.Popen(
                [config.XRAY_BIN, "run", "-c", cfg_path],
                stdout=logf, stderr=logf, stdin=subprocess.DEVNULL)
        except OSError as e:
            self._status, self._error = "error", f"xray failed to start: {e}"
            raise HTTPException(503, self._error) from e
        deadline = time.time() + 5.0
        ready = False
        while time.time() < deadline and self._proc.poll() is None:
            try:
                with socket.create_connection((PROXY_HOST, self._port), timeout=0.3):
                    ready = True
                    break
            except OSError:
                time.sleep(0.1)
        if not ready:
            self._status, self._error = "error", "xray proxy did not open its local port"
            self._stop_locked()
            raise HTTPException(503, self._error)
        self._status, self._error, self._healthy = "running", "", True
        threading.Thread(target=self._health_loop, name="vpn-proxy-health",
                       daemon=True).start()

    def _health_loop(self) -> None:
        while True:
            time.sleep(30)
            with self._lock:
                proc, port = self._proc, self._port
                if proc is None or proc.poll() is not None:
                    self._healthy = False
                    if self._status == "running":
                        self._status = "stopped"
                    return
            ok = self._probe(port)
            with self._lock:
                if self._proc is not proc:
                    return
                self._healthy = ok
                self._status = ("running" if ok else
                               "degraded" if self._status == "running" else self._status)

    @staticmethod
    def _probe(port: int) -> bool:
        try:
            r = subprocess.run(
                ["curl", "-sS", "-m", "8", "-x", f"http://{PROXY_HOST}:{port}",
                 "-o", os.devnull, "-w", "%{http_code}",
                 "https://www.cloudflare.com/cdn-cgi/trace"],
                capture_output=True, text=True, timeout=12)
            return r.returncode == 0 and (r.stdout or "").strip() == "200"
        except Exception:
            return False

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc, self._healthy = None, False
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._config_dir:
            shutil.rmtree(self._config_dir, ignore_errors=True)
            self._config_dir = ""


vpn_proxy = VpnProxyManager()
