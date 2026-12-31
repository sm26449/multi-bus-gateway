# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Reads any length of history for a file (ADR-0091), gently: one reader for the whole gateway, a pause as
long as each question, and an end as soon as nobody waits for the file.

The figures are those of the History page (`history_store.Reader.series`): the mean over time, the archive where a
step needs it. That one takes a range in at once and falls back to InfluxDB's mean of the points when there are too
many; this one goes along the range a slice at a time and adds the slices up, so the mean is always over time."""
from __future__ import annotations

import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from multibus.core.history_windows import HOLD_ALIVE_S, HOLD_MIN_S, windows
from multibus.outputs import history_archive as ha

SLICE = 50_000                    # raw points taken in at once
MAX_POINTS = 10_000_000           # and for a whole file: some minutes of reading
PAUSE_MAX_S = 5.0

# one export at a time, whoever asks: what is measured now comes first
WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix='csv-export')


class Stopped(Exception):
    """Nobody waits for the file any more."""


class NotRead(Exception):
    """The database did not answer; ``res`` = {error, why}."""

    def __init__(self, res: Dict[str, Any]):
        super().__init__(res['error'])
        self.res = res


class Gentle:
    """Runs questions with a pause as long as each took; raises Stopped once ``stop`` is set, NotRead with what
    ``said(exception)`` makes of a failure."""

    def __init__(self, stop: threading.Event, said: Optional[Callable[[Exception], Dict[str, Any]]] = None):
        self.stop, self.said = stop, said

    def __call__(self, ask: Callable[[], Any]) -> Any:
        if self.stop.is_set():
            raise Stopped
        t = time.monotonic()
        try:
            got = ask()
        except Exception as ex:  # noqa: BLE001 — whatever it is, the database did not answer
            if self.said is None:
                raise
            raise NotRead(self.said(ex)) from ex
        self.stop.wait(min(PAUSE_MAX_S, time.monotonic() - t))
        return got


class Export:
    def __init__(self, reader, bucket: str, where: Callable[[str], Tuple[str, str]], every: int, hold: float, gentle: Gentle):
        self.reader, self.db, self.bucket, self.where = reader, reader.db, bucket, where
        self.every, self.own_hold, self.hold, self.gentle = every, hold, hold or HOLD_ALIVE_S, gentle
        self._carry: Dict[str, Tuple[float, Optional[Tuple[float, float]]]] = {}      # name: (read up to, its last point)

    # ── the questions ─────────────────────────────────────────────────────
    def _from(self, name: str, a: float, b: float, then: str) -> List[Tuple[float, float]]:
        where, field = self.where(name)
        return self.gentle(lambda: [(ha.nanos(r['_time'][1]) / 1e9 if '_time' in r else 0.0, float(r['_value'][1])) for r in self.db.rows(
            f'from(bucket: "{ha.flux_text(self.bucket)}") |> range(start: {ha.iso(a)}, stop: {ha.iso(b)})'
            f' |> filter(fn: (r) => r["_field"] == "{ha.flux_text(field)}"{where}) |> {then}')])

    def count(self, name: str, a: float, b: float) -> int:
        return int(sum(v for _t, v in self._from(name, a, b, 'count() |> keep(columns: ["_value"])'))) if b > a else 0

    def _points(self, name: str, a: float, b: float, most: int) -> Optional[List[Tuple[float, float]]]:
        """In time order; None when there are more than ``most``."""
        got = self._from(name, a, b, f'keep(columns: ["_time", "_value"]) |> limit(n: {most + 1})')
        return None if len(got) > most else sorted(got)

    def _before(self, name: str, a: float) -> Optional[Tuple[float, float]]:
        """The point that still stands at ``a``."""
        upto, last = self._carry.get(name, (None, None))
        if upto != a:
            last = max(self._from(name, math.floor(a - self.hold), a, 'last() |> keep(columns: ["_time", "_value"])'), default=None)
        return last if last and a - last[0] < self.hold else None

    def _stands_until(self, name: str, last: Tuple[float, float], b: float) -> float:
        """With no heartbeat a value stands while its device still writes something, or until its own next one."""
        if self.own_hold or b - last[0] <= HOLD_MIN_S:
            return b
        if self._from(name, b, max(b + 1, math.ceil(last[0] + self.hold)), 'first() |> keep(columns: ["_time", "_value"])'):
            return b
        return min(b, last[0] + self.gentle(lambda: self.reader.quiet_after(self.bucket, self.where(name)[0], last[0])))

    def _raw(self, name: str, a: float, b: float) -> Iterator[Tuple[float, float, List[Tuple[float, float]]]]:
        """(from, to, its points) along a stretch; counted first, so that a slice is never too many to hold."""
        n = self.count(name, a, b)
        if not n:
            yield a, b, []
            return
        parts = min(math.ceil(n / SLICE), max(1, int(b - a)))
        at = [a + int((b - a) * i / parts) for i in range(parts)] + [b]
        todo = list(zip(at, at[1:]))[::-1]
        while todo:
            x, y = todo.pop()
            got = self._points(name, x, y, 2 * SLICE if y - x > 1 else MAX_POINTS)
            if got is None and y - x > 1:                   # a burst: this slice in two, the earlier half first
                mid = x + (y - x) // 2
                todo += [(mid, y), (x, mid)]
                continue
            yield x, y, got or []

    # ── the rows ──────────────────────────────────────────────────────────
    def plan(self, names: List[str], a: float, b: float) -> Tuple[float, int]:
        """(``cut``: the archive is read before it, the raw points from it; how many raw points that is)."""
        reach = self.gentle(lambda: self.reader.reach(self.bucket))
        cut = self.reader.cut(reach, a, b, self.every)
        if cut > a and self.every < ha.STEP_S:              # no archived row across the seam, no window split by it
            unit = math.lcm(self.every, ha.STEP_S)
            cut = min(b, -(-cut // unit) * unit)
        return cut, sum(self.count(n, cut, b) for n in names)

    def rows(self, name: str, a: float, b: float, cut: float) -> List[Tuple[float, float, float, float, float]]:
        """(window end, mean, low, high, last) of one stretch, which begins and ends where a window does, or the range."""
        where, field = self.where(name)
        out: Dict[float, Tuple[float, ...]] = {}
        cut = min(max(cut, a), b)
        if cut > a:
            out = dict(self.gentle(lambda: self.reader.archived(self.bucket, where, field, a, cut, self.every)))
        if cut < b:
            out.update(self._over_raw(name, cut, b))
        return [(t, *out[t]) for t in sorted(out)]

    def _over_raw(self, name: str, a: float, b: float) -> Dict[float, Tuple[float, ...]]:
        sums: Dict[float, List[float]] = {}
        before = self._before(name, a)
        for x, y, pts in self._raw(name, a, b):
            known = ([before] if before else []) + pts
            if not known:
                continue
            for begin, w in windows(known, x, self._stands_until(name, known[-1], y), self.every, self.hold).items():
                s = sums.get(begin)
                sums[begin] = ([w.mean * w.secs, w.secs, w.low, w.high, w.last] if s is None else
                               [s[0] + w.mean * w.secs, s[1] + w.secs, min(s[2], w.low), max(s[3], w.high), w.last])
            before = known[-1]
        self._carry[name] = (b, before)
        return {min(begin + self.every, b): (min(max(total / secs, low), high), low, high, last)
                for begin, (total, secs, low, high, last) in sums.items()}
