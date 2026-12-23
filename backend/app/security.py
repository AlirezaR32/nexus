"""Auth: scrypt password hashing, opaque session tokens, login rate limiting,
cookie-based dependency, network allowlist. No secrets ever returned to the client."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select, delete

from . import config
from .db import SessionLocal, new_token, now
from .models import AuthSession, User

_cached_secret: bytes | None = None

def _secret() -> bytes:
    """Server-side pepper for token hashing. Random per install (written 0600)."""
    global _cached_secret
    if _cached_secret:
        return _cached_secret
    env = os.environ.get("NEXUS_SESSION_SECRET")
    if env:
        _cached_secret = env.encode()
        return _cached_secret
    try:
        data = config.SECRET_FILE.read_bytes().strip()
        if data:
            _cached_secret = data
            return data
    except OSError:
        pass
    data = new_token().encode()
    try:
        config.SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        config.SECRET_FILE.write_bytes(data)
        os.chmod(config.SECRET_FILE, 0o600)
    except OSError:
        pass
    _cached_secret = data
    return data

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, dk_hex = stored.split("$")
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex),
                            n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False

def _hash_token(token: str) -> str:
    return hmac.new(_secret(), token.encode(), hashlib.sha256).hexdigest()

# ---- login rate limit: 5 failures / 15 min per IP ----
_failures: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=10))
MAX_FAILURES, WINDOW_S = 5, 15 * 60

def login_allowed(ip: str) -> bool:
    q = _failures[ip]
    while q and time.time() - q[0] > WINDOW_S:
        q.popleft()
    return len(q) < MAX_FAILURES

def login_failed(ip: str) -> None:
    _failures[ip].append(time.time())

def clear_login_failures(ip: str) -> None:
    """A successful sign-in immediately clears that IP's failure window."""
    _failures.pop(ip, None)

def lock_status(ip: str) -> dict:
    """Remaining attempts and seconds until the window frees up (for the UI)."""
    q = _failures[ip]
    while q and time.time() - q[0] > WINDOW_S:
        q.popleft()
    if len(q) < MAX_FAILURES:
        return {"locked": False, "remaining": MAX_FAILURES - len(q), "retry_in_s": 0}
    return {"locked": True, "remaining": 0,
            "retry_in_s": max(0, int(WINDOW_S - (time.time() - q[0]))) + 1}

# ---- sessions ----
def create_session(db, user_id: int, ip: str = "", user_agent: str = "") -> str:
    token = new_token()
    db.add(AuthSession(token_hash=_hash_token(token), user_id=user_id,
                       expires_at=now() + __import__("datetime").timedelta(
                           seconds=config.SESSION_TTL_S),
                       ip=ip[:64], user_agent=user_agent[:256]))
    db.commit()
    return token

def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(config.COOKIE_NAME, token, max_age=config.SESSION_TTL_S,
                        httponly=True, samesite="strict",
                        secure=os.environ.get("NEXUS_HTTPS", "0") == "1", path="/")

def clear_cookie(response: Response) -> None:
    response.delete_cookie(config.COOKIE_NAME, path="/")

def _bearer_token(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    return None

def current_user(request: Request) -> User:
    """FastAPI dependency. Cookie (browser) or Bearer token (WS/tests)."""
    token = request.cookies.get(config.COOKIE_NAME) or _bearer_token(request)
    if not token:
        raise HTTPException(401, "Not authenticated")
    th = _hash_token(token)
    with SessionLocal() as db:
        sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == th))
        if sess is None or sess.revoked or sess.expires_at < now():
            raise HTTPException(401, "Session expired")
        user = db.get(User, sess.user_id)
        if user is None or not user.active:
            raise HTTPException(401, "Account disabled")
        request.state.username = user.username
        request.state.role = getattr(user, "role", "admin")
        request.state.token_hash = th
        return user

def revoke_session(request: Request) -> None:
    token_hash = getattr(request.state, "token_hash", None)
    if token_hash:
        with SessionLocal() as db:
            db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))
            db.commit()

def revoke_all(user_id: int) -> None:
    with SessionLocal() as db:
        db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
        db.commit()

def require_same_origin(request: Request) -> None:
    """CSRF guard for unsafe methods (cookie auth)."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    if origin:
        host = request.headers.get("host", "")
        from urllib.parse import urlparse
        p = urlparse(origin)
        if p.netloc != host:
            raise HTTPException(403, "Origin mismatch")

# ---- network allowlist (default: loopback + RFC1918 + Tailscale CGNAT) ----
_NETS = []
for _n in config.ALLOWED_NETS:
    try:
        _NETS.append(ipaddress.ip_network(_n.strip(), strict=False))
    except ValueError:
        pass

def ip_allowed(ip: str) -> bool:
    if config.ALLOW_PUBLIC:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    # tailscale IPv6 ULA + link-local are covered by fd7a:.../48 / ::1
    return any(addr in n for n in _NETS)
