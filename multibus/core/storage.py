# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Whether the configuration directory can be written, in words.

A full disk used to be a bare "HTTP 500" on the page that saved, and nothing anywhere else.
``look`` is asked by the Status page and the harvester every few seconds: it reads two numbers
and writes nothing, except after a write that failed, when a small file says whether it works again.
"""
from __future__ import annotations

import errno
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from multibus.core import why

LOW_BYTES = 100 * 1024 * 1024            # low: under both, so a small card with room left is not
LOW_PCT = 10.0
LOW_ENDS = 1.2                           # and it stays low until there is a fifth more than that
FULL_BYTES = 1024 * 1024                 # a save needs a temporary copy beside the file
_FULL = (errno.ENOSPC, errno.EDQUOT)
_REFUSED = (errno.EROFS, errno.EACCES, errno.EPERM)
_lock = threading.Lock()
_failed: Dict[str, str] = {}             # directory -> code of the last write that failed
_low: set = set()                        # directories that were low at the last look


def code_of(e: Any, cfg_dir: Any = None) -> str:
    """'disk_full', 'disk_readonly' or '' for an error (or what caused it) of a write. A refused
    permission counts only for a file of the configuration directory: a serial port has its own words."""
    seen = 0
    while isinstance(e, BaseException) and seen < 5:
        no = getattr(e, 'errno', None)
        if no in _FULL:
            return 'disk_full'
        if no in _REFUSED and cfg_dir is not None and _inside(getattr(e, 'filename', None), cfg_dir):
            return 'disk_readonly'
        e, seen = getattr(e, 'cause', None) or e.__cause__, seen + 1
    return ''


def _inside(name: Any, cfg_dir: Any) -> bool:
    if not isinstance(name, (str, os.PathLike)):
        return False
    try:
        return Path(name).absolute().is_relative_to(Path(cfg_dir).absolute())
    except (OSError, ValueError):
        return False


def said(e: BaseException, cfg_dir: Any = None) -> str:
    """The error of a write, in words when it is the disk's; else its own text."""
    code = code_of(e, cfg_dir)
    return why.reason(code, where=str(cfg_dir or 'the configuration directory')) if code else f"{type(e).__name__}: {e}"


def note(e: BaseException, cfg_dir: Any) -> Optional[why.Reason]:
    """A write failed: remembered until one works again. None when it was not the disk."""
    code = code_of(e, cfg_dir)
    if not code:
        return None
    with _lock:
        _failed[str(cfg_dir)] = code
    return why.reason(code, where=str(cfg_dir))


def _works(cfg_dir: Path) -> bool:
    p = cfg_dir / '.write-test.tmp'
    try:
        with open(p, 'wb') as f:
            f.write(b'\0' * 65536)
            f.flush()
            os.fsync(f.fileno())
        return True
    except OSError:
        return False
    finally:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def look_at(config: Any) -> Dict[str, Any]:
    """``look`` at the directory of a configuration (one that has no file is fine)."""
    path = getattr(config, 'config_path', None)
    return look(Path(path).parent) if path else {'ok': True, 'state': 'ok', 'why': None, 'text': ''}


def look(cfg_dir: Any) -> Dict[str, Any]:
    """{ok, state: ok|low|full|readonly, free_mb, free_pct, why}. Never raises."""
    d, key = Path(cfg_dir), str(cfg_dir)
    free = pct = None
    state = 'ok'
    try:
        s = os.statvfs(d)
        free, total = s.f_bavail * s.f_frsize, s.f_blocks * s.f_frsize
        pct = 100.0 * free / total if total else None
        if s.f_flag & os.ST_RDONLY or not os.access(d, os.W_OK):
            state = 'readonly'
        elif total and free < FULL_BYTES:
            state = 'full'
        else:
            more = LOW_ENDS if key in _low else 1.0
            low = bool(total) and free < LOW_BYTES * more and pct < LOW_PCT * more
            (_low.add if low else _low.discard)(key)
            state = 'low' if low else 'ok'
    except OSError:
        pass                                  # not known: a save will say it
    with _lock:
        failed = _failed.get(key)
    if failed and state in ('ok', 'low'):
        if _works(d):
            with _lock:
                _failed.pop(key, None)
        else:
            state = 'full' if failed == 'disk_full' else 'readonly'
    mb = None if free is None else round(free / 1048576)
    reason = None if state == 'ok' else (why.reason('disk_low', where=key, mb=mb) if state == 'low' else
                                         why.reason('disk_full' if state == 'full' else 'disk_readonly', where=key))
    return {'ok': state in ('ok', 'low'), 'state': state, 'free_mb': mb,
            'free_pct': None if pct is None else round(pct, 1), 'why': why.wire(reason),
            'text': str(reason) if reason else ''}
