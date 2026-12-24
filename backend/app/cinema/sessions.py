"""Playback session manager.

A session is the server-side truth for what a device is playing. Every command
is validated, persisted, revisioned and broadcast to all of the user's devices,
so the phone shows the TV's actual state rather than the command it just sent.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import threading

from fastapi import HTTPException
from sqlalchemy import delete, select

from .. import config
from ..db import SessionLocal, now
from .library import get_media, media_dict, record_history
from .models import CinemaDevice, CinemaEvent, CinemaMedia, CinemaSession
from .notifier import notifier
from .security import CinemaAuth, new_session_id

COMMANDS = {"PLAY", "PAUSE", "RESUME", "STOP", "SEEK", "SET_VOLUME",
            "SET_SUBTITLE", "SET_AUDIO_TRACK", "PROGRESS"}
# Commands the player sends every few seconds just to keep the server-side
# position fresh. They must not spam the audit event table or history.
QUIET_COMMANDS = {"PROGRESS"}
ACTIVE = ("playing", "paused")
_lock = threading.RLock()


def _finite(value, default: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(v):
        return default
    return v


def _clamp_position(value, duration_s: float) -> float:
    pos = max(0.0, _finite(value))
    if duration_s and duration_s > 0:
        pos = min(pos, duration_s)
    return round(pos, 3)


def _subtitle_count(db, media_id: int) -> int:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        return 0
    try:
        return len(json.loads(row.subtitles_json or "[]"))
    except ValueError:
        return 0


def _audio_count(db, media_id: int) -> int:
    row = db.get(CinemaMedia, media_id)
    if row is None:
        return 0
    try:
        return len(json.loads(row.audio_tracks_json or "[]"))
    except ValueError:
        return 0


def _event(db, user_id: int, session_id: str, media_id: int, kind: str,
           position_s: float, detail: str = "") -> None:
    db.add(CinemaEvent(user_id=user_id, session_id=session_id,
                       media_id=media_id, kind=kind[:24],
                       position_s=position_s, detail=detail[:256]))


def _stop(db, row: CinemaSession, position_s: float | None = None) -> None:
    if row.status in ACTIVE:
        if position_s is not None:
            row.position_s = _clamp_position(position_s, row.duration_s)
        row.status = "stopped"
        row.ended_at = now()
        row.revision += 1
        row.updated_at = now()
        _event(db, row.user_id, row.id, row.media_id, "stop", row.position_s)


def session_dict(db, row: CinemaSession) -> dict:
    media = db.get(CinemaMedia, row.media_id)
    duration = row.duration_s or (media.duration_s if media else 0) or 0
    progress = round(row.position_s / duration * 100, 1) if duration else 0.0
    return {
        "id": row.id,
        "media_id": row.media_id,
        "media": ({
            "id": media.id, "title": media.title, "kind": media.kind,
            "series_name": media.series_name, "season": media.season,
            "episode": media.episode, "duration_s": media.duration_s,
            "poster_url": f"/api/cinema/v1/media/{media.id}/poster",
        } if media else None),
        "device_id": row.device_id,
        "status": row.status,
        "position_s": round(row.position_s, 3),
        "duration_s": round(duration, 3),
        "progress_percent": progress,
        "volume": row.volume,
        "muted": row.muted,
        "subtitle_index": row.subtitle_index,
        "audio_index": row.audio_index,
        "revision": row.revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "ended_at": row.ended_at.isoformat() if row.ended_at else None,
    }


def _broadcast(user_id: int, payload: dict, exclude_device: str | None = None) -> None:
    notifier.broadcast_user_threadsafe(user_id, payload, exclude_device)


def create_session(auth: CinemaAuth, media_id: int, device_id: str | None = None,
                   position_s: float = 0.0) -> dict:
    with _lock, SessionLocal() as db:
        device = None
        if device_id:
            device = db.get(CinemaDevice, device_id)
            if device is None or device.user_id != auth.user.id:
                raise HTTPException(404, "Device not found")
        elif auth.device is not None:
            device = db.get(CinemaDevice, auth.device.id)
        if device is None:
            raise HTTPException(400, "A device is required")
        if device.status != "approved":
            raise HTTPException(403, "Device is not approved")
        media = get_media(db, media_id)
        duration = media.duration_s or 0.0
        # One active session per device: retire any stale sessions left over
        # from a crashed player BEFORE the user-wide limit is evaluated, so a
        # stuck session can never wedge the device with a spurious 429.
        stale = db.scalars(select(CinemaSession).where(
            CinemaSession.device_id == device.id,
            CinemaSession.status.in_(ACTIVE))).all()
        resumed_row = None
        for other in stale:
            if other.media_id == media_id:
                resumed_row = other
                break
        resumed = False
        if resumed_row is not None:
            row = resumed_row
            row.status = "playing"
            row.position_s = _clamp_position(position_s, duration)
            row.revision += 1
            row.updated_at = now()
            resumed = True
            for other in stale:
                if other.id != row.id:
                    _stop(db, other, other.position_s)
        else:
            for other in stale:
                _stop(db, other, other.position_s)
            other_active = len(db.scalars(select(CinemaSession.id).where(
                CinemaSession.user_id == auth.user.id,
                CinemaSession.device_id != device.id,
                CinemaSession.status.in_(ACTIVE))).all())
            if other_active >= config.CINEMA_MAX_ACTIVE_SESSIONS:
                raise HTTPException(429, "Too many active playback sessions; "
                                         "stop one first")
            row = CinemaSession(
                id=new_session_id(), user_id=auth.user.id, device_id=device.id,
                media_id=media_id, status="playing",
                position_s=_clamp_position(position_s, duration),
                duration_s=duration, volume=100, muted=False,
                subtitle_index=-1, audio_index=0, revision=1,
                started_at=now())
            db.add(row)
            db.flush()
        _event(db, auth.user.id, row.id, media_id, "start" if not resumed else "resume",
               row.position_s)
        record_history(db, auth.user.id, media_id, row.position_s, duration,
                       started=True)
        db.commit()
        payload = session_dict(db, row)
        revision = row.revision
    _broadcast(auth.user.id, {
        "type": "playback_state", "session": payload, "revision": revision,
        "origin_device_id": device.id, "ts": now().isoformat()})
    return {**payload, "resumed": resumed}


def apply_command(auth: CinemaAuth, session_id: str, command: str,
                  payload: dict | None = None,
                  origin_device_id: str | None = None) -> dict:
    command = (command or "").upper()
    if command not in COMMANDS:
        raise HTTPException(400, f"Unknown command; expected one of "
                                 f"{', '.join(sorted(COMMANDS))}")
    payload = payload or {}
    with _lock, SessionLocal() as db:
        row = db.get(CinemaSession, session_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Session not found")
        if row.status not in ACTIVE and command == "PROGRESS":
            raise HTTPException(409, "Session is not active")
        media = db.get(CinemaMedia, row.media_id)
        duration = row.duration_s or (media.duration_s if media else 0) or 0
        if command == "PLAY":
            if row.status == "stopped":
                row.status = "playing"
                row.started_at = row.started_at or now()
                row.ended_at = None
            else:
                row.status = "playing"
            if "position_s" in payload:
                row.position_s = _clamp_position(payload["position_s"], duration)
        elif command == "PAUSE":
            if row.status == "stopped":
                raise HTTPException(409, "Session is stopped")
            row.status = "paused"
            if "position_s" in payload:
                row.position_s = _clamp_position(payload["position_s"], duration)
        elif command == "RESUME":
            if row.status == "stopped":
                raise HTTPException(409, "Session is stopped")
            row.status = "playing"
            if "position_s" in payload:
                row.position_s = _clamp_position(payload["position_s"], duration)
        elif command == "STOP":
            if "position_s" in payload:
                row.position_s = _clamp_position(payload["position_s"], duration)
            _stop(db, row)
        elif command == "SEEK":
            if row.status == "stopped":
                raise HTTPException(409, "Session is stopped")
            if "position_s" not in payload:
                raise HTTPException(400, "SEEK requires position_s")
            row.position_s = _clamp_position(payload["position_s"], duration)
        elif command == "SET_VOLUME":
            try:
                volume = int(payload.get("volume", row.volume))
            except (TypeError, ValueError):
                raise HTTPException(400, "volume must be an integer 0-100")
            if not 0 <= volume <= 100:
                raise HTTPException(400, "volume must be 0-100")
            row.volume = volume
            row.muted = bool(payload.get("muted", row.muted))
        elif command == "SET_SUBTITLE":
            try:
                idx = int(payload.get("subtitle_index", payload.get("index", -1)))
            except (TypeError, ValueError):
                raise HTTPException(400, "subtitle_index must be an integer")
            count = _subtitle_count(db, row.media_id)
            if idx != -1 and not (0 <= idx < count):
                raise HTTPException(400, f"subtitle_index out of range (0..{max(0, count - 1)})")
            row.subtitle_index = idx
        elif command == "SET_AUDIO_TRACK":
            try:
                idx = int(payload.get("audio_index", payload.get("index", 0)))
            except (TypeError, ValueError):
                raise HTTPException(400, "audio_index must be an integer")
            count = _audio_count(db, row.media_id)
            if count and not (0 <= idx < count):
                raise HTTPException(400, f"audio_index out of range (0..{count - 1})")
            row.audio_index = idx
        elif command == "PROGRESS":
            # Heartbeat from the player: refresh the position (and duration for
            # media whose duration was unknown at scan time) without touching
            # the status. Safe to call every few seconds.
            if "position_s" in payload:
                row.position_s = _clamp_position(payload["position_s"], duration)
            if row.duration_s in (0, None) and duration > 0:
                row.duration_s = duration

        if command in ("PLAY", "PAUSE", "RESUME", "SEEK", "STOP"):
            record_history(db, auth.user.id, row.media_id, row.position_s, duration)
        row.revision += 1
        row.updated_at = now()
        if command not in QUIET_COMMANDS:
            _event(db, auth.user.id, row.id, row.media_id, command.lower(),
                   row.position_s, origin_device_id or "")
        db.commit()
        payload_out = session_dict(db, row)
        revision = row.revision
    _broadcast(auth.user.id, {
        "type": "playback_state", "session": payload_out, "revision": revision,
        "origin_device_id": origin_device_id, "command": command,
        "ts": now().isoformat()})
    return payload_out


def list_sessions(auth: CinemaAuth, include_ended: bool = False) -> list[dict]:
    with SessionLocal() as db:
        stmt = select(CinemaSession).where(CinemaSession.user_id == auth.user.id)
        if not include_ended:
            stmt = stmt.where(CinemaSession.status.in_(ACTIVE))
        rows = db.scalars(stmt.order_by(CinemaSession.updated_at.desc()).limit(50)).all()
        return [session_dict(db, r) for r in rows]


def get_session(auth: CinemaAuth, session_id: str) -> dict:
    with SessionLocal() as db:
        row = db.get(CinemaSession, session_id)
        if row is None or row.user_id != auth.user.id:
            raise HTTPException(404, "Session not found")
        return session_dict(db, row)


def stop_session(auth: CinemaAuth, session_id: str) -> dict:
    return apply_command(auth, session_id, "STOP")


def prune_events(db, user_id: int, keep: int = 500) -> None:
    keep_ids = [r.id for r in db.scalars(
        select(CinemaEvent.id).where(CinemaEvent.user_id == user_id)
        .order_by(CinemaEvent.id.desc()).limit(keep)).all()]
    if not keep_ids:
        return
    db.execute(delete(CinemaEvent).where(CinemaEvent.user_id == user_id,
                                         CinemaEvent.id.notin_(keep_ids)))
