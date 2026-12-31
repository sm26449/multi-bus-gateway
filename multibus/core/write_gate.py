# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The bundle-apply guard for the stores that keep their own file beside
config.yaml (A5-08b, ADR-0058).

Rules, sequences, quick actions, virtual meters and their templates, user device templates,
passkeys, MQTT discovery and attributes do not write through ``Config``.
``create_api`` registers its ``Config`` here; each of those stores wraps its file
changes in ``writing(path)``. While another thread applies a bundle (import,
snapshot restore, partner install) the write is refused at once with
``ConfigSaveBlocked`` (409) and nothing on disk changes.

A store that reads its file, changes it and writes it back takes ``epoch(path)``
at the read and passes it as ``writing(path, since=...)``: a restore that ran in
between refuses the write instead of letting the pre-restore copy back.

The gate is the innermost lock: nothing else is acquired inside it. A path with
no registered ``Config`` above it (a store used on its own, a tool, a test) is
not gated.
"""
from __future__ import annotations

import contextlib
import logging
import os
import threading
import weakref
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_gates: "dict[str, weakref.ref]" = {}     # resolved config directory → Config

RESTORED_MEANWHILE = ("the configuration was restored or imported meanwhile — nothing was "
                      "changed; reload and try again")


def _real(path) -> str:
    """The resolved path, also for a file that does not exist yet."""
    p = os.path.abspath(os.fspath(path))
    head, tail = os.path.split(p)
    return os.path.join(os.path.realpath(head), tail) if not os.path.exists(p) else os.path.realpath(p)


def register(config) -> None:
    """Gate the files under ``config``'s directory by its apply guard."""
    d = _real(config.config_path.parent)
    with _lock:
        old = _gates.get(d)
        if old is not None and old() is not None and old() is not config:
            logger.warning("write gate: %s was registered by another configuration; replaced", d)
        _gates[d] = weakref.ref(config)


def _config_for(path):
    p = _real(path)
    with _lock:
        best, cfg = "", None
        for d, ref in list(_gates.items()):
            c = ref()
            if c is None:
                del _gates[d]
                continue
            if (p == d or p.startswith(d + os.sep)) and len(d) > len(best):
                best, cfg = d, c
    return cfg


def epoch(path) -> Optional[int]:
    """The apply epoch of the configuration ``path`` belongs to (None: not gated)."""
    cfg = _config_for(path)
    return None if cfg is None else cfg.apply_epoch


def check(path, since: Optional[int] = None) -> None:
    """Raise ConfigSaveBlocked now if a write to ``path`` would be refused."""
    cfg = _config_for(path)
    if cfg is not None:
        _refuse_if_busy(cfg, since)


def _refuse_if_busy(cfg, since) -> None:
    cfg._guard_apply()
    if since is not None and cfg.apply_epoch != since:
        from multibus.core.config.models import ConfigSaveBlocked
        raise ConfigSaveBlocked(RESTORED_MEANWHILE)


@contextlib.contextmanager
def writing(path, since: Optional[int] = None) -> Iterator[None]:
    """Hold the gate for ``path``'s file changes; refuse during another thread's apply."""
    cfg = _config_for(path)
    if cfg is None:
        yield
        return
    with cfg._side_lock:
        _refuse_if_busy(cfg, since)
        yield
