# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The WebSocket fan-out: a bounded set of live connections, broadcast
concurrently with a per-send timeout so one wedged client cannot stall the
others or the event loop."""
import asyncio
import json
import logging
from typing import Callable, Dict, Optional, Set

from fastapi import WebSocket

# kept as the api channel (not __name__) so a /ws line still reads
# "multibus.api" for whoever filters or captures on that logger
logger = logging.getLogger("multibus.api")


class WebSocketManager:
    """Manages WebSocket connections and broadcasts."""

    MAX_CONNECTIONS = 64        # bound FD/memory use; a monitor UI needs a handful

    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self.lock = asyncio.Lock()
        self._allowed: Dict[WebSocket, Callable[[], bool]] = {}   # may this one still listen?
        self._closing: Set[asyncio.Task] = set()    # a task nobody holds may be collected

    async def connect(self, websocket: WebSocket,
                      allowed: Optional[Callable[[], bool]] = None) -> bool:
        """``allowed`` is asked before every message: a session ended or expired
        after the connection was made gets nothing more (CX-SEC-02)."""
        await websocket.accept()
        async with self.lock:
            n = len(self.active_connections)
            refused = n >= self.MAX_CONNECTIONS
            if not refused:
                self.active_connections.add(websocket)
                if allowed is not None:
                    self._allowed[websocket] = allowed
        if refused:
            # refuse rather than accumulate to FD exhaustion. Close OUTSIDE the
            # lock — the close handshake against a wedged client must not hold
            # self.lock and stall connect/disconnect/broadcast (all share it).
            logger.warning("WebSocket refused: %d active (cap %d)", n, self.MAX_CONNECTIONS)
            await websocket.close(code=1013)   # try again later
            return False
        logger.info(f"WebSocket connected. Active: {n + 1}")
        return True

    async def disconnect(self, websocket: WebSocket):
        async with self.lock:
            self.active_connections.discard(websocket)
            self._allowed.pop(websocket, None)
        logger.info(f"WebSocket disconnected. Active: {len(self.active_connections)}")

    def may_listen(self, websocket: WebSocket) -> bool:
        allowed = self._allowed.get(websocket)
        return allowed is None or allowed()

    async def broadcast(self, message: Dict):
        """Broadcast message to all connected clients."""
        # Snapshot the connections under the lock, then send OUTSIDE it: a slow
        # or wedged client's send_text must not hold the lock and stall
        # connect/disconnect and every other broadcast. Each send is bounded by
        # a timeout so one stuck socket can't block the whole fan-out.
        async with self.lock:
            ended = [c for c in self.active_connections if not self.may_listen(c)]
            for conn in ended:
                self.active_connections.discard(conn)
                self._allowed.pop(conn, None)
            conns = list(self.active_connections)
        for conn in ended:
            self._close_later(conn, 1008)
        if not conns:
            return
        data = json.dumps(message)

        # Fan out CONCURRENTLY: a sequential loop makes one slow client add its
        # full 5 s timeout to every client behind it (up to MAX_CONNECTIONS×5 s
        # per broadcast, backing up the event loop). gather bounds the whole
        # fan-out to the slowest single send instead.
        async def _send(conn):
            try:
                await asyncio.wait_for(conn.send_text(data), timeout=5)
                return None
            except Exception:  # noqa: BLE001 — timeout or send error → drop it
                return conn
        disconnected = [c for c in await asyncio.gather(*(_send(c) for c in conns)) if c]
        if disconnected:
            async with self.lock:
                for conn in disconnected:
                    self.active_connections.discard(conn)
                    self._allowed.pop(conn, None)
            # …and closed: its endpoint still answers pings, so a page dropped
            # after a stall would read "connected" over values that never move
            # again (UI-TRUTH-4). Not awaited — a wedged client's close must not
            # hold the next broadcast.
            for conn in disconnected:
                self._close_later(conn, 1011)

    def _close_later(self, conn, code: int) -> None:
        task = asyncio.create_task(self._close_dropped(conn, code))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    async def _close_dropped(self, conn, code: int = 1011):
        try:
            await asyncio.wait_for(conn.close(code=code), timeout=5)
        except Exception:  # noqa: BLE001 — already closed, or never will be
            pass
