# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""History and energy as CSV files (ADR-0091): any range at any resolution, read and sent a stretch at a time."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from multibus.core.csv_cells import Style, text
from multibus.outputs import history_archive as ha
from multibus.outputs.history_store import moment, seconds

MAX_ROWS = 1_000_000              # a sheet holds 1,048,576
MAX_NAMES = 20
STRETCH = 2_000                   # windows sent at once
STRETCH_POINTS = 200_000          # and raw points read for them
VALUES = {'mean': ('mean',), 'min': ('min',), 'max': ('max',), 'last': ('last',), 'all': ('mean', 'min', 'max')}
_AT = {'mean': 1, 'min': 2, 'max': 3, 'last': 4}        # where a row of the reader holds each

_DAY = re.compile(r'\d{4}-\d\d-\d\d')
_EVERY = re.compile(r'[1-9]\d{0,5}[smhd]')
_AGO = re.compile(r'-\d{1,6}[smhdw]')
_AT_TIME = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)')


class BadQuestion(ValueError):
    """``code`` is what the page says in its language."""

    def __init__(self, code: str, text: str, **more: Any):
        super().__init__(text)
        self.code, self.more = code, more


@dataclass(frozen=True)
class Column:
    name: str
    label: str = ''
    unit: str = ''


@dataclass(frozen=True)
class Range:
    start: float
    stop: float
    every: int
    text: str

    @property
    def rows(self) -> int:
        return max(0, math.ceil(self.stop / self.every) - math.floor(self.start / self.every))


def ask(start: str, stop: str, every: str, tz: tzinfo, now: float) -> Range:
    """The range asked for. A plain date is that day of the installation, the last one included."""
    if not _EVERY.fullmatch(every):
        raise BadQuestion('every', 'every must look like 30s / 5m / 1h')
    if seconds(every) > ha.STEP_S and seconds(every) % ha.STEP_S:
        raise BadQuestion('every', 'above 5 minutes, every must be a multiple of 5 minutes: the archive holds no other')

    def at(text: str, end: bool) -> float:
        try:
            if _DAY.fullmatch(text):
                day = datetime.fromisoformat(text) + timedelta(days=1 if end else 0)
                return day.replace(tzinfo=tz).timestamp()
            if _AGO.fullmatch(text) or _AT_TIME.fullmatch(text) or (end and text == 'now()'):
                return moment(text, now)
        except (ValueError, OverflowError, OSError):
            pass
        raise BadQuestion('time', f'{text[:40]!r} is not a time: use 2026-12-31, -6h or 2026-12-31T10:00:00Z')
    a, b = float(math.floor(at(start, False))), float(math.floor(min(now, at(stop, True))))
    if b <= a or a < 0:
        raise BadQuestion('empty', 'the range is empty: it ends before it begins, or it has not begun yet')
    got = Range(a, b, seconds(every), every)
    if got.rows > MAX_ROWS:
        raise BadQuestion('too_many', f'{got.rows} rows, {MAX_ROWS} at most: ask for a shorter range or a coarser resolution',
                          rows=got.rows, limit=MAX_ROWS)
    return got


