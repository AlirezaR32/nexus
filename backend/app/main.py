"""NEXUS main — FastAPI app, WS live metrics, PTY terminal, static frontend."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import traceback
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, security
from .adapters import system
from .cinema import router_admin as cinema_admin
from .cinema import router_client as cinema_client
from .cinema import router_music as cinema_music
from .cinema import ws as cinema_ws
from .cinema import library as cinema_library
from .cinema.notifier import notifier as cinema_notifier
from .db import init_db
from .telegram import service as telegram_service
from .telegram.bot import get_bot
from .telegram.monitor import monitor
from .telegram.service import start_agent_worker
from .telegram.vpnproxy import vpn_proxy
from .routers import (admin, agents, ai, approvals, core, crush as crush_router, data,
                      downloads, logs, ops, providers, pty, sessions, terminal, vpn,
                      cinema, telegram)
@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    note = core.bootstrap_admin()
    if note:
        print(f"[nexus] {note}")
    system.start_threads()
    cinema_notifier.set_loop(asyncio.get_event_loop())
    _vpn_port = (telegram_service.get_setting("telegram.vpn_proxy_port", "") or "").strip()
    vpn_proxy.configure(telegram_service.get_setting("telegram.vpn_node", ""),
                        int(_vpn_port) if _vpn_port.isdigit() else None)
    start_agent_worker()
    get_bot().start()
    monitor.start()
    # Jellyfin-like automatic artwork after scans.
    if config.CINEMA_AUTO_ENRICH:
        cinema_library.start_enrich_worker()
    app.state.ws_task = asyncio.get_event_loop().create_task(_ws_loop())
    yield
    task = getattr(app.state, "ws_task", None)
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="NEXUS", version=config.APP_VERSION, docs_url=None,
              redoc_url=None, lifespan=lifespan)

for r in (core.router, ops.router, data.router, downloads.router, vpn.router, cinema.router, ai.router, terminal.router,
          agents.router, sessions.router, crush_router.router, providers.router,
          approvals.router, logs.router, admin.router, pty.router,
          cinema_client.public, cinema_client.router, cinema_admin.router,
          cinema_admin.write, cinema_ws.router, cinema_music.router,
          telegram.router, telegram.admin):
    app.include_router(r)


@app.exception_handler(Exception)
async def unhandled_exception(request, exc: Exception):
    """Never leak a bare 'HTTP 500' to the UI: return a diagnosable JSON body and
    log the full traceback to the journal."""
    logging.getLogger("nexus").error(
        "500 on %s %s\n%s", request.method, request.url.path, traceback.format_exc())
    return JSONResponse(
        {"detail": f"Internal error: {type(exc).__name__}: {str(exc)[:200]} — "
                   f"full traceback: journalctl -u nexus"},
        status_code=500)


@app.middleware("http")
async def guards(request, call_next):
    ip = request.client.host if request.client else ""
    # 1) private-network only (loopback + RFC1918 + Tailscale) unless explicitly opened
    if not security.ip_allowed(ip):
        return JSONResponse({"detail": "Network not allowed"}, status_code=403)
    # 2) CSRF origin check for state-changing calls
    try:
        security.require_same_origin(request)
    except Exception:
        return JSONResponse({"detail": "Origin mismatch"}, status_code=403)
    response = await call_next(request)
    # 3) never cache personalised data
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
    return response


# ---------- WebSocket live metrics ----------

class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.lock = asyncio.Lock()

    async def join(self, ws: WebSocket):
        await ws.accept()
        async with self.lock:
            self.clients.add(ws)

    async def leave(self, ws: WebSocket):
        async with self.lock:
            self.clients.discard(ws)

    async def broadcast(self, payload: dict):
        async with self.lock:
            targets = list(self.clients)
        for ws in targets:
            with contextlib.suppress(Exception):
                await ws.send_text(json.dumps(payload))


hub = Hub()

async def _ws_loop():
    interval = max(2, config.METRICS_INTERVAL_S)
    tick = 0
    while True:
        try:
            await asyncio.sleep(interval)
            snap = await asyncio.to_thread(system.snapshot)
            await hub.broadcast({"type": "metrics",
                                 "data": {k: snap[k] for k in
                                          ("cpu", "mem", "net", "temps", "uptime_s", "ts")}})
            tick += 1
            if tick % 12 == 0:  # ~every minute: disks usage refresh (cheap)
                disks, _ = await asyncio.to_thread(system.real_disks)
                await hub.broadcast({"type": "disks", "data": disks})
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(interval)


def _verify_ws_token(token: str) -> bool:
    if not token:
        return False
    from sqlalchemy import select
    from .db import SessionLocal, now
    from .models import AuthSession
    th = security._hash_token(token)
    with SessionLocal() as db:
        s = db.scalar(select(AuthSession).where(AuthSession.token_hash == th))
        return bool(s and not s.revoked and s.expires_at > now())


@app.websocket("/api/metrics/live")
async def ws_live(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin:
        from urllib.parse import urlparse
        if urlparse(origin).netloc != ws.headers.get("host", ""):
            await ws.close(code=4003)
            return
    token = ws.query_params.get("token", "") or ws.cookies.get(config.COOKIE_NAME, "")
    if not _verify_ws_token(token):
        await ws.close(code=4001)
        return
    await hub.join(ws)
    await ws.send_text(json.dumps({"type": "hello",
                                   "data": {"interval_s": config.METRICS_INTERVAL_S}}))
    try:
        while True:
            await ws.receive_text()  # keepalive pings from client
    except WebSocketDisconnect:
        pass
    finally:
        await hub.leave(ws)


# ---------- static frontend (built bundle — no Node on the server) ----------

DIST = Path(config.FRONTEND_DIST)
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")
