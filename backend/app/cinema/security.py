"""Cinema authentication and authorization.

Cinema accounts are independent from NEXUS administrator accounts. Passwords use
the same scrypt parameters as NEXUS (`security.hash_password`), but the token
tables, dependencies and rate limiter are separate so a cinema token can never be
accepted by an admin endpoint (and vice versa).

Raw access/refresh tokens are returned exactly once and stored only as an
HMAC-SHA256 hash keyed with the server's session secret.
"""
from __future__ import annotations

import datetime as dt
import re
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from .. import config, security
from ..db import SessionLocal, now
from .models import CinemaDevice, CinemaToken, CinemaUser

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
DEVICE_KINDS = {"tv", "mobile", "web"}


def hash_token(token: str) -> str:
    return security._hash_token(token)


def hash_password(password: str) -> str:
    return security.hash_password(password)


def verify_password(password: str, stored: str) -> bool:
    return security.verify_password(password, stored)


def new_device_id() -> str:
    return secrets.token_hex(16)


def new_session_id() -> str:
    return secrets.token_hex(16)


# ---- per-IP login throttling (separate namespace from the admin limiter) ----
_failures: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=10))
MAX_FAILURES, WINDOW_S = 5, 15 * 60


def _key(ip: str) -> str:
    return f"cinema:{ip}"


def login_allowed(ip: str) -> bool:
    q = _failures[_key(ip)]
    while q and time.time() - q[0] > WINDOW_S:
        q.popleft()
    return len(q) < MAX_FAILURES


def login_failed(ip: str) -> None:
    _failures[_key(ip)].append(time.time())


def clear_failures(ip: str) -> None:
    _failures.pop(_key(ip), None)


def retry_in_s(ip: str) -> int:
    q = _failures[_key(ip)]
    if len(q) < MAX_FAILURES:
        return 0
    return max(0, int(WINDOW_S - (time.time() - q[0]))) + 1


# ---- tokens ----
def _issue(db, user_id: int, kind: str, ttl_s: int,
           device_id: str | None) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(CinemaToken(token_hash=hash_token(raw), user_id=user_id,
                       device_id=device_id, kind=kind,
                       expires_at=now() + dt.timedelta(seconds=ttl_s)))
    return raw


def issue_pair(db, user_id: int, device_id: str | None) -> tuple[str, str]:
    """Return (access_token, refresh_token). Caller commits."""
    access = _issue(db, user_id, "access", config.CINEMA_ACCESS_TTL_S, device_id)
    refresh = _issue(db, user_id, "refresh", config.CINEMA_REFRESH_TTL_S, device_id)
    return access, refresh


def revoke_token(db, token_hash: str) -> None:
    row = db.scalar(select(CinemaToken).where(CinemaToken.token_hash == token_hash))
    if row is not None:
        row.revoked = True


def revoke_user_tokens(db, user_id: int, kind: str | None = None) -> int:
    q = select(CinemaToken).where(CinemaToken.user_id == user_id)
    if kind:
        q = q.where(CinemaToken.kind == kind)
    rows = db.scalars(q).all()
    for row in rows:
        row.revoked = True
    return len(rows)


def revoke_device_tokens(db, device_id: str) -> int:
    rows = db.scalars(select(CinemaToken).where(
        CinemaToken.device_id == device_id)).all()
    for row in rows:
        row.revoked = True
    return len(rows)


@dataclass
class CinemaAuth:
    user: CinemaUser
    token: CinemaToken
    device: CinemaDevice | None

    @property
    def device_id(self) -> str | None:
        return self.device.id if self.device else None


def authenticate(token: str) -> CinemaAuth | None:
    """Validate a raw access token. Returns None instead of raising so the
    WebSocket handshake can close with a precise code."""
    if not token:
        return None
    th = hash_token(token)
    with SessionLocal() as db:
        row = db.scalar(select(CinemaToken).where(CinemaToken.token_hash == th))
        if row is None or row.revoked or row.kind != "access":
            return None
        if row.expires_at <= now():
            return None
        user = db.get(CinemaUser, row.user_id)
        if user is None or not user.active:
            return None
        device = None
        if row.device_id:
            device = db.get(CinemaDevice, row.device_id)
            if device is None or device.status == "revoked":
                return None
        row.last_used_at = now()
        db.commit()
        return CinemaAuth(user=user, token=row, device=device)


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    return None


def current_cinema(request: Request) -> CinemaAuth:
    token = _bearer(request)
    if not token:
        raise HTTPException(401, "Missing bearer token", headers={
            "WWW-Authenticate": "Bearer realm=\"nexus-cinema\""})
    auth = authenticate(token)
    if auth is None:
        raise HTTPException(401, "Invalid or expired token", headers={
            "WWW-Authenticate": "Bearer realm=\"nexus-cinema\""})
    request.state.cinema_user_id = auth.user.id
    request.state.cinema_device_id = auth.device_id
    return auth


def approved_device(auth: CinemaAuth = Depends(current_cinema)) -> CinemaAuth:
    """Streaming and playback require an approved device. Pending TVs can still
    browse so they can show the pairing screen."""
    if auth.device is None:
        raise HTTPException(403, "This token has no device")
    if auth.device.status != "approved":
        raise HTTPException(403, "Device is not approved",
                            headers={"X-NEXUS-Device-Status": auth.device.status})
    return auth


def device_status_or_403(auth: CinemaAuth) -> CinemaAuth:
    return approved_device(auth)  # pragma: no cover - thin alias for clarity


def touch_device(auth: CinemaAuth, ip: str = "", ua: str = "") -> None:
    if auth.device is None:
        return
    with SessionLocal() as db:
        dev = db.get(CinemaDevice, auth.device.id)
        if dev is not None:
            dev.last_seen_at = now()
            dev.last_ip = ip[:64]
            if ua:
                dev.user_agent = ua[:256]
            db.commit()


def normalize_username(value: str) -> str:
    return (value or "").strip().lower()


def validate_username(value: str) -> str:
    uname = normalize_username(value)
    if not USERNAME_RE.match(uname):
        raise HTTPException(400, "Username must be 3-32 characters: letters, "
                                 "digits, dot, dash or underscore")
    return uname


def validate_password(value: str) -> str:
    if not isinstance(value, str) or not (8 <= len(value) <= 128):
        raise HTTPException(400, "Password must be 8-128 characters")
    return value
