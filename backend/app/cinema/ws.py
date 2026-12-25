"""Authenticated cinema WebSocket.

Authentication uses either `Authorization: Bearer <token>` or the
`Sec-WebSocket-Protocol: nexus.<token>` header. Tokens are never accepted from
the query string, so they cannot end up in access logs.

Protocol (JSON text frames, client -> server):
  {"type":"ping"}
  {"type":"command","session_id":"...","command":"PLAY",
   "position_s":12.5,"volume":80,"subtitle_index":0,"audio_index":1,
   "request_id":"abc"}

Server -> client:
  {"type":"hello", ...}
  {"type":"resume","sessions":[...]}
  {"type":"playback_state","session":{...},"revision":n,"origin_device_id":"..."}
  {"type":"device_updated","device":{...}}
  {"type":"pong"}
  {"type":"error","code":"...","message":"...","request_id":"..."}
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from ..db import SessionLocal, now
from . import sessions
from .models import CinemaDevice, CinemaSession
from .notifier import notifier
from .security import authenticate

router = APIRouter()

# App-level `{"type":"ping"}` frames keep the socket alive. Protocol-level
# WebSocket pings (OkHttp `pingInterval`) never surface through
# `ws.receive_text()`, so they cannot feed this timer - clients must send the
# JSON ping. The window is generous so a briefly suspended TV is not dropped.
IDLE_TIMEOUT_S = 300
ACTIVE_STATUSES = ("playing", "paused")


def _touch_device(device_id: str) -> None:
    """Mark the device as seen (WS presence feeds the phone's online dot)."""
    try:
        with SessionLocal() as db:
            device = db.get(CinemaDevice, device_id)
            if device is not None:
                device.last_seen_at = now()
                db.commit()
    except Exception:
        pass


def _device_playing(db, device_id: str) -> bool:
    return db.scalar(select(CinemaSession.id).where(
        CinemaSession.device_id == device_id,
        CinemaSession.status.in_(ACTIVE_STATUSES)).limit(1)) is not None


def _token_from_headers(ws: WebSocket) -> str:
    auth = ws.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    proto = ws.headers.get("sec-websocket-protocol", "")
    for part in proto.split(","):
        part = part.strip()
        if part.startswith("nexus."):
            return part[len("nexus."):].strip()
    return ""


@router.websocket("/api/cinema/v1/ws")
async def cinema_ws(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin:
        if urlparse(origin).netloc != ws.headers.get("host", ""):
            await ws.close(code=4003)
            return
    token = _token_from_headers(ws)
    auth = authenticate(token)
    if auth is None or auth.device is None:
        await ws.close(code=4401)
        return
    proto = ws.headers.get("sec-websocket-protocol", "")
    if proto:
        await ws.accept(subprotocol="nexus")
    else:
        await ws.accept()
    user_id, device_id = auth.user.id, auth.device.id
    notifier.register(user_id, device_id, ws)
    _touch_device(device_id)
    try:
        with SessionLocal() as db:
            device = db.get(CinemaDevice, device_id)
            playing = device is not None and _device_playing(db, device_id)
        await ws.send_json({
            "type": "hello",
            "user": {"id": user_id, "username": auth.user.username},
            "device": {"id": device_id, "name": auth.device.name,
                       "kind": auth.device.kind, "status": auth.device.status,
                       "online": True, "playing": playing},
            "idle_timeout_s": IDLE_TIMEOUT_S,
        })
        await ws.send_json({"type": "resume",
                            "sessions": sessions.list_sessions(auth)})
        # Let the other devices of this account know the TV just came online.
        await notifier.broadcast_user(user_id, {
            "type": "devices_changed",
            "device": {"id": device_id, "name": auth.device.name,
                       "kind": auth.device.kind, "status": auth.device.status,
                       "online": True},
        }, exclude_device=device_id)
        while True:
            try:
                raw = await asyncio.wait_for(ws.receive_text(), timeout=IDLE_TIMEOUT_S)
            except asyncio.TimeoutError:
                await ws.close(code=4000)
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                await ws.send_json({"type": "error", "code": "bad_json",
                                    "message": "Frames must be JSON objects"})
                continue
            if not isinstance(msg, dict):
                await ws.send_json({"type": "error", "code": "bad_frame",
                                    "message": "Frames must be JSON objects"})
                continue
            kind = (msg.get("type") or "").lower()
            request_id = msg.get("request_id")
            if kind == "ping":
                await ws.send_json({"type": "pong"})
                continue
            if kind == "resume":
                await ws.send_json({"type": "resume",
                                    "sessions": sessions.list_sessions(auth)})
                continue
            if kind == "command":
                try:
                    state = sessions.apply_command(
                        auth, str(msg.get("session_id") or ""),
                        str(msg.get("command") or ""),
                        msg.get("payload")
                        if isinstance(msg.get("payload"), dict) else msg,
                        origin_device_id=device_id)
                    await ws.send_json({"type": "ack", "request_id": request_id,
                                        "session": state})
                except Exception as e:
                    detail = getattr(e, "detail", str(e))
                    await ws.send_json({"type": "error", "code": "command_failed",
                                        "message": str(detail)[:300],
                                        "request_id": request_id})
                continue
            await ws.send_json({"type": "error", "code": "unknown_type",
                                "message": f"Unknown frame type: {kind}",
                                "request_id": request_id})
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    finally:
        notifier.unregister(user_id, device_id, ws)
        # Presence change: tell the remaining devices this one went away.
        with contextlib.suppress(Exception):
            await notifier.broadcast_user(user_id, {
                "type": "devices_changed",
                "device": {"id": device_id, "online": False},
            })


async def notify_device_updated(user_id: int, device: CinemaDevice) -> None:
    await notifier.send_device(user_id, device.id, {
        "type": "device_updated",
        "device": {"id": device.id, "name": device.name, "kind": device.kind,
                   "status": device.status},
        "ts": device.last_seen_at.isoformat() if device.last_seen_at else None,
    })
    with contextlib.suppress(Exception):
        await notifier.broadcast_user(user_id, {
            "type": "devices_changed",
            "device": {"id": device.id, "name": device.name, "kind": device.kind,
                       "status": device.status},
        })
