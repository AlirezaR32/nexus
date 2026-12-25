"""Per-user WebSocket fan-out.

The hub keeps sockets grouped by cinema user so a phone and a TV signed into the
same account see the same playback state. Sends always run on the event loop;
`broadcast_user_threadsafe` lets sync REST handlers schedule a broadcast.
"""
from __future__ import annotations

import asyncio
import contextlib
import threading

from starlette.websockets import WebSocket


class CinemaNotifier:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self._conns: dict[int, dict[str, set[WebSocket]]] = {}
        self._lock = threading.Lock()

    def set_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        self.loop = loop

    def register(self, user_id: int, device_id: str, ws: WebSocket) -> None:
        with self._lock:
            self._conns.setdefault(user_id, {}).setdefault(device_id, set()).add(ws)

    def unregister(self, user_id: int, device_id: str, ws: WebSocket) -> None:
        with self._lock:
            devices = self._conns.get(user_id)
            if not devices:
                return
            devices.get(device_id, set()).discard(ws)
            if not devices.get(device_id):
                devices.pop(device_id, None)
            if not devices:
                self._conns.pop(user_id, None)

    async def broadcast_user(self, user_id: int, payload: dict,
                             exclude_device: str | None = None) -> None:
        with self._lock:
            targets: list[WebSocket] = []
            for dev_id, sockets in self._conns.get(user_id, {}).items():
                if exclude_device and dev_id == exclude_device:
                    continue
                targets.extend(sockets)
        for ws in targets:
            with contextlib.suppress(Exception):
                await ws.send_json(payload)

    def broadcast_user_threadsafe(self, user_id: int, payload: dict,
                                  exclude_device: str | None = None) -> None:
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        with contextlib.suppress(RuntimeError):
            asyncio.run_coroutine_threadsafe(
                self.broadcast_user(user_id, payload, exclude_device), loop)

    async def send_device(self, user_id: int, device_id: str, payload: dict) -> None:
        with self._lock:
            targets = list(self._conns.get(user_id, {}).get(device_id, set()))
        for ws in targets:
            with contextlib.suppress(Exception):
                await ws.send_json(payload)

    def counts(self) -> dict:
        with self._lock:
            return {uid: sum(len(s) for s in devices.values())
                    for uid, devices in self._conns.items()}

    def connected_devices(self, user_id: int) -> set[str]:
        """Device ids with at least one live WebSocket right now.

        This is the only reliable "the TV is actually here" signal: a device
        that has an open socket is running the app, anything else is offline
        regardless of what its `last_seen_at` says.
        """
        with self._lock:
            return set(self._conns.get(user_id, {}).keys())


notifier = CinemaNotifier()
