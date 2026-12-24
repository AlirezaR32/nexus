"""Shared Telegram/notification/download services (single source of truth)."""
from __future__ import annotations

import datetime as dt
import json
import queue
import secrets
import threading
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select

from ..adapters import providers
from ..db import SessionLocal, new_token, now
from ..models import ApprovalRequest, Setting, User
from .models import (AgentRequest, Notification, TelegramLinkCode, TelegramUser)

ALL_PERMISSIONS = ("status", "downloads", "queue", "vpn", "agent",
                   "notifications", "settings")
ROLE_PERMISSIONS = {"admin": set(ALL_PERMISSIONS),
                   "operator": set(ALL_PERMISSIONS),
                   "viewer": {"status", "notifications"}}
DEFAULT_RULES: dict[str, dict] = {
    "cpu": {"enabled": True, "channels": ["inapp", "telegram"], "level": "warning",
            "threshold": 90, "cooldown_s": 300},
    "memory": {"enabled": True, "channels": ["inapp", "telegram"], "level": "warning",
               "threshold": 90, "cooldown_s": 300},
    "disk": {"enabled": True, "channels": ["inapp", "telegram"], "level": "critical",
             "threshold": 90, "cooldown_s": 900},
    "service_down": {"enabled": True, "channels": ["inapp", "telegram"],
                    "level": "warning", "cooldown_s": 300},
    "download_complete": {"enabled": True, "channels": ["inapp", "telegram"],
                         "level": "info", "cooldown_s": 0},
    "download_failed": {"enabled": True, "channels": ["inapp", "telegram"],
                       "level": "warning", "cooldown_s": 60},
    "vpn_down": {"enabled": True, "channels": ["inapp", "telegram"],
                 "level": "critical", "cooldown_s": 300},
    "vpn_up": {"enabled": True, "channels": ["inapp", "telegram"], "level": "info",
               "cooldown_s": 0},
    "agent_error": {"enabled": True, "channels": ["inapp", "telegram"],
                   "level": "warning", "cooldown_s": 300},
}


def get_setting(key: str, default: str = "") -> str:
    with SessionLocal() as db:
        row = db.get(Setting, key)
        return row.value if row is not None else default


def set_setting(key: str, value: str) -> None:
    with SessionLocal() as db:
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=str(value)[:2000]))
        else:
            row.value = str(value)[:2000]
        db.commit()


def get_json(key: str, default: Any) -> Any:
    raw = get_setting(key, "")
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def set_json(key: str, value: Any) -> None:
    set_setting(key, json.dumps(value, ensure_ascii=False))


def bot_enabled() -> bool:
    return get_setting("telegram.enabled", "0") == "1"


def bot_token() -> str:
    encrypted = get_setting("telegram.bot_token", "")
    if not encrypted:
        return ""
    try:
        return providers.decrypt(encrypted)
    except Exception:
        return ""


def set_bot_token(token: str) -> None:
    set_setting("telegram.bot_token", providers.encrypt(token) if token else "")


def token_hint(token: str) -> str:
    if not token:
        return ""
    return f"{token.split(':', 1)[0]}:…" if ":" in token else token[:6] + "…"


def default_download_route() -> str:
    value = get_setting("telegram.default_download_route", "direct")
    return value if value in ("direct", "vpn") else "direct"


def parse_permissions(raw: str | None) -> dict:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {k: bool(data.get(k, False)) for k in ALL_PERMISSIONS}


def permissions_for_role(role: str) -> dict:
    allowed = ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["viewer"])
    return {k: k in allowed for k in ALL_PERMISSIONS}


def upsert_telegram_user(telegram_user_id: str, chat_id: str,
                         display_name: str = "", username: str = "") -> TelegramUser:
    with SessionLocal() as db:
        row = db.scalar(select(TelegramUser).where(
            TelegramUser.telegram_user_id == str(telegram_user_id)))
        if row is None:
            row = TelegramUser(telegram_user_id=str(telegram_user_id),
                              chat_id=str(chat_id), status="pending")
            db.add(row)
        row.chat_id = str(chat_id) or row.chat_id
        row.display_name = (display_name or row.display_name)[:128]
        if username:
            row.username = username.lstrip("@")[:64]
        row.last_seen_at = now()
        db.commit()
        return row


def telegram_user(telegram_user_id: str) -> TelegramUser | None:
    with SessionLocal() as db:
        return db.scalar(select(TelegramUser).where(
            TelegramUser.telegram_user_id == str(telegram_user_id)))


