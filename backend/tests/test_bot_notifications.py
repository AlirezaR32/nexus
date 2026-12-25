"""Notification monitor behaviour: thresholds, recovery, VPN pause and the
download-failure path. Uses a fresh NotificationMonitor per test so state never
leaks between tests.

All `app.*` imports live inside the test bodies: importing at module level
could bind modules compiled before the test workspace env vars exist.
"""
from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def sc(client):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    return client


@pytest.fixture(autouse=True)
def _env_and_db(workspace, client):
    """Ensure the test env vars are set and the schema exists before any test
    imports app modules, including tests that never call the API."""
    yield


def _snapshot(cpu: float, mem: float):
    return {"cpu": {"percent": cpu}, "mem": {"percent": mem}}


def test_threshold_fires_once_then_recovers(workspace, monkeypatch):
    from app.adapters import system
    from app.telegram import service
    from app.telegram.monitor import NotificationMonitor

    # pin the cpu rule: other tests may have changed the persisted threshold
    service.save_notification_rules({"cpu": {"threshold": 90, "cooldown_s": 0}})
    monkeypatch.setattr(system, "snapshot", lambda: _snapshot(96.0, 30.0))
    key = "cpu:threshold"

    def open_alerts():
        return [n for n in service.list_notifications(100)
                if n["dedup_key"] == key and not n["recovered_at"]]

    mon = NotificationMonitor()
    mon._check_host()
    assert len(open_alerts()) == 1, "crossing the threshold must emit one alert"

    # a second tick must NOT spam another alert (active flag + dedup)
    mon._check_host()
    assert len(open_alerts()) == 1

    # recovery only happens once the value drops below threshold - 5
    monkeypatch.setattr(system, "snapshot", lambda: _snapshot(87.0, 30.0))
    mon._check_host()
    assert len(open_alerts()) == 1, "87% is inside the hysteresis band"

    monkeypatch.setattr(system, "snapshot", lambda: _snapshot(40.0, 30.0))
    mon._check_host()
    assert open_alerts() == [], "the alert must be closed after recovery"

    rows = [n for n in service.list_notifications(100) if n["kind"] == "cpu"]
    assert any(":recovery" in n["dedup_key"] for n in rows), \
        "a recovery message must be posted"


def test_vpn_outage_pauses_vpn_downloads(workspace, monkeypatch):
    from app.telegram import service
    from app.telegram.monitor import NotificationMonitor

    emitted = []
    monkeypatch.setattr(service, "emit_notification",
                        lambda kind, title, message, **kw: emitted.append(kind) or {"id": 1})
    monkeypatch.setattr(service, "recover_notification",
                        lambda *a, **kw: None)

    # fake aria2 with one active VPN download and one direct download
    sent = []
    monkeypatch.setattr("app.routers.downloads._rpc",
                        lambda method, params=None, timeout=12: sent.append(method) or "gid")

    class FakeQueueItem(dict):
        pass

    monkeypatch.setattr("app.routers.downloads._queue", lambda: [
        {"gid": "vpn-1", "route": "vpn", "status": "active"},
        {"gid": "direct-1", "route": "direct", "status": "active"},
    ])

    # external proxy mode reports healthy until we force it down
    class DownProxy:
        def status(self):
            return {"configured": True, "healthy": False, "status": "error"}

    mon = NotificationMonitor()
    monkeypatch.setattr("app.telegram.monitor.vpn_proxy", DownProxy())
    mon._check_vpn()

    assert "vpn_down" in emitted, "a VPN outage must raise a notification"
    # only the VPN download is paused; direct keeps running untouched
    assert sent == ["aria2.pause"], sent
    assert mon._vpn_down is True

    # recovery: healthy again -> recovery notification, no further pauses
    sent.clear()
    emitted.clear()

    class UpProxy:
        def status(self):
            return {"configured": True, "healthy": True, "status": "running"}

    monkeypatch.setattr("app.telegram.monitor.vpn_proxy", UpProxy())
    monkeypatch.setattr(service, "emit_notification",
                        lambda kind, title, message, **kw: emitted.append(kind) or {"id": 2})
    mon._check_vpn()
    assert emitted == [], "healthy status must not raise alerts"
    assert sent == []
    assert mon._vpn_down is False


def test_unconfigured_vpn_never_alerts(workspace, monkeypatch):
    from app.telegram import service
    from app.telegram.monitor import NotificationMonitor

    emitted = []
    monkeypatch.setattr(service, "emit_notification",
                        lambda kind, title, message, **kw: emitted.append(kind) or {"id": 1})

    class Unconfigured:
        def status(self):
            return {"configured": False, "healthy": False, "status": "unconfigured"}

    mon = NotificationMonitor()
    monkeypatch.setattr("app.telegram.monitor.vpn_proxy", Unconfigured())
    mon._check_vpn()
    assert emitted == []
    assert mon._vpn_down is False


def test_download_events_fire_notifications(sc, monkeypatch):
    from app.telegram import service
    from app.telegram.monitor import NotificationMonitor

    seen = {}
    monkeypatch.setattr(service, "emit_notification",
                        lambda kind, title, message, **kw: seen.setdefault(kind, (title, message)) or {"id": 1})
    monkeypatch.setattr("app.routers.downloads._rpc", lambda *a, **kw: None)
    monkeypatch.setattr("app.routers.downloads._queue", lambda: [
        {"gid": "dl-ok", "name": "movie.mkv", "status": "complete", "error": None},
        {"gid": "dl-bad", "name": "series.mkv", "status": "error", "error": "HTTP 403"},
    ])

    mon = NotificationMonitor()
    mon._check_downloads()
    assert seen.get("download_complete", ("", ""))[0] == "Download finished"
    assert "movie.mkv" in seen["download_complete"][1]
    assert seen["download_failed"][1].endswith("HTTP 403")

    # same state again -> no new notifications (state tracked per gid)
    seen.clear()
    mon._check_downloads()
    assert seen == {}

    # a state change back to active, then error again, re-alerts
    monkeypatch.setattr("app.routers.downloads._queue", lambda: [
        {"gid": "dl-bad", "name": "series.mkv", "status": "active", "error": None}])
    mon._check_downloads()
    monkeypatch.setattr("app.routers.downloads._queue", lambda: [
        {"gid": "dl-bad", "name": "series.mkv", "status": "error", "error": "HTTP 500"}])
    mon._check_downloads()
    assert seen.get("download_failed", ("", ""))[1].endswith("HTTP 500")


def test_disabled_rule_suppresses_notifications(workspace, monkeypatch):
    from app.telegram import service

    service.save_notification_rules({"vpn_down": {"enabled": False}})
    try:
        emitted = []
        monkeypatch.setattr(service, "emit_notification",
                            lambda kind, title, message, **kw: emitted.append(kind) or {"id": 1})
        # a disabled rule yields no rule object, so monitors stay silent
        assert service._rule_for("vpn_down") is None
        assert emitted == []
    finally:
        service.save_notification_rules({"vpn_down": {"enabled": True}})
