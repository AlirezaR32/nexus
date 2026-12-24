"""Notification monitor: host, service, download, VPN and agent events."""
from __future__ import annotations

import shutil
import threading

from sqlalchemy import select

from .. import config
from ..db import SessionLocal
from ..models import AgentEvent, ServiceCache
from . import service
from .vpnproxy import vpn_proxy


class NotificationMonitor:
    def __init__(self) -> None:
        self._active = {}
        self._services = {}
        self._downloads = {}
        self._last_agent_event = 0
        self._vpn_down = False
        self._stop = threading.Event()
        self._thread = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop,
                                     name="nexus-notifications", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        self._stop.wait(20)
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self._stop.wait(30)

    def tick(self) -> None:
        self._check_host()
        self._check_services()
        self._check_downloads()
        self._check_vpn()
        self._check_agent_errors()

    def _check_host(self) -> None:
        try:
            from ..adapters import system
            snap = system.snapshot()
            cpu = float((snap.get("cpu") or {}).get("percent") or 0)
            mem = float((snap.get("mem") or {}).get("percent") or 0)
        except Exception:
            return
        self._threshold("cpu", cpu, "High CPU usage", f"CPU is at {cpu:.0f}%")
        self._threshold("memory", mem, "High memory usage", f"Memory is at {mem:.0f}%")
        try:
            usage = shutil.disk_usage(str(config.DATA_DIR))
            percent = (usage.used / usage.total * 100.0) if usage.total else 0
        except OSError:
            return
        self._threshold("disk", percent, "Disk almost full",
                        f"{config.DATA_DIR} is at {percent:.0f}% "
                        f"({usage.free // 2**20} MiB free)")

    def _threshold(self, kind, value, title, message) -> None:
        rule = service.notification_rules().get(kind) or {}
        threshold = float(rule.get("threshold", 90))
        key = f"{kind}:threshold"
        if value >= threshold:
            if not self._active.get(key):
                self._active[key] = True
                service.emit_notification(kind, title, message, dedup_key=key)
        elif self._active.get(key) and value <= max(0, threshold - 5):
            self._active[key] = False
            service.recover_notification(
                key, kind, f"{title} — recovered",
                f"{message.split(' is at ')[0]} is back to {value:.0f}%.")

    def _check_services(self) -> None:
        with SessionLocal() as db:
            rows = db.scalars(select(ServiceCache)).all()
            current = {r.unit: (r.active or "unknown") for r in rows}
        for unit, state in current.items():
            previous = self._services.get(unit)
            if previous == "active" and state in ("inactive", "failed"):
                service.emit_notification("service_down", "Service stopped",
                                        f"{unit} is {state}", dedup_key=f"service:{unit}")
            elif previous in ("inactive", "failed") and state == "active":
                service.recover_notification(f"service:{unit}", "service_down",
                                           "Service recovered", f"{unit} is active again")
        self._services = current

    def _check_downloads(self) -> None:
        try:
            from ..routers.downloads import _queue
            items = _queue()
        except Exception:
            return
        for item in items:
            gid, status = item.get("gid") or "", item.get("status") or ""
            if not gid:
                continue
            if self._downloads.get(gid) != status:
                if status == "complete":
                    service.emit_notification(
                        "download_complete", "Download finished",
                        f"{item.get('name') or gid} completed.",
                        dedup_key=f"download:{gid}:complete")
                elif status == "error":
                    service.emit_notification(
                        "download_failed", "Download failed",
                        f"{item.get('name') or gid}: {item.get('error') or 'unknown error'}",
                        dedup_key=f"download:{gid}:error")
            self._downloads[gid] = status

    def _check_vpn(self) -> None:
        status = vpn_proxy.status()
        if not status.get("configured"):
            return
        healthy = bool(status.get("healthy"))
        if not healthy and not self._vpn_down:
            self._vpn_down = True
            service.emit_notification(
                "vpn_down", "VPN proxy down",
                "VPN-routed downloads are paused and will not fall back to direct.",
                dedup_key="vpn:proxy")
            self._pause_vpn_downloads()
        elif healthy and self._vpn_down:
            self._vpn_down = False
            service.recover_notification("vpn:proxy", "vpn_down",
                                        "VPN proxy recovered",
                                        "VPN routing is available again.")

    @staticmethod
    def _pause_vpn_downloads() -> None:
        try:
            from ..routers.downloads import _queue, _rpc
            for item in _queue():
                if item.get("route") == "vpn" and item.get("status") in ("active", "waiting"):
                    try:
                        _rpc("aria2.pause", [item["gid"]])
                    except Exception:
                        pass
        except Exception:
            pass

    def _check_agent_errors(self) -> None:
        with SessionLocal() as db:
            rows = db.scalars(select(AgentEvent).where(
                AgentEvent.kind == "error",
                AgentEvent.id > self._last_agent_event
            ).order_by(AgentEvent.id).limit(20)).all()
            for row in rows:
                self._last_agent_event = max(self._last_agent_event, row.id)
                service.emit_notification(
                    "agent_error", "Agent error",
                    f"{row.agent_key or 'agent'}: {row.message[:200]}",
                    dedup_key=f"agent_error:{row.id}")


monitor = NotificationMonitor()