def has_permission(row: TelegramUser | None, key: str) -> bool:
    if row is None or row.status != "active":
        return False
    return parse_permissions(row.permissions).get(key, False)


def create_link_code(nexus_user_id: int, ttl_s: int = 86400,
                     created_by: str = "") -> str:
    with SessionLocal() as db:
        if db.get(User, nexus_user_id) is None:
            raise HTTPException(404, "NEXUS user not found")
        for _ in range(20):
            code = secrets.token_hex(4).upper()
            if db.get(TelegramLinkCode, code) is None:
                db.add(TelegramLinkCode(
                    code=code, nexus_user_id=nexus_user_id,
                    created_by=created_by[:64],
                    expires_at=now() + dt.timedelta(seconds=max(60, ttl_s))))
                db.commit()
                return code
    raise HTTPException(500, "Could not allocate a link code")


def link_telegram_user(code: str, telegram_user_id: str, chat_id: str,
                       display_name: str = "", username: str = "") -> TelegramUser:
    with SessionLocal() as db:
        row = db.get(TelegramLinkCode, (code or "").strip().upper())
        if row is None or row.used or row.expires_at <= now():
            raise HTTPException(400, "Invalid or expired link code")
        user = db.get(User, row.nexus_user_id)
        if user is None or not user.active:
            raise HTTPException(403, "NEXUS account is disabled")
        tu = db.scalar(select(TelegramUser).where(
            TelegramUser.telegram_user_id == str(telegram_user_id)))
        if tu is None:
            tu = TelegramUser(telegram_user_id=str(telegram_user_id),
                              chat_id=str(chat_id))
            db.add(tu)
        tu.chat_id = str(chat_id)
        tu.display_name = (display_name or tu.display_name)[:128]
        tu.username = (username or tu.username).lstrip("@")[:64]
        tu.nexus_user_id = user.id
        tu.status = "active"
        tu.permissions = json.dumps(
            permissions_for_role(getattr(user, "role", "viewer")))
        tu.last_seen_at = now()
        row.used = True
        db.commit()
        return tu


def list_telegram_users() -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(select(TelegramUser).order_by(TelegramUser.id)).all()
        users = {u.id: u.username for u in db.scalars(select(User)).all()}
        return [{"id": r.id, "telegram_user_id": r.telegram_user_id,
                 "chat_id": r.chat_id, "nexus_user_id": r.nexus_user_id,
                 "nexus_username": users.get(r.nexus_user_id, ""),
                 "display_name": r.display_name, "username": r.username,
                 "status": r.status,
                 "permissions": parse_permissions(r.permissions),
                 "created_at": r.created_at.isoformat() if r.created_at else None,
                 "last_seen_at": r.last_seen_at.isoformat() if r.last_seen_at else None}
                for r in rows]


def set_telegram_status(telegram_user_id: str, status: str) -> None:
    with SessionLocal() as db:
        row = db.scalar(select(TelegramUser).where(
            TelegramUser.telegram_user_id == str(telegram_user_id)))
        if row is None:
            raise HTTPException(404, "Telegram user not found")
        row.status = status if status in ("active", "revoked", "pending") else "revoked"
        db.commit()


def set_permissions(telegram_user_id: str, permissions: dict) -> None:
    clean = {k: bool(permissions.get(k, False)) for k in ALL_PERMISSIONS}
    with SessionLocal() as db:
        row = db.scalar(select(TelegramUser).where(
            TelegramUser.telegram_user_id == str(telegram_user_id)))
        if row is None:
            raise HTTPException(404, "Telegram user not found")
        row.permissions = json.dumps(clean)
        db.commit()


def notification_rules() -> dict:
    stored = get_json("telegram.notification_rules", {})
    rules = {k: dict(v) for k, v in DEFAULT_RULES.items()}
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in rules and isinstance(value, dict):
                rules[key].update(value)
    return rules


def save_notification_rules(rules: dict) -> dict:
    clean = {}
    for key, value in rules.items():
        if key not in DEFAULT_RULES or not isinstance(value, dict):
            continue
        base = dict(DEFAULT_RULES[key])
        for field in ("enabled", "channels", "level", "threshold", "cooldown_s"):
            if field in value:
                base[field] = value[field]
        base["enabled"] = bool(base.get("enabled", True))
        base["cooldown_s"] = max(0, int(base.get("cooldown_s", 0)))
        base["channels"] = [c for c in base.get("channels", [])
                           if c in ("inapp", "telegram")] or ["inapp"]
        clean[key] = base
    set_json("telegram.notification_rules", clean)
    return notification_rules()


