"""Client-facing Cinema API (`/api/cinema/v1`).

Public: registration, login, token refresh.
Authenticated: devices, pairing, playback sessions, library, streaming, history.

Cinema tokens are accepted only here. The admin management API lives in
`router_admin.py` and accepts only the NEXUS session cookie.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import secrets
import urllib.parse
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .. import config, security
from ..db import SessionLocal, now
from ..models import AuditLog
from . import explorer, library, library_ext, sessions, subtitles
from .models import (CinemaDevice, CinemaHistory, CinemaOnlineLink,
                     CinemaPairCode, CinemaSession, CinemaToken, CinemaUser)
from .notifier import notifier
from .security import (CinemaAuth, approved_device, clear_failures,
                       current_cinema, hash_password, issue_pair, login_allowed,
                       login_failed, new_device_id, normalize_username,
                       retry_in_s, revoke_device_tokens, revoke_token,
                       revoke_user_tokens, validate_password, validate_username,
                       verify_password)
from .streaming import (art_response, online_stream_response, remux_response,
                        stream_response, subtitle_response)

public = APIRouter(prefix="/api/cinema/v1", tags=["cinema-auth"])
router = APIRouter(prefix="/api/cinema/v1", tags=["cinema"],
                   dependencies=[Depends(current_cinema)])


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------
class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=64)
    device_name: str | None = Field(default=None, max_length=96)
    device_kind: str | None = Field(default=None, pattern="^(tv|mobile|web)$")


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)
    device_id: str | None = Field(default=None, max_length=64)
    device_name: str | None = Field(default=None, max_length=96)
    device_kind: str | None = Field(default=None, pattern="^(tv|mobile|web)$")


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=256)


class PasswordIn(BaseModel):
    current: str = Field(min_length=1, max_length=128)
    new: str = Field(min_length=8, max_length=128)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _user_dict(user: CinemaUser) -> dict:
    return {"id": user.id, "username": user.username,
            "display_name": user.display_name or user.username,
            "created_at": user.created_at.isoformat() if user.created_at else None}


def _device_dict(device: CinemaDevice) -> dict:
    return {"id": device.id, "name": device.name, "kind": device.kind,
            "status": device.status,
            "created_at": device.created_at.isoformat() if device.created_at else None,
            "last_seen_at": (device.last_seen_at.isoformat()
                             if device.last_seen_at else None)}


def _device_connected(device: CinemaDevice) -> bool:
    """True only when the device currently has a live WebSocket."""
    return device.id in notifier.connected_devices(device.user_id)


def _device_payload(db, device: CinemaDevice) -> dict:
    """Device info with the real connection state the phone shows.

    `online` = the app is running right now (live WS socket, not a stale
    last_seen timestamp); `playing` = an active playback session exists.
    """
    payload = _device_dict(device)
    payload["online"] = _device_connected(device)
    payload["playing"] = db.scalar(select(CinemaSession.id).where(
        CinemaSession.device_id == device.id,
        CinemaSession.status.in_(("playing", "paused"))).limit(1)) is not None
    return payload


def _issue_pair_code(db, device: CinemaDevice) -> str:
    row = db.scalar(select(CinemaPairCode).where(
        CinemaPairCode.device_id == device.id,
        CinemaPairCode.used.is_(False),
        CinemaPairCode.expires_at > now()))
    if row is not None:
        return row.code
    db.execute(delete(CinemaPairCode).where(
        CinemaPairCode.device_id == device.id))
    for _ in range(20):
        code = f"{secrets.randbelow(1000000):06d}"
        exists = db.get(CinemaPairCode, code)
        if exists is None:
            db.add(CinemaPairCode(code=code, device_id=device.id,
                                  user_id=device.user_id,
                                  expires_at=now() + dt.timedelta(
                                      seconds=config.CINEMA_PAIRING_TTL_S)))
            db.flush()
            return code
    raise HTTPException(500, "Could not allocate a pairing code")


def _create_device(db, user_id: int, name: str, kind: str) -> CinemaDevice:
    kind = kind if kind in ("tv", "mobile", "web") else "mobile"
    device = CinemaDevice(
        id=new_device_id(), user_id=user_id,
        name=(name or ("NEXUS TV" if kind == "tv" else "NEXUS Mobile"))[:96],
        kind=kind,
        status="pending" if kind == "tv" else "approved")
    db.add(device)
    db.flush()
    if kind == "tv":
        _issue_pair_code(db, device)
    return device


def _pairing_payload(db, device: CinemaDevice) -> dict | None:
    if device.status != "pending":
        return None
    row = db.scalar(select(CinemaPairCode).where(
        CinemaPairCode.device_id == device.id,
        CinemaPairCode.used.is_(False),
        CinemaPairCode.expires_at > now()))
    if row is None:
        code = _issue_pair_code(db, device)
        row = db.scalar(select(CinemaPairCode).where(CinemaPairCode.code == code))
    return {"code": row.code,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "ttl_s": config.CINEMA_PAIRING_TTL_S}


def _login_response(db, user: CinemaUser, device: CinemaDevice) -> dict:
    access, refresh = issue_pair(db, user.id, device.id)
    db.commit()
    return {"access_token": access, "refresh_token": refresh,
            "token_type": "bearer",
            "expires_in": config.CINEMA_ACCESS_TTL_S,
            "user": _user_dict(user), "device": _device_dict(device),
            "pairing": _pairing_payload(db, device)}


@public.get("/health")
def cinema_health():
    """Unauthenticated server discovery for the Android setup screens."""
    return {"ok": True, "service": "nexus-cinema", "version": config.APP_VERSION,
            "registration": config.CINEMA_ALLOW_REGISTRATION,
            "api": "/api/cinema/v1"}


@public.post("/auth/register")
def register(body: RegisterIn, request: Request):
    if not config.CINEMA_ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is disabled on this server")
    ip = _client_ip(request)
    if not login_allowed(ip):
        raise HTTPException(429, "Too many attempts — try again later",
                            headers={"Retry-After": str(retry_in_s(ip))})
    username = validate_username(body.username)
    validate_password(body.password)
    with SessionLocal() as db:
        if db.scalar(select(CinemaUser).where(CinemaUser.username == username)):
            raise HTTPException(409, "Username already exists")
        user = CinemaUser(username=username,
                          pw_hash=hash_password(body.password),
                          display_name=(body.display_name or "").strip()[:64])
        db.add(user)
        db.flush()
        device = None
        if body.device_name or body.device_kind:
            device = _create_device(db, user.id, body.device_name or "",
                                    body.device_kind or "mobile")
        db.commit()
        if device is not None:
            return _login_response(db, user, device)
        access, refresh = issue_pair(db, user.id, None)
        db.commit()
        return {"access_token": access, "refresh_token": refresh,
                "token_type": "bearer", "expires_in": config.CINEMA_ACCESS_TTL_S,
                "user": _user_dict(user), "device": None, "pairing": None}


@public.post("/auth/login")
def login(body: LoginIn, request: Request):
    ip = _client_ip(request)
    if not login_allowed(ip):
        raise HTTPException(429, "Too many failed attempts — try again later",
                            headers={"Retry-After": str(retry_in_s(ip))})
    username = normalize_username(body.username)
    with SessionLocal() as db:
        user = db.scalar(select(CinemaUser).where(CinemaUser.username == username))
        if (user is None or not user.active or
                not verify_password(body.password, user.pw_hash)):
            login_failed(ip)
            raise HTTPException(401, "Invalid username or password")
        device = None
        if body.device_id:
            device = db.get(CinemaDevice, body.device_id)
            if device is None or device.user_id != user.id:
                raise HTTPException(404, "Device not found")
            if device.status == "revoked":
                raise HTTPException(403, "Device was revoked")
        elif body.device_kind or body.device_name:
            device = _create_device(db, user.id, body.device_name or "",
                                    body.device_kind or "mobile")
        if device is None:
            device = _create_device(db, user.id, body.device_name or "", "mobile")
        device.last_seen_at = now()
        device.last_ip = ip[:64]
        user.last_login_at = now()
        clear_failures(ip)
        return _login_response(db, user, device)


@public.post("/auth/refresh")
def refresh(body: RefreshIn):
    from .security import hash_token
    th = hash_token(body.refresh_token)
    with SessionLocal() as db:
        row = db.scalar(select(CinemaToken).where(
            CinemaToken.token_hash == th))
        if (row is None or row.revoked or row.kind != "refresh" or
                row.expires_at <= now()):
            raise HTTPException(401, "Invalid refresh token")
        user = db.get(CinemaUser, row.user_id)
        if user is None or not user.active:
            raise HTTPException(401, "Account disabled")
        device = db.get(CinemaDevice, row.device_id) if row.device_id else None
        if device is not None and device.status == "revoked":
            raise HTTPException(403, "Device was revoked")
        row.revoked = True
        access, new_refresh = issue_pair(db, user.id, row.device_id)
        db.commit()
        return {"access_token": access, "refresh_token": new_refresh,
                "token_type": "bearer",
                "expires_in": config.CINEMA_ACCESS_TTL_S,
                "user": _user_dict(user),
                "device": _device_dict(device) if device else None,
                "pairing": _pairing_payload(db, device) if device else None}


@router.post("/auth/logout")
def logout(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        revoke_token(db, auth.token.token_hash)
        db.commit()
    return {"ok": True}


@router.post("/auth/logout-all")
def logout_all(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        count = revoke_user_tokens(db, auth.user.id)
        db.commit()
    return {"ok": True, "revoked": count}


@router.get("/auth/me")
def me(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        devices = db.scalars(select(CinemaDevice).where(
            CinemaDevice.user_id == auth.user.id).order_by(
            CinemaDevice.created_at)).all()
        active = db.scalar(select(func.count()).select_from(CinemaSession).where(
            CinemaSession.user_id == auth.user.id,
            CinemaSession.status.in_(("playing", "paused")))) or 0
        return {"user": _user_dict(auth.user),
                "devices": [_device_dict(d) for d in devices],
                "active_sessions": active,
                "max_active_sessions": config.CINEMA_MAX_ACTIVE_SESSIONS}


@router.post("/auth/password")
def change_password(body: PasswordIn, auth: CinemaAuth = Depends(current_cinema)):
    if not verify_password(body.current, auth.user.pw_hash):
        raise HTTPException(400, "Current password is incorrect")
    validate_password(body.new)
    with SessionLocal() as db:
        user = db.get(CinemaUser, auth.user.id)
        user.pw_hash = hash_password(body.new)
        revoke_user_tokens(db, user.id)
        db.commit()
    return {"ok": True, "reauthenticate": True}


# --------------------------------------------------------------------------
# devices
# --------------------------------------------------------------------------
class DeviceIn(BaseModel):
    name: str = Field(default="", max_length=96)
    kind: str = Field(default="mobile", pattern="^(tv|mobile|web)$")


class PairIn(BaseModel):
    code: str = Field(min_length=4, max_length=16, pattern=r"^[0-9]+$")


def _notify_device(db, user_id: int, device: CinemaDevice) -> None:
    notifier.broadcast_user_threadsafe(user_id, {
        "type": "device_updated",
        "device": _device_payload(db, device),
    })


@router.post("/devices")
def create_device(body: DeviceIn, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        device = _create_device(db, auth.user.id, body.name, body.kind)
        device.last_seen_at = now()
        db.commit()
        pairing = _pairing_payload(db, device)
        _notify_device(db, auth.user.id, device)
        return {"device": _device_payload(db, device), "pairing": pairing}


@router.get("/devices")
def list_devices(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        rows = db.scalars(select(CinemaDevice).where(
            CinemaDevice.user_id == auth.user.id).order_by(
            CinemaDevice.created_at)).all()
        return {"devices": [_device_payload(db, d) for d in rows],
                "pairing_ttl_s": config.CINEMA_PAIRING_TTL_S}


@router.get("/devices/{device_id}")
def device_status(device_id: str, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None or device.user_id != auth.user.id:
            raise HTTPException(404, "Device not found")
        device.last_seen_at = now()
        db.commit()
        return {"device": _device_payload(db, device),
                "pairing": _pairing_payload(db, device)}


@router.post("/devices/pair")
def pair_device(body: PairIn, auth: CinemaAuth = Depends(current_cinema)):
    code = body.code.strip()
    with SessionLocal() as db:
        row = db.get(CinemaPairCode, code)
        if row is None or row.used or row.expires_at <= now():
            raise HTTPException(400, "Invalid or expired pairing code")
        if row.user_id != auth.user.id:
            raise HTTPException(403, "This code belongs to another account")
        device = db.get(CinemaDevice, row.device_id)
        if device is None:
            raise HTTPException(404, "Device not found")
        if device.status == "revoked":
            raise HTTPException(409, "Device was revoked")
        device.status = "approved"
        device.last_seen_at = now()
        row.used = True
        db.commit()
        _notify_device(db, auth.user.id, device)
        return {"ok": True, "device": _device_payload(db, device)}


@router.post("/devices/{device_id}/heartbeat")
def heartbeat(device_id: str, request: Request,
              auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None or device.user_id != auth.user.id:
            raise HTTPException(404, "Device not found")
        device.last_seen_at = now()
        device.last_ip = _client_ip(request)[:64]
        device.user_agent = request.headers.get("user-agent", "")[:256]
        db.commit()
        return {"ok": True, "device": _device_payload(db, device)}


@router.delete("/devices/{device_id}")
def remove_device(device_id: str, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        device = db.get(CinemaDevice, device_id)
        if device is None or device.user_id != auth.user.id:
            raise HTTPException(404, "Device not found")
        if auth.device is not None and auth.device.id == device.id:
            raise HTTPException(400, "Cannot remove the device you are using")
        device.status = "revoked"
        revoke_device_tokens(db, device.id)
        db.commit()
        _notify_device(db, auth.user.id, device)
        return {"ok": True}


# --------------------------------------------------------------------------
# sessions
# --------------------------------------------------------------------------
class SessionIn(BaseModel):
    media_id: int = Field(ge=1)
    device_id: str | None = Field(default=None, max_length=64)
    position_s: float = Field(default=0, ge=0, le=86400 * 7)


class CommandIn(BaseModel):
    command: str = Field(min_length=2, max_length=24)
    position_s: float | None = Field(default=None, ge=0, le=86400 * 7)
    volume: int | None = Field(default=None, ge=0, le=100)
    muted: bool | None = None
    subtitle_index: int | None = Field(default=None, ge=-1, le=64)
    audio_index: int | None = Field(default=None, ge=0, le=64)
    speed: float | None = Field(default=None, ge=0.25, le=4.0)
    aspect: str | None = Field(default=None, max_length=16)


class OnlineSessionIn(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    kind: str = Field(default="direct", max_length=16)
    title: str = Field(default="", max_length=256)
    device_id: str | None = Field(default=None, max_length=64)
    position_s: float = Field(default=0, ge=0, le=86400 * 7)


class TransferIn(BaseModel):
    device_id: str = Field(min_length=4, max_length=64)


@router.post("/sessions")
def create_session(body: SessionIn, auth: CinemaAuth = Depends(approved_device)):
    return sessions.create_session(auth, body.media_id, body.device_id,
                                   body.position_s)


@router.get("/sessions")
def list_sessions(include_ended: bool = False,
                  auth: CinemaAuth = Depends(current_cinema)):
    return {"sessions": sessions.list_sessions(auth, include_ended)}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, auth: CinemaAuth = Depends(current_cinema)):
    return sessions.get_session(auth, session_id)


@router.post("/sessions/{session_id}/command")
def command_session(session_id: str, body: CommandIn,
                    auth: CinemaAuth = Depends(current_cinema)):
    payload = {k: v for k, v in body.model_dump().items() if v is not None}
    return sessions.apply_command(auth, session_id, body.command, payload,
                                  origin_device_id=auth.device_id)


@router.post("/sessions/online")
def online_session(body: OnlineSessionIn,
                   auth: CinemaAuth = Depends(approved_device)):
    """Validate an external stream link and start it on a device."""
    info = explorer.check(body.url)
    title = body.title.strip() or info.get("filename") or "Online stream"
    with SessionLocal() as db:
        explorer.remember(db, auth.user.id, info["url"], title,
                          info["kind"], info["content_type"])
    return sessions.create_online_session(auth, info["url"], info["kind"], title,
                                          body.device_id, body.position_s)


@router.post("/sessions/{session_id}/transfer")
def transfer_session(session_id: str, body: TransferIn,
                     auth: CinemaAuth = Depends(current_cinema)):
    """Move an active playback session to another device (one-tap Play on TV)."""
    return sessions.transfer_session(auth, session_id, body.device_id)


@router.post("/sessions/{session_id}/stop")
def stop_session(session_id: str, auth: CinemaAuth = Depends(current_cinema)):
    return sessions.stop_session(auth, session_id)


@router.get("/history")
def history(limit: int = Query(50, ge=1, le=200),
            auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        return {"continue_watching": library.continue_watching(db, auth.user.id),
                "history": library.history_rows(db, auth.user.id, limit)}


@router.delete("/history")
def clear_history(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        db.execute(delete(CinemaHistory).where(
            CinemaHistory.user_id == auth.user.id))
        db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# library + streaming
# --------------------------------------------------------------------------
@router.get("/media")
def list_media(q: str = Query("", max_length=200),
               genre: str = Query("", max_length=64),
               year: int | None = Query(None, ge=1900, le=2100),
               kind: str = Query("", pattern="^(movie|episode)?$"),
               collection: str = Query("", max_length=140),
               country: str = Query("", max_length=64),
               director: str = Query("", max_length=120),
               actor: str = Query("", max_length=120),
               favorite: bool = Query(False),
               sort: str = Query("title", max_length=24),
               order: str = Query("", pattern="^(asc|desc)?$"),
               limit: int = Query(60, ge=1, le=500),
               offset: int = Query(0, ge=0),
               auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        count = db.scalar(select(func.count()).select_from(library.CinemaMedia)) or 0
        if count == 0 and config.CINEMA_AUTO_SCAN and not library.scan_status()["running"]:
            library.start_scan()
        rows, total = library.query_library(
            db, q=q, genre=genre, year=year, kind=kind, collection=collection,
            sort=sort, order=order, limit=limit, offset=offset,
            country=country, director=director, actor=actor,
            favorite=favorite, user_id=auth.user.id)
        items = [library_ext.media_dict(r) for r in rows]
        library_ext.attach_extras(db, items, user_id=auth.user.id)
        return {
            "items": items,
            "total": total, "limit": limit, "offset": offset,
            "facets": library.facets(db, include_hidden=False),
            "collections": library.list_collections(db),
            "scan": library.scan_status(),
        }


@router.get("/home")
def home_feed(auth: CinemaAuth = Depends(current_cinema)):
    """Home rows (continue watching, recent, trending, recommended, ...)."""
    with SessionLocal() as db:
        feed = library_ext.home_feed(db, auth.user.id)
        for section in feed["sections"]:
            if section["id"] == "genres":
                for group in section["items"]:
                    library_ext.attach_extras(db, group["items"], user_id=auth.user.id)
            else:
                library_ext.attach_extras(db, section["items"], user_id=auth.user.id)
        feed["facets"] = library.facets(db, include_hidden=False)
        return feed


@router.get("/series")
def list_series(q: str = Query("", max_length=200),
                genre: str = Query("", max_length=64),
                year: int | None = Query(None, ge=1900, le=2100),
                sort: str = Query("title", max_length=24),
                limit: int = Query(60, ge=1, le=500),
                offset: int = Query(0, ge=0),
                auth: CinemaAuth = Depends(current_cinema)):
    """Episodes grouped into one card per series.

    Each card carries the resume/first episode as its id, so opening a series
    opens the detail page (seasons + episodes) of the right episode.
    """
    with SessionLocal() as db:
        cards, total = library_ext.series_cards(
            db, q=q, genre=genre, year=year, sort=sort, limit=limit,
            offset=offset, user_id=auth.user.id)
        library_ext.attach_extras(db, cards, user_id=auth.user.id)
        return {
            "items": cards,
            "total": total, "limit": limit, "offset": offset,
            "facets": library.facets(db, include_hidden=False),
            "scan": library.scan_status(),
        }


@router.get("/collections")
def collections(auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        return {"collections": library.list_collections(db)}


@router.get("/media/{media_id}")
def media_detail(media_id: int, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        item = library_ext.media_payload(db, row, user_id=auth.user.id)
        hist = db.scalar(select(CinemaHistory).where(
            CinemaHistory.user_id == auth.user.id,
            CinemaHistory.media_id == media_id))
        item["resume_position_s"] = hist.position_s if hist else 0.0
        item["completed"] = bool(hist.completed) if hist else False
        rel = library_ext.related_for(db, row)
        seasons = []
        for group in rel.get("seasons") or []:
            eps = [library_ext.media_dict(e) for e in group["episodes"]]
            library_ext.attach_extras(db, eps, user_id=auth.user.id)
            seasons.append({"season": group["season"], "episodes": eps})
        item["seasons"] = seasons
        nxt = rel.get("next_episode")
        item["next_episode"] = (library_ext.media_dict(nxt) if nxt is not None else None)
        similar = [library_ext.media_dict(r) for r in rel.get("similar") or []]
        library_ext.attach_extras(db, similar, user_id=auth.user.id)
        item["similar"] = similar
        return item


class FavoriteIn(BaseModel):
    favorite: bool = True


@router.post("/media/{media_id}/favorite")
def add_favorite(media_id: int, body: FavoriteIn | None = None,
                 auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        library.get_media(db, media_id)
        value = True if body is None else bool(body.favorite)
        library_ext.set_favorite(db, auth.user.id, media_id, value)
        return {"ok": True, "media_id": media_id, "favorite": value}


@router.delete("/media/{media_id}/favorite")
def remove_favorite(media_id: int, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        library.get_media(db, media_id)
        library_ext.set_favorite(db, auth.user.id, media_id, False)
        return {"ok": True, "media_id": media_id, "favorite": False}


@router.get("/media/{media_id}/poster")
def media_poster(media_id: int, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id, include_hidden=True)
        return art_response(row, "poster")


@router.get("/media/{media_id}/backdrop")
def media_backdrop(media_id: int, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id, include_hidden=True)
        return art_response(row, "backdrop")


@router.get("/media/{media_id}/stream")
def media_stream(media_id: int, request: Request,
                 auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        return stream_response(row, request)


@router.head("/media/{media_id}/stream")
def media_stream_head(media_id: int, request: Request,
                      auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        return stream_response(row, request, head_only=True)


@router.get("/media/{media_id}/subtitles/{index}")
def media_subtitle(media_id: int, index: int,
                   delay_ms: int = Query(0, ge=-3_600_000, le=3_600_000),
                   auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        try:
            file_subs = json.loads(row.subtitles_json or "[]")
        except ValueError:
            file_subs = []
        if 0 <= index < len(file_subs):
            return subtitle_response(row, index)
        ext = subtitles.external_rows(db, media_id)
        j = index - len(file_subs)
        if not (0 <= j < len(ext)):
            raise HTTPException(404, "Subtitle track not found")
        text, media_type = subtitles.serve_external(ext[j], delay_ms)
        return Response(content=text, media_type=media_type, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/media/{media_id}/remux")
async def media_remux(media_id: int, start: float = Query(0, ge=0, le=86400),
                      auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        return await remux_response(row, start)


# --------------------------------------------------------------------------
# online subtitles
# --------------------------------------------------------------------------
@router.get("/subtitles/search")
def subtitle_search(media_id: int | None = Query(None, ge=1),
                    q: str = Query("", max_length=160),
                    year: int | None = Query(None, ge=1900, le=2100),
                    imdb_id: str = Query("", max_length=32),
                    languages: str = Query("fa,en", max_length=64),
                    limit: int = Query(30, ge=1, le=50),
                    auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        media = library.get_media(db, media_id) if media_id else None
        return subtitles.search(media, q, year, imdb_id, languages, limit)


class SubtitleSelectIn(BaseModel):
    provider: str = Field(min_length=2, max_length=32)
    provider_id: str = Field(default="", max_length=128)
    url: str = Field(default="", max_length=512)
    language: str = Field(default="und", max_length=16)
    release: str = Field(default="", max_length=256)


@router.post("/media/{media_id}/subtitles/select")
def select_subtitle(media_id: int, body: SubtitleSelectIn,
                    auth: CinemaAuth = Depends(current_cinema)):
    """Download a provider subtitle, store it for this title and return the item."""
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        subtitles.store_selected(db, row, body.provider, body.provider_id,
                                 body.url, body.language, body.release)
        fresh = library.get_media(db, media_id)
        return library_ext.media_payload(db, fresh, user_id=auth.user.id)


@router.post("/media/{media_id}/subtitles/upload")
async def upload_subtitle(media_id: int, request: Request,
                          auth: CinemaAuth = Depends(current_cinema)):
    """Attach a subtitle file picked on this device (phone / web).

    Accepts a raw body with `?filename=` (simple for the Android file picker)
    or a multipart form field `file`. The track becomes selectable on every
    device, including the TV after a transfer.
    """
    filename = urllib.parse.unquote(
        request.query_params.get("filename") or "subtitle.srt")
    language = request.query_params.get("language", "")
    label = request.query_params.get("label", "")
    data: bytes | None = None
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise HTTPException(422, "Send the subtitle file in the `file` field")
        filename = (getattr(upload, "filename", None) or filename)
        data = await upload.read()
    else:
        data = await request.body()
    if not data:
        raise HTTPException(422, "The subtitle file is empty")
    with SessionLocal() as db:
        row = library.get_media(db, media_id)
        stored = subtitles.store_uploaded(db, row, filename, data,
                                          language=language, label=label)
        fresh = library.get_media(db, media_id)
        item = library_ext.media_payload(db, fresh, user_id=auth.user.id)
        item["uploaded_subtitle"] = stored
        return item


# --------------------------------------------------------------------------
# online explorer (validated direct / HLS links)
# --------------------------------------------------------------------------
class LinkIn(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    title: str = Field(default="", max_length=256)


class SendLinkIn(LinkIn):
    device_id: str = Field(min_length=4, max_length=64)


@router.post("/explorer/check")
def explorer_check(body: LinkIn, auth: CinemaAuth = Depends(current_cinema)):
    info = explorer.check(body.url)
    with SessionLocal() as db:
        link = explorer.remember(db, auth.user.id, info["url"],
                                 body.title.strip() or info.get("filename") or "",
                                 info["kind"], info["content_type"])
        info["id"] = link.id
    return info


@router.get("/explorer/links")
def explorer_links(limit: int = Query(50, ge=1, le=100),
                   auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        rows = db.scalars(select(CinemaOnlineLink).where(
            CinemaOnlineLink.user_id == auth.user.id).order_by(
            CinemaOnlineLink.favorite.desc(),
            CinemaOnlineLink.last_used_at.desc()).limit(limit)).all()
        return {"links": [explorer.link_dict(r) for r in rows]}


@router.post("/explorer/links/{link_id}/favorite")
def explorer_favorite(link_id: int, body: FavoriteIn,
                      auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        row = db.get(CinemaOnlineLink, link_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Link not found")
        row.favorite = bool(body.favorite)
        db.commit()
        return {"ok": True, "favorite": row.favorite}


@router.delete("/explorer/links/{link_id}")
def explorer_delete(link_id: int, auth: CinemaAuth = Depends(current_cinema)):
    with SessionLocal() as db:
        row = db.get(CinemaOnlineLink, link_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Link not found")
        db.delete(row)
        db.commit()
    return {"ok": True}


@router.post("/explorer/send")
def explorer_send(body: SendLinkIn,
                  auth: CinemaAuth = Depends(approved_device)):
    """Validate an online link and start it on the chosen TV. Playback is
    relayed through the server (`/sessions/{id}/online-stream`), so TVs on
    networks that cannot reach the source host still play.
    """
    info = explorer.check(body.url)
    title = body.title.strip() or info.get("filename") or "Online stream"
    with SessionLocal() as db:
        explorer.remember(db, auth.user.id, info["url"], title,
                          info["kind"], info["content_type"])
    return sessions.create_online_session(auth, info["url"], info["kind"], title,
                                          body.device_id)


# --------------------------------------------------------------------------
# online session streaming (server-side relay for external links)
# --------------------------------------------------------------------------
@router.get("/sessions/{session_id}/online-stream")
def online_stream(session_id: str, request: Request,
                  auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = db.get(CinemaSession, session_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Session not found")
        row.updated_at = now()
        db.commit()
    return online_stream_response(row, request, head_only=False)


@router.head("/sessions/{session_id}/online-stream")
def online_stream_head(session_id: str, request: Request,
                       auth: CinemaAuth = Depends(approved_device)):
    with SessionLocal() as db:
        row = db.get(CinemaSession, session_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Session not found")
    return online_stream_response(row, request, head_only=True)


# --------------------------------------------------------------------------
# online catalog (Film2Media browse / search / details / download)
# --------------------------------------------------------------------------
class OnlineDownloadIn(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=12)
    title: str = Field(default="", max_length=256)
    via_vpn: bool = False


@router.get("/online/browse")
def online_browse(kind: str = Query("movie", pattern="^(movie|series)$"),
                  genre: str = Query("", max_length=48),
                  sortby: str = Query("newest", max_length=24),
                  page: int = Query(1, ge=1, le=200),
                  auth: CinemaAuth = Depends(current_cinema)):
    from . import online as online_catalog
    return online_catalog.browse(kind, genre, sortby, page)


@router.get("/online/genres")
def online_genres(auth: CinemaAuth = Depends(current_cinema)):
    from . import online as online_catalog
    return online_catalog.genres()


@router.get("/online/search")
def online_search(q: str = Query("", min_length=2, max_length=120),
                  page: int = Query(1, ge=1, le=50),
                  limit: int = Query(30, ge=1, le=50),
                  auth: CinemaAuth = Depends(current_cinema)):
    from . import online as online_catalog
    return online_catalog.search_pages(q, page, limit)


@router.get("/online/item")
def online_item(url: str = Query(..., min_length=8, max_length=2048),
                auth: CinemaAuth = Depends(current_cinema)):
    """Parse one catalog post into quality groups with direct links."""
    from . import online as online_catalog
    return online_catalog.post(url)


@router.post("/online/download")
def online_download(body: OnlineDownloadIn,
                    auth: CinemaAuth = Depends(approved_device)):
    """Send catalog links to aria2; they land in the local library on the
    next scan. Route choice follows the same direct/VPN rule as the admin
    panel - VPN downloads fail closed when the proxy is unavailable."""
    from ..routers.downloads import _add_uri
    from ..telegram.service import default_download_route
    route = "vpn" if body.via_vpn else default_download_route()
    target = config.CINEMA_DOWNLOAD_DIR
    added = []
    for raw in body.urls:
        url = (raw or "").strip()
        if not url:
            continue
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise HTTPException(400, "Only http(s) links can be downloaded")
        gid = _add_uri(url, target, route, f"cinema:{auth.user.id}", body.title)
        added.append({"url": url, "gid": gid, "route": route})
    if not added:
        raise HTTPException(400, "No download links were provided")
    return {"ok": True, "added": added, "route": route}


@router.get("/online/downloads")
def online_downloads(auth: CinemaAuth = Depends(current_cinema)):
    """Queue snapshot for the apps (active/waiting/stopped, shaped like the
    admin downloads page so one renderer can serve both)."""
    from ..routers.downloads import _queue, _rpc
    stat = _rpc("aria2.getGlobalStat") or {}
    return {"items": _queue(),
            "stats": {"speed": int(stat.get("downloadSpeed") or 0),
                      "active": int(stat.get("numActive") or 0),
                      "waiting": int(stat.get("numWaiting") or 0),
                      "stopped": int(stat.get("numStopped") or 0)}}
