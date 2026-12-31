# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The gateway's side of the history archive (ADR-0078): when it runs, what a question reads, and how
long a bucket keeps its points."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.core import role as gateway_role
from multibus.outputs import history_archive as ha
from multibus.core.history_windows import HOLD_ALIVE_S, HOLD_MIN_S, windows

logger = logging.getLogger(__name__)

RAW_CAP = 120_000                 # points one question brings into the gateway
ROWS_CAP = 20_000                 # and windows it may ask for
EVERY_S, FIRST_RUN_S = 3600.0, 300.0
EXPIRY_NEAR_S = 30 * 86400
_UNIT = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400, 'w': 604800}


def seconds(text: str) -> int:
    return int(text[:-1]) * _UNIT[text[-1]]


def moment(text: str, now: float) -> float:
    """A checked Flux time (``now()``, ``-6h``, RFC3339) as an epoch."""
    if text == 'now()':
        return now
    if text.startswith('-') and text[-1] in _UNIT:
        return now - seconds(text[1:])
    at = datetime.fromisoformat(text.replace('Z', '+00:00'))
    return (at if at.tzinfo else at.astimezone()).timestamp() if 'T' in text and at.tzinfo else ha.nanos(text) / 1e9


# ── reading: raw where raw exists, the archive where it does not ─────────
class TooFine(ValueError):
    pass


