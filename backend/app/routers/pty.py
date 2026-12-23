"""Interactive PTY terminal — admin only, runs as the NEXUS service user (never root).

The shell inherits the service account's (deliberately tiny) privileges: it can
read NEXUS' own data and the file roots it is allowed to reach, nothing more.
Every session open/close is written to the audit trail.
"""
from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import signal
import struct
import termios
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from .. import config, rbac, security
from ..audit import audit
from ..db import SessionLocal, now
from ..models import AuthSession, User

router = APIRouter()

MAX_SESSIONS = 3
_active = {"count": 0}


def _ws_auth(ws: WebSocket) -> User | None:
    token = ws.query_params.get("token", "") or ws.cookies.get(config.COOKIE_NAME, "")
    if not token:
        return None
    th = security._hash_token(token)
    with SessionLocal() as db:
        s = db.scalar(select(AuthSession).where(AuthSession.token_hash == th))
        if s is None or s.revoked or s.expires_at < now():
            return None
        return db.get(User, s.user_id)


@router.websocket("/api/terminal/pty")
async def pty_terminal(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and urlparse(origin).netloc != ws.headers.get("host", ""):
        await ws.close(code=4003)
        return
    user = _ws_auth(ws)
    if user is None:
        await ws.close(code=4001)
        return
    if rbac.role_of(user) != "admin":
        await ws.close(code=4003)
        return
    if _active["count"] >= MAX_SESSIONS:
        await ws.accept()
        await ws.send_text("\r\n[nexus] session limit reached (3 concurrent terminals)\r\n")
        await ws.close()
        return

    await ws.accept()
    master, slave = pty.openpty()
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "HOME": os.path.expanduser("~"), "TERM": "xterm-256color", "LANG": "C.UTF-8",
           "PS1": "\\[\\e[38;5;45m\\]nexus\\[\\e[0m\\]:\\w\\$ "}
    try:
        proc = await asyncio.create_subprocess_exec(
            "/bin/bash", "-i", stdin=slave, stdout=slave, stderr=slave, env=env,
            cwd=str(config.WORKSPACE), start_new_session=True)
    except OSError as e:
        os.close(master)
        os.close(slave)
        await ws.send_text(f"\r\n[nexus] cannot start shell: {e}\r\n")
        await ws.close()
        return
    os.close(slave)
    _active["count"] += 1
    audit("terminal.open", user=user.username, target=f"pid={proc.pid}")

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def _on_readable() -> None:
        try:
            data = os.read(master, 65536)
        except OSError:
            data = b""
        queue.put_nowait(data)

    loop.add_reader(master, _on_readable)

    async def pump_out() -> None:
        while True:
            data = await queue.get()
            if not data:
                return
            await ws.send_text(data.decode("utf-8", "replace"))

    async def pump_in() -> None:
        while True:
            msg = await ws.receive_text()
            if msg.startswith("\x01resize:"):
                try:
                    cols, rows = (int(x) for x in msg[8:].split(","))
                    fcntl.ioctl(master, termios.TIOCSWINSZ,
                                struct.pack("HHHH", rows, cols, 0, 0))
                except (ValueError, OSError):
                    pass
                continue
            try:
                os.write(master, msg.encode())
            except OSError:
                return

    try:
        await asyncio.gather(pump_out(), pump_in())
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception:
        pass
    finally:
        try:
            loop.remove_reader(master)
        except (ValueError, OSError):
            pass
        try:
            os.close(master)
        except OSError:
            pass
        if proc.returncode is None:
            try:
                proc.send_signal(signal.SIGTERM)
                await asyncio.wait_for(proc.wait(), timeout=3)
            except (asyncio.TimeoutError, ProcessLookupError):
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
        _active["count"] = max(0, _active["count"] - 1)
        audit("terminal.close", user=user.username, target=f"pid={proc.pid}")
        try:
            await ws.close()
        except Exception:
            pass
