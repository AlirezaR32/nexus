"""Telegram admin API: token lifecycle, linking, permissions, rules, inbox."""
from __future__ import annotations

import datetime as dt

import pytest


@pytest.fixture(scope="module")
def sc(client):
    assert client.post("/api/auth/login", json={
        "username": "admin", "password": "test-admin-password"}).status_code == 200
    return client


def _fresh_code(sc, nexus_user_id: int = 1, ttl_s: int = 86400) -> str:
    r = sc.post("/api/telegram/codes", json={"nexus_user_id": nexus_user_id,
                                             "ttl_s": ttl_s})
    assert r.status_code == 200, r.text
    return r.json()["code"]


def test_status_requires_authentication(client):
    client.cookies.clear()  # other modules may leave an admin session behind
    assert client.get("/api/telegram/status").status_code == 401


def test_token_lifecycle(sc, client, monkeypatch):
    from app.telegram.bot import TelegramApi
    from app.telegram import service

    def fake_get_me(self):
        return {"username": "nexus_test_bot", "first_name": "Nexus Test"}

    monkeypatch.setattr(TelegramApi, "get_me", fake_get_me)
    token = "123456789:AAfake-token-for-tests-only"
    r = sc.post("/api/telegram/token", json={"token": token})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == "nexus_test_bot"
    assert body["token_hint"].startswith("123456789:")

    status = sc.get("/api/telegram/status").json()
    assert status["configured"] is True
    assert status["enabled"] is True
    assert status["username"] == "nexus_test_bot"
    # the raw token must never appear anywhere in the status payload
    assert token not in str(status)

    r = sc.post("/api/telegram/enable", json={"enabled": False})
    assert r.status_code == 200
    assert service.bot_enabled() is False
    r = sc.post("/api/telegram/enable", json={"enabled": True})
    assert r.status_code == 200

    r = sc.post("/api/telegram/test")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_link_code_lifecycle(sc, client):
    from app.db import SessionLocal, now
    from app.telegram import service
    from app.telegram.models import TelegramLinkCode

    # unknown NEXUS user -> 404
    r = sc.post("/api/telegram/codes", json={"nexus_user_id": 987654})
    assert r.status_code == 404

    code = _fresh_code(sc)
    assert len(code) == 8

    listed = sc.get("/api/telegram/codes").json()["codes"]
    assert any(c["code"] == code and not c["used"] and not c["expired"] for c in listed)

    row = service.link_telegram_user(code, "900001", "900001",
                                     display_name="Ali", username="ali_tg")
    assert row.status == "active"
    assert row.nexus_user_id == 1

    # a code can be used exactly once
    with pytest.raises(Exception):
        service.link_telegram_user(code, "900002", "900002")

    # expired codes are refused
    expired = _fresh_code(sc)
    with SessionLocal() as db:
        row = db.get(TelegramLinkCode, expired)
        row.expires_at = now() - dt.timedelta(seconds=5)
        db.commit()
    with pytest.raises(Exception):
        service.link_telegram_user(expired, "900003", "900003")

    # deleting a code works
    fresh = _fresh_code(sc)
    r = sc.delete(f"/api/telegram/codes/{fresh}")
    assert r.status_code == 200
    with SessionLocal() as db:
        assert db.get(TelegramLinkCode, fresh) is None


def test_linked_user_permissions(sc):
    from app.telegram import service

    service.upsert_telegram_user("900010", "900010", "Pending Person", "pending_tg")
    pending = service.telegram_user("900010")
    assert pending.status == "pending"
    # a pending user has no effective permissions at all
    assert all(not service.has_permission(pending, k) for k in service.ALL_PERMISSIONS)

    code = _fresh_code(sc)
    service.link_telegram_user(code, "900010", "900010", username="pending_tg")
    active = service.telegram_user("900010")
    assert active.status == "active"
    # admin-linked accounts inherit the admin permission set
    assert all(service.has_permission(active, k) for k in service.ALL_PERMISSIONS)

    # narrowing permissions is honored immediately
    narrowed = {k: (k in ("status", "notifications")) for k in service.ALL_PERMISSIONS}
    r = sc.post("/api/telegram/users/900010/permissions", json={"permissions": narrowed})
    assert r.status_code == 200
    active = service.telegram_user("900010")
    assert service.has_permission(active, "status")
    assert not service.has_permission(active, "downloads")

    # revoke kills every permission
    r = sc.post("/api/telegram/users/900010/status", json={"status": "revoked"})
    assert r.status_code == 200
    assert not service.has_permission(service.telegram_user("900010"), "status")


def test_notification_rules_roundtrip(sc):
    r = sc.get("/api/telegram/notification-rules")
    assert r.status_code == 200
    rules = r.json()["rules"]
    assert set(rules) >= {"cpu", "memory", "disk", "service_down", "download_complete",
                          "download_failed", "vpn_down", "vpn_up", "agent_error"}
    assert rules["disk"]["level"] == "critical"

    r = sc.post("/api/telegram/notification-rules", json={"rules": {
        "cpu": {"threshold": 42, "cooldown_s": 12, "channels": ["telegram"]},
        "bogus": {"enabled": False},          # unknown keys are dropped
    }})
    assert r.status_code == 200
    saved = r.json()["rules"]
    assert saved["cpu"]["threshold"] == 42
    assert saved["cpu"]["cooldown_s"] == 12
    assert saved["cpu"]["channels"] == ["telegram"]
    assert "bogus" not in saved
    # the other fields of cpu keep their defaults
    assert saved["cpu"]["level"] == "warning"


