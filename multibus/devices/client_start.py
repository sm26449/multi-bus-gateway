# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A started client is owned (ADR-0062 D6, CX-FLOW-02).

A device's client connects in the background: seconds on a slow gateway, up to
half a minute at boot. A client let go meanwhile (its device edited, deleted,
restarted) used to come up afterwards and poll for ever, beside its successor,
with nothing left that could stop it.

``start(client)``: connect, then poll — if it is still wanted.
``retire(client)``: let it go for good. What is only stopped for a while (an
in-place reconnect, a standby) calls ``disconnect()`` as before.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Optional

logger = logging.getLogger(__name__)

_NEW = threading.Lock()


def _lock_of(client: Any) -> threading.Lock:
    with _NEW:
        lk = client.__dict__.get('_start_lock')
        if lk is None:
            lk = client.__dict__['_start_lock'] = threading.Lock()
        return lk


def retired(client: Any) -> bool:
    return client.__dict__.get('_retired') is True


def _mark(client: Any) -> None:
    if not hasattr(client, '__dict__'):
        return
    client._retired = True
    for _src, part in list(client.__dict__.get('parts') or ()):       # a unit read by several ways
        _mark(part)
    conn = client.__dict__.get('connection')                          # its socket never opens again
    if conn is not None and hasattr(conn, '_retired'):
        conn._retired = True


def start(client: Any) -> Optional[bool]:
    """Connect and start polling. True / False: what the first connect said (the
    pollers retry either way); None: it was let go, nothing runs."""
    lock = _lock_of(client)
    if retired(client):
        return None
    ok = bool(client.connect())
    with lock:                       # with retire(): polling started and is stopped, or never starts
        if not retired(client):
            client.start_polling()
            return ok
    client.disconnect()              # what the late connect opened
    return None


def retire(client: Any) -> None:
    """Stop a client for good. Its connect may still be running: it is closed
    again when it ends (start), and never polls."""
    if client is None:
        return
    with _lock_of(client):
        _mark(client)
    client.disconnect()