class Reader:
    """What a History question reads. Remembers for a minute how far each archive got."""

    def __init__(self, config):
        self.db = ha.Influx(config.url, config.token, config.org, timeout=20.0)
        self._known: Dict[str, Tuple[float, Dict[str, float]]] = {}

    def reach(self, bucket: str) -> Dict[str, float]:
        """{until, first_raw}: rows before ``until`` are complete, raw begins at ``first_raw``. {} = no archive."""
        at, got = self._known.get(bucket, (0.0, {}))
        if time.monotonic() - at < 60 and at:
            return got
        try:
            got = ha.Archive(self.db, bucket, []).state()
        except ha.InfluxError as e:
            if e.status not in (404, 401, 403):
                raise
            got = {}
        if got:
            first = self.db.moment(bucket, ha.FIRST_YEAR, 'now()', 'first')
            got = {'until': got.get('until', 0.0), 'first_raw': first if first is not None else time.time()}
        self._known[bucket] = (time.monotonic(), got)
        return got

    @staticmethod
    def cut(reach: Dict[str, float], start: float, stop: float, every: int) -> float:
        """The archive is read up to here, the raw points from here: where they begin, or for a step the archive
        holds ready, as far as it is complete."""
        if not reach:
            return start
        first = reach['first_raw']
        cut = max(first if first > start else start, min(reach['until'], stop) if every >= ha.STEP_S else start)
        return start if cut <= start else min(stop, cut // every * every if cut > first else -(-cut // every) * every)

    def archived(self, bucket: str, where: str, field: str, start: float, cut: float, every: int) -> Dict[float, Tuple[float, ...]]:
        """{window end: (mean, low, high, last)} from the 5-minute archive."""
        rows: Dict[float, Tuple[float, ...]] = {}
        parts = [('sum', field + '__sum', 'sum'), ('secs', field + '__secs', 'sum'), ('low', field + '__min', 'min'), ('high', field + '__max', 'max'), ('last', field + '__last', 'last')]
        flux = '\n'.join(
            f'from(bucket: "{ha.flux_text(bucket + ha.SUFFIX)}") |> range(start: {ha.iso(start)}, stop: {ha.iso(cut)})'
            f' |> filter(fn: (r) => r["_field"] == "{ha.flux_text(f)}"{where}) |> group() |> sort(columns: ["_time"])'
            f' |> aggregateWindow(every: {max(every, ha.STEP_S)}s, fn: {fn}, createEmpty: false) |> yield(name: "{name}")' for name, f, fn in parts)
        got: Dict[float, Dict[str, float]] = {}
        for r in self.db.rows(flux):
            got.setdefault(ha.nanos(r['_time'][1]) / 1e9, {})[r['result'][1]] = float(r['_value'][1])
        for t, w in got.items():
            if w.get('secs') and len(w) == 5:
                rows[t] = (min(max(w['sum'] / w['secs'], w['low']), w['high']), w['low'], w['high'], w['last'])
        return rows

    def series(self, bucket: str, where: str, field: str, start: float, stop: float, every: int,
               hold: float) -> Optional[Dict[str, Any]]:
        """{rows: [(window end, mean, low, high, last)], archived_before, rest}. ``rest`` = from there on there are
        more raw points than this process should take in: InfluxDB is asked for the mean of the points.
        ``hold`` 0: the heartbeat is off, a value stands while something of its own is still written."""
        if (stop - start) / every > ROWS_CAP:
            raise TooFine(f'every {every} s is too fine for this range')
        cut = self.cut(self.reach(bucket), start, stop, every)
        rows: Dict[float, Tuple[float, ...]] = self.archived(bucket, where, field, start, cut, every) if cut > start else {}
        rest = None
        if cut < stop:
            pts = [(ha.nanos(r['_time'][1]) / 1e9, float(r['_value'][1])) for r in self.db.rows(
                f'from(bucket: "{ha.flux_text(bucket)}") |> range(start: {ha.iso(cut - (hold or HOLD_ALIVE_S))}, stop: {ha.iso(stop)})'
                f' |> filter(fn: (r) => r["_field"] == "{ha.flux_text(field)}"{where})'
                f' |> keep(columns: ["_time", "_value"]) |> limit(n: {RAW_CAP + 1})')]
            if len(pts) > RAW_CAP:
                rest = cut
            else:
                pts.sort(key=lambda p: p[0])
                end = stop if hold or not pts else min(stop, pts[-1][0] + self.quiet_after(bucket, where, pts[-1][0]))
                for t, w in windows(pts, cut, end, every, hold or HOLD_ALIVE_S).items():
                    rows[min(t + every, stop)] = (w.mean, w.low, w.high, w.last)
        return {'rows': [(t, *rows[t]) for t in sorted(rows)], 'archived_before': cut if cut > start else None, 'rest': rest}

    def quiet_after(self, bucket: str, where: str, last: float) -> float:
        """How long the last value may be drawn on: until its device's own silence began."""
        dev = re.search(r'r\["device"\] == "(?:\\.|[^"\\])*"', where)
        found = [ha.nanos(r['_time'][1]) / 1e9 for r in self.db.rows(
            f'from(bucket: "{ha.flux_text(bucket)}") |> range(start: {ha.iso(last)}) |> filter(fn: (r) => {dev[0]}) |> last()'
            ' |> keep(columns: ["_time"]) |> group() |> max(column: "_time")')] if dev else []
        return max(found, default=last) - last + HOLD_MIN_S


# ── how long a bucket keeps its points ───────────────────────────────────
def overview(config, names: List[str]) -> List[Dict[str, Any]]:
    """The buckets of the configuration (`names`): retention, archive, and what may be done."""
    ix = config.influxdb
    db = ha.Influx(ix.url, ix.token, ix.org, timeout=15.0)
    known, now, out = db.buckets(), time.time(), []
    for name in sorted(names):
        arc = ha.Archive(db, name, known)
        if arc.source is None:                   # not there, or not shown to this token
            out.append({'bucket': name, 'keep_s': None, 'archive': None, 'archived_until': None, 'settled': None, 'change': None,
                        'wanted_s': ix.raw_days * 86400, 'why': 'no_bucket'})
            continue
        if ha.is_archive(arc.source):
            continue
        keep = ha.keeps_for(arc.source)
        row: Dict[str, Any] = {'bucket': name, 'keep_s': keep, 'archive': None, 'archived_until': None, 'settled': None}
        try:
            if arc.usable():
                st = arc.state()
                row.update(archive=arc.name, archived_until=st.get('until'), settled=st.get('settled'), refused=int(st.get('refused') or 0))
        except ha.Refused as e:
            row['why'] = str(e)
        want = ix.raw_days * 86400
        row['wanted_s'] = want
        row['change'] = None if keep == want else 'longer' if keep and (not want or want > keep) else 'shorter'
        if row['change'] == 'shorter':
            row['blocked'] = 'not_archived' if not row['archive'] or arc.uncovered(st, now - want + ha.HOUR_S) else None
        out.append(row)
    return out


class NotArchived(Exception):
    pass


class Changed(Exception):
    """The setting is no longer the one the person was shown."""


def keep_raw(config, bucket: str, shown_s: int, names: List[str]) -> Dict[str, Any]:
    """Give one bucket the retention of the settings, which has to be the one that was shown. Shorter only
    when all that would go is in the archive."""
    if shown_s != config.influxdb.raw_days * 86400:
        raise Changed(bucket)
    row = next((r for r in overview(config, names) if r['bucket'] == bucket), None)
    if row is None:
        raise KeyError(bucket)
    if row['change'] is None:
        return row
    if row['change'] == 'shorter' and row['blocked']:
        raise NotArchived(bucket)
    ix = config.influxdb
    db = ha.Influx(ix.url, ix.token, ix.org, timeout=15.0)
    source = next(b for b in db.buckets() if b['name'] == bucket)
    got = json.loads(db.call('PATCH', f"buckets/{source['id']}", {}, {'retentionRules': retention(shown_s)}))
    if ha.keeps_for(got) != shown_s:
        raise ha.InfluxError(500, 'the bucket kept its old retention')
    logger.warning("InfluxDB bucket '%s': raw points kept %s (it was %s)", bucket, _days(row['wanted_s']), _days(row['keep_s']))
    return {**row, 'keep_s': row['wanted_s'], 'change': None}


def retention(keep_s: int) -> List[Dict[str, Any]]:
    # 0 has to be said: an empty list leaves a bucket as it was
    return [{'type': 'expire', 'everySeconds': keep_s, 'shardGroupDurationSeconds': 7 * 86400}]


def _days(s: float) -> str:
    return f'{s / 86400:g} days' if s else 'for ever'


# ── when it runs ─────────────────────────────────────────────────────────
class HistoryArchive(threading.Thread):
    """Starts the archive process once an hour, on the active gateway, and remembers what it said."""

    def __init__(self, config, get_influx: Callable[[], Any], specs: Callable[[Any], List[Dict[str, Any]]],
                 general_hold: Callable[[Any], float], every_s: float = EVERY_S, first_s: float = FIRST_RUN_S):
        super().__init__(name='HistoryArchive', daemon=True)
        self.config, self.get_influx, self.every_s, self.first_s = config, get_influx, every_s, first_s
        self.specs, self.general_hold = specs, general_hold
        self._halt = threading.Event()
        self.report: Dict[str, Dict[str, Any]] = {}
        self.error: Optional[str] = None
        self.last_run: Optional[float] = None

    def stop(self) -> None:
        self._halt.set()

    def _may(self) -> bool:
        ix = self.config.influxdb
        return bool(ix.enabled and getattr(ix, 'archive', False) and gateway_role.is_active())

    def run(self) -> None:
        wait = self.first_s
        while not self._halt.wait(wait):
            wait = self.every_s
            influx = self.get_influx()
            if not self._may() or influx is None or not getattr(influx, 'connected', False):
                wait = min(60.0, self.every_s)
                continue
            try:
                self.once(influx)
            except Exception as e:  # noqa: BLE001 — the next hour tries again
                self.error = f'{type(e).__name__}: {e}'[:300]
                logger.warning('history archive: %s', self.error)

    def once(self, influx) -> None:
        ix = self.config.influxdb
        unsent = influx.oldest_unsent()
        jobs = self.specs(self.config)
        for s in jobs:
            s['oldest_unsent'] = unsent.get(s['bucket'])
        job = {'url': ix.url, 'token': ix.token, 'org': ix.org, 'buckets': jobs, 'budget_s': self.every_s * 0.8,
               'hold': self.general_hold(self.config) or HOLD_ALIVE_S}
        root = Path(__file__).resolve().parents[2]
        proc = subprocess.Popen([sys.executable, '-m', 'multibus.outputs.history_archive'], cwd=root, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={k: os.environ[k] for k in ('PATH', 'LANG', 'SSL_CERT_FILE') if k in os.environ},
                                preexec_fn=lambda: os.nice(15))
        seen: List[Dict[str, Any]] = []
        reader = threading.Thread(target=lambda: seen.extend(self._lines(proc.stdout)), daemon=True)
        reader.start()
        try:
            proc.stdin.write(json.dumps(job))
            proc.stdin.close()
            while proc.poll() is None:
                if self._halt.wait(1.0) or not self._may():
                    proc.terminate()
                    proc.wait(10)
                    break
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)
            reader.join(5)
            proc.stdout.close()
        self.last_run = time.time()
        self.error = next((s['error'] for s in seen if 'error' in s), None)
        for s in seen:
            if s.get('bucket'):
                was = self.report.get(s['bucket'], {})
                if s.get('state') in ('refused', 'error') and s.get('why') != was.get('why'):
                    logger.warning("history archive of '%s': %s (%s)", s['bucket'], s['state'], s.get('why'))
                if s.get('missed'):
                    logger.warning("history archive of '%s': %s rows left out: %s", s['bucket'], s['missed'], s.get('missed_why'))
                self.report[s['bucket']] = s

    @staticmethod
    def _lines(stream) -> List[Dict[str, Any]]:
        out = []
        for line in stream:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def troubles(self) -> List[Tuple[str, str]]:
        """(bucket, what is wrong) for the alarms, in words."""
        words = {'name_taken': 'a bucket with the name of its archive exists and is not ours',
                 'archive_expires': 'its archive bucket has an expiry',
                 'is_archive': 'it is itself the archive of another bucket: give the device a bucket of its own'}
        if not self._may():
            return []
        out = [('', f'the archive did not run: {self.error}')] if self.error else []
        for name, s in list(self.report.items()):
            if s.get('state') in ('refused', 'error'):
                out.append((name, f"no 5-minute archive: {words.get(s.get('why'), s.get('why'))}"))
            elif s.get('state') == 'no_bucket':
                out.append((name, 'no 5-minute archive: the bucket does not exist, or the token may not see it'))
            elif s.get('keep_s') and s.get('behind') and s.get('until', 0) < time.time() - s['keep_s'] + EXPIRY_NEAR_S:
                out.append((name, 'points not in the 5-minute archive yet expire in less than 30 days'))
            elif s.get('missed'):                             # of the last run: over with the next clean one
                out.append((name, f"{int(s['missed'])} rows are not in the 5-minute archive: "
                                  f"{s.get('missed_why') or 'InfluxDB refused them'}. The original points are not touched"))
        return out