def test_notifications_inbox_flow(sc):
    from app.telegram import service

    payload = service.emit_notification(
        "download_complete", "Download finished", "test-file.mkv completed.",
        dedup_key="")
    assert payload is not None

    feed = sc.get("/api/telegram/notifications?limit=20").json()
    assert any(n["id"] == payload["id"] for n in feed["notifications"])
    assert feed["unread"] >= 1

    unread_only = sc.get("/api/telegram/notifications?unread=true").json()
    assert any(n["id"] == payload["id"] and not n["read"]
               for n in unread_only["notifications"])

    r = sc.post("/api/telegram/notifications/read", json={"ids": [payload["id"]]})
    assert r.status_code == 200 and r.json()["read"] >= 1
    after = sc.get("/api/telegram/notifications?unread=true").json()
    assert not any(n["id"] == payload["id"] for n in after["notifications"])


def test_dedup_cooldown_and_recovery(sc):
    from app.telegram import service

    key = "cpu:threshold:test-dedup"
    first = service.emit_notification("cpu", "High CPU", "CPU is at 95%",
                                      dedup_key=key)
    assert first is not None
    # same key inside the cooldown window is suppressed
    second = service.emit_notification("cpu", "High CPU", "CPU is at 96%",
                                       dedup_key=key)
    assert second is None

    # recovery closes the open alert and posts a recovery message
    service.recover_notification(key, "cpu", "High CPU — recovered",
                                 "CPU is back to 40%.")
    rows = [n for n in service.list_notifications(50) if n["kind"] == "cpu"]
    assert any(n["title"].endswith("— recovered") for n in rows)

    # after recovery a new open alert with the same key is allowed again
    third = service.emit_notification("cpu", "High CPU", "CPU is at 97%",
                                      dedup_key=key)
    assert third is not None


def test_agent_request_lands_in_approval_queue(sc, client, monkeypatch):
    import json

    from app.adapters import ai as ai_adapter
    from app.db import SessionLocal
    from app.models import ApprovalRequest
    from app.telegram import service
    from app.telegram.models import AgentRequest

    def fake_chat(prompt):
        return {"reply": "Here is my plan.", "commands": ["echo hi"], "ok": True}

    monkeypatch.setattr(ai_adapter, "chat", fake_chat)

    row = service.submit_agent_request("900010", "900010", "restart aria2 please")
    service._run_agent_request(row.id)

    with SessionLocal() as db:
        fresh = db.get(AgentRequest, row.id)
        assert fresh.status == "done"
        assert fresh.reply == "Here is my plan."
        approval_ids = json.loads(fresh.approval_ids)
        assert len(approval_ids) == 1
        approval = db.get(ApprovalRequest, approval_ids[0])
        assert approval is not None
        assert approval.status == "pending"
        assert approval.agent == "telegram"
        assert approval.command == "echo hi"
        assert approval.requested_by == "telegram:900010"

    # rejecting the approval must not execute anything
    result = service.decide_agent_approval(approval_ids[0], False, "test-admin")
    assert result["status"] == "rejected"
    with SessionLocal() as db:
        assert db.get(ApprovalRequest, approval_ids[0]).status == "rejected"

    listed = client.get("/api/telegram/agent-requests").json()["requests"]
    assert any(r["id"] == row.id and r["status"] == "done" for r in listed)


def test_broadcast_respects_permissions(client, monkeypatch):
    from app.telegram import service

    # 900010 is revoked; give it active status WITHOUT notifications permission
    service.set_telegram_status("900010", "active")
    service.set_permissions("900010", {k: False for k in service.ALL_PERMISSIONS})

    sent = []

    class FakeApi:
        def send_message(self, chat_id, text, keyboard=None, parse_mode=None):
            sent.append((str(chat_id), text))

    from app.telegram.bot import get_bot
    bot = get_bot()
    original_api = bot._api
    bot._api = FakeApi()
    try:
        bot.broadcast("secret message", permission="notifications")
    finally:
        bot._api = original_api
    chat_ids = [c for c, _ in sent]
    # 900001 is an active admin-linked user WITH notifications permission:
    assert "900001" in chat_ids, "permitted users receive broadcasts"
    # 900010 is revoked and has no permissions: it must never receive anything
    assert "900010" not in chat_ids

    # revoke the permission on the remaining user -> broadcast reaches nobody
    service.set_permissions("900001", {k: False for k in service.ALL_PERMISSIONS})
    sent.clear()
    bot._api = FakeApi()
    try:
        bot.broadcast("second message", permission="notifications")
    finally:
        bot._api = original_api
    assert sent == []
