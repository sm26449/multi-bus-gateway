# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What one energy counter counted in a month, day by day, from its recorded readings (ADR-0070).

Pure: readings in, figures out. A counter that starts again (replaced, reset, a daily total) is
counted on both sides of the break; what cannot be known is said, never put into a number.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

Reading = Tuple[float, float]                 # (epoch, value)

GAP_S = 7200.0            # a longer silence over a midnight: which day it belongs to is not known
STEP_S = 900.0            # one reading each
BLIP_S = 3600.0           # a wrong reading that comes back within this long is no reset
NIGHT = 0.05              # of the later day: the first reading after one silent midnight
SMALL = 0.01              # a step back under this share of the counter is a re-sync (CNT-1)


def _drop(prev: float, cur: float) -> bool:
    return prev - cur > SMALL * abs(prev)


def two_way(points: List[Reading]) -> bool:
    """A net counter (import − export) goes down as a matter of course: no reset is read from it."""
    if any(v < 0 for _t, v in points):
        return True
    ups = downs = 0
    for (_a, p), (_b, c) in zip(points, points[1:]):
        ups, downs = ups + (c > p), downs + (c < p)
    return downs >= 6 and downs > 0.05 * (ups + downs)


def without_blips(points: List[Reading], daily_in=None) -> List[Reading]:
    """The readings without a short wrong value: one far below that comes back up, or one far
    above that comes back down, within an hour. ``daily_in``: the time zone of a day's total,
    whose fall around midnight is its reset, and which grows fast against its own size."""
    def same_day(a: float, b: float) -> bool:
        return daily_in is not None and not _midnights(a, b, daily_in)
    out: List[Reading] = []
    i, n = 0, len(points)
    while i < n:
        t, v = points[i]
        if out and _drop(out[-1][1], v):
            back = next((j for j in range(i + 1, n) if points[j][0] - t <= BLIP_S
                         and points[j][1] >= out[-1][1]), None) if out[-1][1] > 0 else None
            if back is not None and (points[back][1] <= out[-1][1] * (1 + SMALL)
                                     or same_day(out[-1][0], points[back][0])):
                i = back
                continue
            k = len(out) - 1                          # was what came before it the wrong one?
            reset = daily_in is not None and _midnights(out[-1][0] - BLIP_S, t + BLIP_S, daily_in)
            while not reset and k > 0 and _drop(out[k][1], v) and t - out[k][0] <= BLIP_S:
                k -= 1
            if k < len(out) - 1 and not _drop(out[k][1], v) and v <= out[k][1] * (1 + SMALL):
                del out[k + 1:]
        out.append((t, v))
        i += 1
    return out


def _midnights(a: float, b: float, loc) -> int:
    return (datetime.fromtimestamp(b, loc).date() - datetime.fromtimestamp(a, loc).date()).days


def count(points: Iterable[Reading], before: Optional[Reading], start: float, stop: float, loc,
          daily: bool = False, marks: Iterable[float] = (), now: Optional[float] = None) -> Dict[str, Any]:
    """``points``: the readings inside [start, stop), oldest first; ``before``: the last one earlier.
    ``daily``: the counter is a day's total and starts from 0 again. ``marks``: when the hardware
    behind it was replaced. Raw units.

    ``{total, days: {date: value | None}, short: {date}, resets, since, until, unassigned}``: a day
    of ``short`` is known only in part, one of value None not at all."""
    pts = sorted(points)
    out: Dict[str, Any] = {'total': None, 'days': {}, 'short': set(), 'resets': [], 'since': None,
                           'until': None, 'unassigned': 0.0}
    if not pts:
        return out
    chain = ([before] if before is not None else []) + pts
    net = not daily and two_way(chain)
    if not net:
        chain = without_blips(chain, loc if daily else None)
    marks = sorted(m for m in marks if chain[0][0] <= m <= chain[-1][0])
    day_of = lambda t: datetime.fromtimestamp(t, loc).date()                              # noqa: E731
    first_day = day_of(start)
    days: Dict[date, float] = {day_of(t): 0.0 for t, _v in chain if t >= start}
    short, total, over = out['short'], 0.0, []

    if before is None or chain[0][0] >= start:
        if chain[0][0] - start > GAP_S:
            out['since'] = chain[0][0]
        d = day_of(chain[0][0])
        if chain[0][0] - datetime(d.year, d.month, d.day, tzinfo=loc).timestamp() > 900:
            short.add(d)
        if daily:                                    # a day's total: what it says is what that day made
            total += chain[0][1]
            days[day_of(chain[0][0])] += chain[0][1]
            short.discard(day_of(chain[0][0]))
    for (t0, v0), (t1, v1) in zip(chain, chain[1:]):
        # a reading stands for its quarter of an hour: the new hardware may already be in the one the
        # marker falls in, or only in the next
        marked = next((m for m in marks if t0 < m + STEP_S and t1 >= m), None) if not daily else None
        crossed = _midnights(t0, t1, loc) > 0
        fell = not net and (_drop(v0, v1) or (daily and v1 < v0))
        # a day's total found grown after a silent midnight: it went back to 0 unseen
        anew = daily and (fell or (crossed and t1 - t0 > GAP_S and v1 > v0))
        if anew:
            step = v1
        elif fell or marked is not None:             # both sides count; between them, nobody knows
            when = t1 if marked is None else marked
            if when not in out['resets']:
                out['resets'].append(when)
            short.add(day_of(t1))
            if crossed and t0 >= start:
                short.add(day_of(t0))
            continue
        else:
            step = v1 - v0
        if not crossed or t1 - t0 <= GAP_S or anew:
            total += step
            days[day_of(t1)] += step
        else:
            over.append((t0, t1, step))
    for t0, t1, step in over:
        d0, d1 = day_of(t0), day_of(t1)
        # an inverter over a night: too little to matter which of two days it was
        if abs(step) <= (NIGHT if (d1 - d0).days == 1 else SMALL) * abs(days[d1]):
            total += step
            days[d1] += step
            continue
        if t0 < start:                               # part of it belongs to the month before
            out['since'] = t1
            short.add(d1)
            for i in range((d1 - first_day).days):
                out['days'][(first_day + timedelta(days=i)).isoformat()] = None
            continue
        total += step
        out['unassigned'] += step
        short.update((d0, d1))
        for i in range(1, (d1 - d0).days):
            out['days'][(d0 + timedelta(days=i)).isoformat()] = None
    end = min(stop, now if now is not None else stop)
    if end - chain[-1][0] > 86400:
        out['until'] = chain[-1][0]
    out['total'] = total
    out['days'].update({d.isoformat(): v for d, v in days.items()})
    out['days'] = dict(sorted(out['days'].items()))
    out['short'] = {d.isoformat() for d in short if d >= first_day}
    return out
