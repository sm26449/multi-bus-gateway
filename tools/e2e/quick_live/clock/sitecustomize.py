# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""quick_live only: the gateway's wall clock is the host's plus the seconds in /clock/offset, so a step of
the clock can be made for one container without touching the host. The monotonic clock is left alone."""
import time

_real = time.time
_at = [0.0, 0.0]


def _time():
    now = time.monotonic()
    if now - _at[0] > 0.2:
        _at[0] = now
        try:
            with open('/clock/offset') as f:
                _at[1] = float(f.read() or 0)
        except (OSError, ValueError):
            pass
    return _real() + _at[1]


time.time = _time