def stretches(r: Range, points: int = 0) -> Iterator[Tuple[float, float]]:
    """The range cut where both the windows and the archive's 5 minutes begin, so no window is split; shorter
    ones when there are many ``points`` to read, so that the file keeps coming."""
    unit = math.lcm(r.every, ha.STEP_S)
    windows = min(STRETCH, STRETCH_POINTS * r.rows // points if points else STRETCH)
    size = max(1, windows * r.every // unit) * unit
    a = r.start
    while a < r.stop:
        b = min(r.stop, (a // size + 1) * size)
        yield a, b
        a = b


Read = Callable[[str, float, float], List[tuple]]
Row = Tuple[float, str, List[Optional[tuple]]]


def table(read: Read, names: Sequence[str], a: float, b: float, cut: float = 0.0) -> List[Row]:
    """One stretch: (window end, where it came from, each measurement's row or None). ``cut``: the archive was
    read before it."""
    rows: Dict[float, List[Optional[tuple]]] = {}
    for i, name in enumerate(names):
        for row in read(name, a, b):
            rows.setdefault(row[0], [None] * len(names))[i] = row
    return [(t, 'archive_5m' if t <= cut else 'points', rows[t]) for t in sorted(rows)]


def _named(style: Style, columns: Sequence[Column]) -> List[str]:
    """For programs the name that never changes; for people the label, with the name when two are alike."""
    said = [c.label or c.name for c in columns]
    return [c.name if style.iso else label if said.count(label) == 1 else f'{label} ({c.name})'
            for c, label in zip(columns, said)]


def header(style: Style, columns: Sequence[Column], fn: str) -> str:
    heads = [name + (f' {v}' if fn != 'mean' else '') + (f' [{c.unit}]' if c.unit else '')
             for c, name in zip(columns, _named(style, columns)) for v in VALUES[fn]]
    return style.head([*style.time_columns('interval_start', 'interval_end'), *heads, 'source'])


def lines(style: Style, tz: tzinfo, r: Range, fn: str, rows: List[Row]) -> str:
    out = []
    for end, source, values in rows:
        step = max(r.every, ha.STEP_S) if source == 'archive_5m' else r.every
        begin = max(r.start, (math.ceil(end / step) - 1) * step)
        out.append(style.line([*style.times(tz, begin, end),
                               *(style.number(v[_AT[k]] if v else None) for v in values for k in VALUES[fn]), source]))
    return ''.join(out)


# ── energy ───────────────────────────────────────────────────────────────
def energy(style: Style, by: str, months: Sequence[Dict[str, Any]]) -> str:
    """The Energy page's figures, a row a day or a row a month. An unknown one is an empty cell; ``note``
    says which are known only in part and why, on the day it happened: the days and what their notes say
    was counted in none of them make up the month."""
    columns = [Column(t['name'], t['label'], t['unit']) for t in (months[0]['totals'] if months else [])]
    out = [style.head([by, *(n + (f' [{c.unit}]' if c.unit else '') for c, n in zip(columns, _named(style, columns))), 'note'])]
    for m in months:
        if by == 'month':
            notes = [f"{t['name']}: {why}" for t in m['totals'] for _day, why in _why(style, t)]
            out.append(style.line([f"{m['year']:04d}-{m['month']:02d}", *(style.number(t['delta']) for t in m['totals']), text('; '.join(notes))]))
            continue
        days = [{d['date']: d for d in c['days']} for c in m['daily']]
        said: Dict[str, List[str]] = {}
        for t, of_t in zip(m['totals'], days):
            short = [d for d, x in sorted(of_t.items()) if x.get('partial') or x.get('delta') is None]
            for day in short:
                said.setdefault(day, []).append(f"{t['name']}: " + ('incomplete' if of_t[day].get('partial') else 'not known'))
            for day, why in _why(style, t):
                said.setdefault(day or next(iter(short or of_t), ''), []).append(f"{t['name']}: {why}")
        for day in sorted({d for c in days for d in c} | {d for d in said if d}):
            out.append(style.line([day, *(style.number((c.get(day) or {}).get('delta')) for c in days), text('; '.join(said.get(day, ())))]))
    return ''.join(out)


def _why(style: Style, t: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(the day it happened, '' for the first one known in part; what)"""
    out = []
    if t.get('since'):
        out.append((t['since'][:10], f"recorded from {t['since']}"))
    if t.get('until'):
        out.append((t['until'][:10], f"last reading {t['until']}"))
    out += [(at[:10], f'counter restarted {at}') for at in t.get('resets') or []]
    if t.get('unassigned'):
        out.append(('', f"{style.number(t['unassigned'])} {t['unit']} counted while nothing was recorded, in the total and in no day"))
    return out