def _rule_for(kind: str) -> dict | None:
    rule = notification_rules().get(kind)
    if not rule or not rule.get("enabled", True):
        return None
    return rule


def emit_notification(kind: str, title: str, message: str, *,
                      level: str | None = None,
                      channels: list[str] | None = None,
                      dedup_key: str = "",
                      cooldown_s: int | None = None) -> dict | None:
    rule = _rule_for(kind)
    if rule is None:
        return None
    level = level or rule.get("level", "info")
    channels = channels or rule.get("channels", ["inapp"])
    cooldown = rule.get("cooldown_s", 0) if cooldown_s is None else cooldown_s
    if dedup_key and cooldown:
        with SessionLocal() as db:
            last = db.scalar(select(Notification).where(
                Notification.dedup_key == dedup_key,
                Notification.recovered_at.is_(None)
            ).order_by(Notification.created_at.desc()))
            if last and last.created_at and last.created_at > now() - dt.timedelta(seconds=cooldown):
                return None
    with SessionLocal() as db:
        row = Notification(kind=kind[:48], level=level[:16], title=title[:160],
                         message=message[:4000],
                         channel="both" if "telegram" in channels else "inapp",
                         dedup_key=dedup_key[:128])
        db.add(row)
        db.commit()
        db.refresh(row)
        payload = {"id": row.id, "kind": row.kind, "level": row.level,
                   "title": row.title, "message": row.message,
                   "created_at": row.created_at.isoformat() if row.created_at else None}
    if "telegram" in channels:
        try:
            from .bot import get_bot
            bot = get_bot()
            if bot is not None:
                bot.broadcast(f"*{title}*\n{message}", permission="notifications")
        except Exception:
            pass
    return payload


def recover_notification(dedup_key: str, kind: str, title: str, message: str) -> None:
    with SessionLocal() as db:
        row = db.scalar(select(Notification).where(
            Notification.dedup_key == dedup_key,
            Notification.recovered_at.is_(None)
        ).order_by(Notification.created_at.desc()))
        if row is not None:
            row.recovered_at = now()
            db.commit()
    rule = _rule_for(kind)
    emit_notification(kind, title, message, level="info",
                     channels=rule.get("channels", ["inapp"]) if rule else ["inapp"],
                     dedup_key=dedup_key + ":recovery", cooldown_s=0)


def list_notifications(limit: int = 100, unread_only: bool = False) -> list[dict]:
    with SessionLocal() as db:
        stmt = select(Notification).order_by(
            Notification.created_at.desc()).limit(max(1, min(500, limit)))
        if unread_only:
            stmt = stmt.where(Notification.read.is_(False))
        rows = db.scalars(stmt).all()
        return [{"id": r.id, "kind": r.kind, "level": r.level, "title": r.title,
                 "message": r.message, "read": r.read, "dedup_key": r.dedup_key,
                 "created_at": r.created_at.isoformat() if r.created_at else None,
                 "recovered_at": r.recovered_at.isoformat() if r.recovered_at else None}
                for r in rows]


def mark_notifications_read(ids: list[int] | None = None) -> int:
    with SessionLocal() as db:
        stmt = select(Notification).where(Notification.read.is_(False))
        if ids:
            stmt = stmt.where(Notification.id.in_(ids))
        rows = db.scalars(stmt).all()
        for row in rows:
            row.read = True
        db.commit()
        return len(rows)


AGENT_QUEUE: "queue.Queue[str]" = queue.Queue()
_agent_notifier = None
_agent_lock = threading.Lock()
_agent_started = False


def set_agent_notifier(callback) -> None:
    global _agent_notifier
    _agent_notifier = callback


def start_agent_worker() -> None:
    global _agent_started
    with _agent_lock:
        if _agent_started:
            return
        _agent_started = True
    threading.Thread(target=_agent_worker, name="telegram-agent", daemon=True).start()


def submit_agent_request(telegram_user_id: str, chat_id: str, prompt: str) -> AgentRequest:
    with SessionLocal() as db:
        row = AgentRequest(id=new_token()[:24],
                          telegram_user_id=str(telegram_user_id),
                          chat_id=str(chat_id), prompt=prompt[:8000], status="queued")
        db.add(row)
        db.commit()
        db.refresh(row)
        request_id = row.id
    AGENT_QUEUE.put(request_id)
    return row


