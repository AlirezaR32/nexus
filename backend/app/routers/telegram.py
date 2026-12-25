"""Telegram bot and notification administration API (NEXUS admin only)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import rbac
from ..audit import audit_action
from ..db import SessionLocal, now
from ..models import ApprovalRequest, User
from ..telegram import service
from ..telegram.bot import TelegramApi, get_bot
from ..telegram.models import (AgentRequest, Notification, TelegramLinkCode,
                               TelegramUser)
from ..telegram.vpnproxy import vpn_proxy

router = APIRouter(prefix="/api/telegram", tags=["telegram"],
                   dependencies=[Depends(rbac.viewer)])
admin = APIRouter(prefix="/api/telegram", tags=["telegram"],
                  dependencies=[Depends(rbac.admin)])


def _status() -> dict:
    status = get_bot().status()
    with SessionLocal() as db:
        unread = db.scalar(select(func.count()).select_from(Notification).where(
            Notification.read.is_(False))) or 0
        pending = db.scalar(select(func.count()).select_from(ApprovalRequest).where(
            ApprovalRequest.status == "pending")) or 0
    return {**status, "vpn": vpn_proxy.status(),
            "default_route": service.default_download_route(),
            "download_dir": service.get_setting("telegram.download_dir", ""),
            "notification_rules": service.notification_rules(),
            "notification_unread": unread, "pending_approvals": pending,
            "users": service.list_telegram_users(),
            "poller_alive": status.get("running", False)}


@router.get("/status")
def telegram_status():
    return _status()


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=256)


@admin.post("/token")
def set_token(body: TokenIn, request: Request):
    token = body.token.strip()
    me = TelegramApi(token).get_me()
    service.set_bot_token(token)
    service.set_setting("telegram.bot_username", me.get("username") or "")
    service.set_setting("telegram.bot_first_name", me.get("first_name") or "")
    service.set_setting("telegram.enabled", "1")
    service.set_setting("telegram.last_error", "")
    bot = get_bot()
    bot.stop()
    bot.start()
    audit_action(request, "telegram.token", target=me.get("username") or "bot",
                 detail="token rotated; value never logged")
    return {"ok": True, "username": me.get("username"),
            "first_name": me.get("first_name"),
            "token_hint": service.token_hint(token)}


@admin.post("/test")
def test_token(request: Request):
    token = service.bot_token()
    if not token:
        raise HTTPException(400, "Bot token is not configured")
    me = TelegramApi(token).get_me()
    audit_action(request, "telegram.test", target=me.get("username") or "")
    return {"ok": True, "username": me.get("username"), "first_name": me.get("first_name")}


class EnableIn(BaseModel):
    enabled: bool


@admin.post("/enable")
def enable(body: EnableIn, request: Request):
    if body.enabled and not service.bot_token():
        raise HTTPException(400, "Set a bot token first")
    service.set_setting("telegram.enabled", "1" if body.enabled else "0")
    bot = get_bot()
    bot.start() if body.enabled else bot.stop()
    audit_action(request, "telegram.enable", detail=str(body.enabled))
    return {"ok": True, "enabled": body.enabled}


@admin.post("/poller/restart")
def restart_poller(request: Request):
    bot = get_bot()
    bot.stop()
    bot.start()
    audit_action(request, "telegram.poller_restart")
    return bot.status()


@router.get("/users")
def users():
    return {"users": service.list_telegram_users()}


class StatusIn(BaseModel):
    status: str = Field(pattern="^(active|revoked|pending)$")


@admin.post("/users/{telegram_user_id}/status")
def user_status(telegram_user_id: str, body: StatusIn, request: Request):
    service.set_telegram_status(telegram_user_id, body.status)
    audit_action(request, "telegram.user_status", target=telegram_user_id,
                 detail=body.status)
    return {"ok": True, "status": body.status}


class PermissionsIn(BaseModel):
    permissions: dict


@admin.post("/users/{telegram_user_id}/permissions")
def user_permissions(telegram_user_id: str, body: PermissionsIn, request: Request):
    service.set_permissions(telegram_user_id, body.permissions)
    audit_action(request, "telegram.user_permissions", target=telegram_user_id)
    return {"ok": True, "permissions": body.permissions}


@admin.delete("/users/{telegram_user_id}")
def revoke_user(telegram_user_id: str, request: Request):
    service.set_telegram_status(telegram_user_id, "revoked")
    audit_action(request, "telegram.user_revoke", target=telegram_user_id)
    return {"ok": True, "status": "revoked"}


class CodeIn(BaseModel):
    nexus_user_id: int = Field(ge=1)
    ttl_s: int = Field(default=86400, ge=60, le=30 * 86400)


@admin.post("/codes")
def create_code(body: CodeIn, request: Request):
    code = service.create_link_code(
        body.nexus_user_id, body.ttl_s, getattr(request.state, "username", ""))
    audit_action(request, "telegram.code_create", target=str(body.nexus_user_id),
                 detail=f"ttl={body.ttl_s}")
    return {"ok": True, "code": code, "expires_in_s": body.ttl_s}


@admin.get("/codes")
def list_codes():
    with SessionLocal() as db:
        rows = db.scalars(select(TelegramLinkCode).order_by(
            TelegramLinkCode.created_at.desc()).limit(50)).all()
        users = {u.id: u.username for u in db.scalars(select(User)).all()}
        return {"codes": [{"code": r.code, "nexus_user_id": r.nexus_user_id,
                           "nexus_username": users.get(r.nexus_user_id, ""),
                           "created_by": r.created_by, "used": r.used,
                           "expired": r.expires_at <= now(),
                           "created_at": r.created_at.isoformat() if r.created_at else None,
                           "expires_at": r.expires_at.isoformat() if r.expires_at else None}
                          for r in rows]}


@admin.delete("/codes/{code}")
def delete_code(code: str, request: Request):
    with SessionLocal() as db:
        row = db.get(TelegramLinkCode, code.upper())
        if row is not None:
            db.delete(row)
            db.commit()
    audit_action(request, "telegram.code_delete", target=code)
    return {"ok": True}


@router.get("/notification-rules")
def get_rules():
    return {"rules": service.notification_rules()}


class RulesIn(BaseModel):
    rules: dict


@admin.post("/notification-rules")
def set_rules(body: RulesIn, request: Request):
    saved = service.save_notification_rules(body.rules)
    audit_action(request, "telegram.notification_rules",
                 detail=",".join(sorted(saved.keys())))
    return {"ok": True, "rules": saved}


@router.get("/notifications")
def notifications(limit: int = 100, unread: bool = False):
    return {"notifications": service.list_notifications(limit, unread),
            "unread": len(service.list_notifications(500, True))}


class ReadIn(BaseModel):
    ids: list[int] | None = None


@router.post("/notifications/read")
def read_notifications(body: ReadIn, request: Request):
    count = service.mark_notifications_read(body.ids)
    audit_action(request, "telegram.notifications_read", detail=str(count))
    return {"ok": True, "read": count}


@router.get("/agent-requests")
def agent_requests():
    with SessionLocal() as db:
        rows = db.scalars(select(AgentRequest).order_by(
            AgentRequest.created_at.desc()).limit(100)).all()
        return {"requests": [{"id": r.id, "telegram_user_id": r.telegram_user_id,
                             "prompt": r.prompt[:300], "status": r.status,
                             "reply": (r.reply or "")[:500], "error": r.error,
                             "approval_ids": json.loads(r.approval_ids or "[]"),
                             "created_at": r.created_at.isoformat() if r.created_at else None}
                            for r in rows]}


@router.get("/vpn-nodes")
def vpn_nodes():
    from .vpn import _all_nodes, _public_node, _with_link_params
    _rows, nodes, _counts = _all_nodes()
    return {"nodes": [_public_node(_with_link_params(n)) for n in nodes],
            "proxy": vpn_proxy.status()}


class SettingsIn(BaseModel):
    default_route: str | None = Field(default=None, pattern="^(direct|vpn)$")
    vpn_node: str | None = Field(default=None, max_length=128)
    proxy_port: int | None = Field(default=None, ge=1024, le=65535)
    download_dir: str | None = Field(default=None, max_length=4096)


@admin.post("/settings")
def set_settings(body: SettingsIn, request: Request):
    if body.default_route:
        service.set_setting("telegram.default_download_route", body.default_route)
    if body.download_dir:
        service.set_setting("telegram.download_dir", body.download_dir)
    node = service.get_setting("telegram.vpn_node", "")
    port = int(service.get_setting("telegram.vpn_proxy_port", "10809") or 10809)
    if body.vpn_node is not None:
        node = body.vpn_node
        service.set_setting("telegram.vpn_node", node)
    if body.proxy_port is not None:
        port = body.proxy_port
        service.set_setting("telegram.vpn_proxy_port", str(port))
    vpn_proxy.configure(node, port)
    audit_action(request, "telegram.settings",
                 detail=f"route={body.default_route} node={node} port={port}")
    return {"ok": True, "default_route": service.default_download_route(),
            "vpn_node": node, "proxy_port": port, "vpn": vpn_proxy.status()}


@admin.get("/settings")
def get_settings():
    status = vpn_proxy.status()
    return {"default_route": service.default_download_route(),
            "download_dir": service.get_setting("telegram.download_dir", ""),
            "vpn_node": service.get_setting("telegram.vpn_node", ""),
            "proxy_port": int(service.get_setting("telegram.vpn_proxy_port", "10809") or 10809),
            "vpn": status, "xray": status.get("xray", False)}
