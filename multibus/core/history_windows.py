# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a stored value was over a stretch of time (ADR-0078).

A value is stored when it changes, so its points say when it changed and not how long it lasted: the
mean of the points is not the mean of the time (HIST-AVG-1)."""
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

HOLD_MIN_S = 900.0
HOLD_ALIVE_S = 86400.0      # no heartbeat to go by: while its device still writes something


class Window(NamedTuple):
    mean: float
    low: float
    high: float
    last: float
    secs: float          # for how much of the window the value was known


def hold_for(*seconds: float) -> float:
    """How long a value stands with nothing after it: twice the longest of its device's heartbeat, poll
    interval and write interval, and a minute."""
    return max(HOLD_MIN_S, 2.0 * max(0.0, *seconds) + 60.0)


def silences(times: Sequence[float], gap: float) -> List[float]:
    """The moments from which a device that wrote at ``times`` (in order) had said nothing for ``gap``."""
    return [a + gap for a, b in zip(times, times[1:]) if b - a > gap]


def windows(points: Sequence[Tuple[float, Optional[float]]], start: float, stop: float, every: float,
            hold: float) -> Dict[float, Window]:
    """``points`` = (epoch, value) in time order, those of up to ``hold`` before ``start`` included; a
    value of None = not known from here on. Each value stands until the next one, for ``hold`` at most. A window in which nothing was known
    is not in the answer. Windows are cut from epoch 0, so two calls agree on where they begin."""
    rows: Dict[float, List[float]] = {}
    count = len(points)
    for i, (t, v) in enumerate(points):
        if v is None:
            continue
        until = min(points[i + 1][0] if i + 1 < count else stop, t + hold, stop)
        at = max(t, start)
        while at < until:
            begin = at // every * every
            end = min(until, begin + every)
            row = rows.get(begin)
            if row is None:
                rows[begin] = [v * (end - at), v, v, v, end - at]
            else:
                row[0] += v * (end - at)
                row[1] = min(row[1], v)
                row[2] = max(row[2], v)
                row[3] = v
                row[4] += end - at
            at = end
    # rounding must not put the mean of a steady value beside it
    return {t: Window(min(max(a / secs, low), high), low, high, last, secs)
            for t, (a, low, high, last, secs) in rows.items()}