def cancel_agent_request(request_id: str, telegram_user_id: str) -> dict:
    with SessionLocal() as db:
        row = db.get(AgentRequest, request_id)
        if row is None or row.telegram_user_id != str(telegram_user_id):
            raise HTTPException(404, "Request not found")
        if row.status in ("done", "failed", "cancelled"):
            return {"ok": True, "status": row.status}
        if row.status == "queued":
            row.status = "cancelled"
            row.error = "cancelled before start"
            row.finished_at = now()
            db.commit()
            return {"ok": True, "status": "cancelled"}
        row.status = "cancel_requested"
        db.commit()
        return {"ok": True, "status": "cancel_requested",
                "note": "the running CLI cannot be killed; cancellation is recorded"}


def _agent_worker() -> None:
    while True:
        request_id = AGENT_QUEUE.get()
        try:
            _run_agent_request(request_id)
        except Exception:
            pass
        finally:
            AGENT_QUEUE.task_done()


def _run_agent_request(request_id: str) -> None:
    from ..adapters import ai as ai_adapter
    from ..routers.approvals import classify
    with SessionLocal() as db:
        row = db.get(AgentRequest, request_id)
        if row is None or row.status != "queued":
            return
        prompt, chat_id = row.prompt, row.chat_id
        row.status = "running"
        row.updated_at = now()
        db.commit()
    try:
        out = ai_adapter.chat(prompt)
    except Exception as e:
        out = {"reply": f"Agent failed: {e}", "commands": [], "ok": False}
    approval_ids = []
    with SessionLocal() as db:
        row = db.get(AgentRequest, request_id)
        if row is None:
            return
        if row.status == "cancel_requested":
            row.status = "cancelled"
            row.error = "cancelled"
            row.finished_at = now()
            db.commit()
            return
        for command in out.get("commands") or []:
            approval = ApprovalRequest(
                agent="telegram", operation="agent", target=prompt[:128],
                command=command, risk=classify("agent", "telegram", command),
                status="pending", requested_by=f"telegram:{row.telegram_user_id}")
            db.add(approval)
            db.flush()
            approval_ids.append(approval.id)
        row.status = "done" if out.get("ok", True) else "failed"
        row.reply = (out.get("reply") or "")[:8000]
        row.error = "" if out.get("ok", True) else "agent returned an error"
        row.approval_ids = json.dumps(approval_ids)
        row.updated_at = now()
        row.finished_at = now()
        db.commit()
        reply = row.reply
    if _agent_notifier is not None:
        try:
            _agent_notifier(chat_id, reply, approval_ids)
        except Exception:
            pass


def agent_history(telegram_user_id: str, limit: int = 10) -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(select(AgentRequest).where(
            AgentRequest.telegram_user_id == str(telegram_user_id)
        ).order_by(AgentRequest.created_at.desc()).limit(
            max(1, min(50, limit)))).all()
        return [{"id": r.id, "prompt": r.prompt[:300], "status": r.status,
                 "reply": (r.reply or "")[:500], "error": r.error,
                 "approval_ids": json.loads(r.approval_ids or "[]"),
                 "created_at": r.created_at.isoformat() if r.created_at else None}
                for r in rows]


def decide_agent_approval(request_id: int, approve: bool, decided_by: str) -> dict:
    from ..routers import approvals as approvals_router
    with SessionLocal() as db:
        row = db.get(ApprovalRequest, request_id)
        if row is None:
            raise HTTPException(404, "Approval not found")
        if row.status != "pending":
            raise HTTPException(409, f"already {row.status}")
        if not approve:
            row.status = "rejected"
            row.decided_by = decided_by[:64]
            row.decided_at = now()
            db.commit()
            return {"ok": True, "status": "rejected"}
        row.status = "approved"
        row.decided_by = decided_by[:64]
        row.decided_at = now()
    ok, output = approvals_router._execute(row)
    with SessionLocal() as db:
        row = db.get(ApprovalRequest, request_id)
        row.status = "executed" if ok else "failed"
        row.executed_at = now()
        row.result = output[:4000]
        row.ok = ok
        db.commit()
        return {"ok": ok, "status": row.status, "result": row.result}
