# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The 5-minute archive of the history (ADR-0078): ``<bucket>_5m`` beside each bucket.

Runs as its own process, ``python -m multibus.outputs.history_archive``: the gateway holds the bus and
the virtual meters, and a year of points is a lot of arithmetic. One job comes in on stdin (the token
with it: never on the command line), one JSON line per bucket goes out.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

from multibus.core.history_windows import HOLD_ALIVE_S, HOLD_MIN_S, silences, windows

STEP_S, HOUR_S, DAY_S = 300, 3600, 86400
LAG_S = 3 * HOUR_S                 # points still on their way
SETTLE_S = 4 * DAY_S               # when an hour is read the second and last time
SUFFIX, MARK = '_5m', 'mbg-archive-of:'
STATE, LATE = 'mbg_archive', 'mbg_archive_late'
STATE_AT = 946684800               # 2000-01-01: one point, whatever the clock says
FIRST_YEAR = '2010-01-01T00:00:00Z'      # points stamped 1970 by a bad clock are nobody's history


class InfluxError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(f'{status}: {text}'[:300])
        self.status, self.text = status, text


class Refused(Exception):
    """This bucket cannot have an archive, and why (a code the page translates)."""


def flux_text(value: Any) -> str:
    """A text inside a Flux literal, whatever is in it."""
    return re.sub(r'[\x00-\x1f]', '', str(value)).replace('\\', '\\\\').replace('"', '\\"').replace('${', '\\${')


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def iso_ms(t: float) -> str:
    ms = round(t * 1000)
    return iso(ms // 1000) if ms % 1000 == 0 else f'{iso(ms // 1000)[:-1]}.{ms % 1000:03d}Z'


_seconds: Dict[str, int] = {}


def nanos(text: str) -> int:
    """RFC3339 from InfluxDB, to the nanosecond."""
    whole, _, rest = text.rstrip('Z').partition('.')
    s = _seconds.get(whole)
    if s is None:
        if len(_seconds) > 20000:
            _seconds.clear()
        s = _seconds[whole] = int(datetime.fromisoformat(whole).replace(tzinfo=timezone.utc).timestamp())
    return s * 10 ** 9 + (int(rest.ljust(9, '0')[:9]) if rest else 0)


class Row(NamedTuple):
    ns: int
    kind: str                      # double | long | string | boolean …
    value: str
    field: str
    measurement: str
    tags: Dict[str, str]


class Influx:
    """The few calls the archive needs, on the standard library: this process stays small."""

    def __init__(self, url: str, token: str, org: str, timeout: float = 60.0):
        self.url, self.token, self.org, self.timeout = str(url).rstrip('/'), token or '', org, timeout

    def call(self, method: str, path: str, query: Dict[str, Any], body: Any = None, kind: str = 'application/json') -> bytes:
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        req = urllib.request.Request(f'{self.url}/api/v2/{path}?{urllib.parse.urlencode(query)}', data=data, method=method,
                                     headers={'Authorization': f'Token {self.token}', 'Content-Type': kind})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise InfluxError(e.code, e.read(2000).decode('utf-8', 'replace')) from None

    def rows(self, flux: str) -> Iterator[Dict[str, Tuple[str, str]]]:
        """Each record as {column: (type, text)}."""
        raw = self.call('POST', 'query', {'org': self.org}, {
            'query': flux, 'type': 'flux', 'dialect': {'header': True, 'annotations': ['datatype']}})
        kinds: List[str] = []
        head: Optional[List[str]] = None
        for line in csv.reader(io.StringIO(raw.decode('utf-8'))):
            if not line or line == ['']:
                continue
            if line[0] == '#datatype':
                kinds, head = line, None
            elif head is None:
                head = line
                if 'error' in head and 'reference' in head:
                    raise InfluxError(500, 'the query failed half way')
            else:
                yield {c: (k, v) for c, k, v in zip(head, kinds, line) if c}

    def points(self, flux: str) -> List[Row]:
        out = []
        for r in self.rows(flux):
            kind, value = r['_value']
            tags = {c: v for c, (_k, v) in r.items() if v != '' and not c.startswith('_') and c not in ('result', 'table')}
            out.append(Row(nanos(r['_time'][1]), kind, value, r['_field'][1], r['_measurement'][1], tags))
        return out

    def moment(self, bucket: str, start: str, stop: str, which: str) -> Optional[float]:
        """The first or the last moment something was written in a stretch."""
        found = [nanos(r['_time'][1]) / 1e9 for r in self.rows(
            f'from(bucket: "{flux_text(bucket)}") |> range(start: {start}, stop: {stop}) |> {which}()'
            f' |> keep(columns: ["_time"]) |> group() |> {"min" if which == "first" else "max"}(column: "_time")')]
        return (min if which == 'first' else max)(found) if found else None

    def buckets(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        while True:
            got = json.loads(self.call('GET', 'buckets', {'org': self.org, 'limit': 100, 'offset': len(out)})).get('buckets') or []
            out += [b for b in got if b.get('type') != 'system']
            if len(got) < 100:
                return out

    def write(self, bucket: str, lines: List[str]) -> int:
        """How many lines InfluxDB refused (``refusal``: why, the first one); the rest are in."""
        lost, self.refusal = 0, None
        for i in range(0, len(lines), 5000):
            part = lines[i:i + 5000]
            try:
                self.call('POST', 'write', {'org': self.org, 'bucket': bucket, 'precision': 'ns'},
                          '\n'.join(part).encode(), 'text/plain; charset=utf-8')
            except InfluxError as e:
                if e.status not in (400, 422):
                    raise
                m = re.search(r'dropped=(\d+)', e.text)
                lost += int(m.group(1)) if m else len(part)
                self.refusal = self.refusal or refusal_of(e.text)
        return lost


def refusal_of(text: str) -> str:
    """InfluxDB's refusal in short: which value, and what did not fit."""
    m = re.search(r'field \\*"([^"\\]+)\\*" on measurement \\*"([^"\\]+)\\*" is type (\w+), already exists as type (\w+)', text)
    if m:
        kinds = {'float': 'a number', 'integer': 'a number', 'unsigned': 'a number', 'string': 'a text', 'boolean': 'on/off'}
        new, old = (kinds.get(k, k) for k in m.group(3, 4))
        return f'{m.group(2)}.{m.group(1)} was {old} and became {new} in the same week'
    return ' '.join(text.split())[:160]


def is_archive(bucket: Dict[str, Any]) -> bool:
    return str(bucket.get('description') or '').startswith(MARK)


def keeps_for(bucket: Dict[str, Any]) -> int:
    """A bucket's retention in seconds; 0 = for ever."""
    return next((int(r.get('everySeconds') or 0) for r in bucket.get('retentionRules') or [] if r.get('type') == 'expire'), 0)


def _esc(text: str, chars: str) -> str:
    text = text.replace('\n', ' ').rstrip('\\')
    for c in chars:
        text = text.replace(c, '\\' + c)
    return text


def line_of(measurement: str, tags: Dict[str, str], fields: Dict[str, Any], ns: int) -> str:
    def val(v):
        if isinstance(v, bool):
            return 'true' if v else 'false'
        if isinstance(v, float):
            return repr(v)
        if isinstance(v, int):
            return f'{v}i'
        return '"' + str(v).replace('\\', '\\\\').replace('"', '\\"') + '"'
    head = _esc(measurement, ', ') + ''.join(f',{_esc(k, ",= ")}={_esc(v, ",= ")}' for k, v in sorted(tags.items()) if v)
    return f'{head} {",".join(_esc(k, ",= ") + "=" + val(v) for k, v in fields.items())} {ns}'


def typed(kind: str, text: str) -> Any:
    if kind == 'double':
        return float(text)
    if kind in ('long', 'unsignedLong'):
        return int(text)
    return text == 'true' if kind == 'boolean' else text


def way_of(row: Row) -> str:
    """copy = every point as it is; change = when it changes; mean = a row per window; '' = left out."""
    if 'rule' in row.tags or row.measurement.startswith('pq_'):
        return 'copy'
    if row.kind in ('string', 'boolean') or row.field.endswith('_code'):
        return 'change'
    if row.kind not in ('double', 'long', 'unsignedLong'):
        return ''
    # a register writes its number twice, as `value` and under its own name
    return 'mean' if row.field == 'value' or 'name' not in row.tags else ''


class Hours:
    """Whole hours of one bucket turned into archive lines. What each series last said is carried
    from an hour to the next one."""

    def __init__(self, db: Influx, bucket: str, holds: Dict[str, float]):
        self.db, self.src, self.holds = db, f'from(bucket: "{flux_text(bucket)}")', holds
        self.at: Optional[float] = None
        self.was: Dict[Tuple, Row] = {}

    @staticmethod
    def _key(row: Row) -> Tuple[Tuple, Dict[str, str]]:
        # one value whatever address it was read at and whatever group it was in
        tags = {k: v for k, v in row.tags.items() if k not in ('address', 'poll_group')}
        return (row.measurement, row.field, row.kind == 'string', tuple(sorted(tags.items()))), tags

    def lines(self, hour: int, alive: bool) -> List[str]:
        """``alive``: the heartbeat of that time is not known; a value stands while its device writes."""
        if self.at != hour:
            back = HOLD_ALIVE_S if alive else max([HOLD_MIN_S, *(h or HOLD_ALIVE_S for h in self.holds.values())])
            self.was = {}
            for r in sorted(self.db.points(f'{self.src} |> range(start: {iso(hour - back)}, stop: {iso(hour)}) |> last()'
                                           ' |> drop(columns: ["_start", "_stop"])'), key=lambda r: r.ns):
                self.was[self._key(r)[0]] = r
        rows = self.db.points(f'{self.src} |> range(start: {iso(hour)}, stop: {iso(hour + HOUR_S)})'
                              ' |> drop(columns: ["_start", "_stop"])')
        out: List[str] = []
        series: Dict[Tuple, List[Row]] = {k: [r] for k, r in self.was.items()}
        spoke: Dict[str, List[float]] = {}
        for r in self.was.values():                          # when each device last said anything, before this hour
            d = r.tags.get('device', '')
            spoke[d] = [max(r.ns / 1e9, *spoke.get(d, [0.0]))]
        for r in rows:
            spoke.setdefault(r.tags.get('device', ''), []).append(r.ns / 1e9)
        ended = set()
        for r in rows:
            series.setdefault(self._key(r)[0], []).append(r)
        for key, got in series.items():
            got.sort(key=lambda r: r.ns)
            tags, way, now = self._key(got[0])[1], way_of(got[-1]), [r for r in got if r.ns >= hour * 10 ** 9]
            if way == 'copy':
                out += [line_of(r.measurement, r.tags, {r.field: typed(r.kind, r.value)}, r.ns) for r in now]
            elif way == 'change':
                said = None if hour % DAY_S == 0 or got[0].ns >= hour * 10 ** 9 else got[0].value
                for r in now:
                    if r.value != said:
                        out.append(line_of(r.measurement, tags, {r.field: float(r.value) if r.kind == 'double' else typed(r.kind, r.value)}, r.ns))
                    said = r.value
            elif way == 'mean':
                own = self.holds.get(tags.get('device', ''), self.holds.get('', HOLD_MIN_S))
                pts: List[Tuple[float, Optional[float]]] = [(r.ns / 1e9, float(r.value)) for r in got]
                hold = own
                if alive or not own:
                    hold = HOLD_ALIVE_S
                    quiet = silences(sorted(spoke[tags.get('device', '')]) + [hour + HOUR_S + 0.0], own or HOLD_MIN_S)
                    if any(t >= pts[-1][0] for t in quiet):
                        ended.add(key)                       # its device went silent after it: nothing to carry
                    pts = sorted(pts + [(t, None) for t in quiet], key=lambda p: p[0])
                for t, w in windows(pts, hour, hour + HOUR_S, STEP_S, hold).items():
                    f = got[0].field
                    out.append(line_of(key[0], tags, {f: round(w.mean, 6), f + '__min': w.low, f + '__max': w.high,
                                                      f + '__last': w.last, f + '__secs': float(round(w.secs, 3)),
                                                      f + '__sum': w.mean * w.secs}, int(t) * 10 ** 9))
        self.was = {k: g[-1] for k, g in series.items() if k not in ended and g[-1].ns / 1e9 > hour + HOUR_S - HOLD_ALIVE_S}
        self.at = hour + HOUR_S
        return out


class Archive:
    """One bucket's archive: where it is, how far it got."""

    def __init__(self, db: Influx, bucket: str, known: List[Dict[str, Any]]):
        self.db, self.bucket, self.name = db, bucket, bucket + SUFFIX
        self.source = next((b for b in known if b['name'] == bucket), None)
        self.found = next((b for b in known if b['name'] == self.name), None)

    def usable(self) -> bool:
        """Is there an archive, and is it one of ours? Refused: somebody else's bucket, or one that expires."""
        if self.found is None:
            return False
        if str(self.found.get('description') or '') != MARK + self.bucket:
            raise Refused('name_taken')
        if keeps_for(self.found):
            raise Refused('archive_expires')
        return True

    def make(self) -> None:
        if not self.usable():
            self.found = json.loads(self.db.call('POST', 'buckets', {}, {
                'orgID': (self.source or {}).get('orgID'), 'name': self.name, 'description': MARK + self.bucket,
                'retentionRules': []}))

    def state(self) -> Dict[str, float]:
        rows = self.db.points(f'from(bucket: "{flux_text(self.name)}") |> range(start: {iso(STATE_AT)}, stop: {iso(STATE_AT + 1)})'
                              f' |> filter(fn: (r) => r["_measurement"] == "{STATE}")')
        return {r.field: float(r.value) for r in rows}

    def save(self, state: Dict[str, float]) -> None:
        if self.db.write(self.name, [line_of(STATE, {}, {k: float(v) for k, v in state.items()}, STATE_AT * 10 ** 9)]):
            raise InfluxError(422, 'the progress mark was refused')

    def events(self, bucket: str, start: float, stop: float) -> int:
        """How many power quality values a bucket holds in a stretch: the recorder writes a meter's
        whole memory with the original times, so these come late without a word."""
        return sum(int(r['_value'][1]) for r in self.db.rows(
            f'from(bucket: "{flux_text(bucket)}") |> range(start: {iso(start)}, stop: {iso(stop)})'
            ' |> filter(fn: (r) => r["_measurement"] =~ /^pq_/) |> count() |> group() |> sum()'))

    def copy_events(self, start: float, stop: float) -> None:
        """Bring over the power quality values the hours did not have when they were read."""
        while start < stop and self.events(self.bucket, start, stop) > self.events(self.name, start, stop):
            end = min(stop, start + 7 * DAY_S)
            rows = self.db.points(f'from(bucket: "{flux_text(self.bucket)}") |> range(start: {iso(start)}, stop: {iso(end)})'
                                  ' |> filter(fn: (r) => r["_measurement"] =~ /^pq_/) |> drop(columns: ["_start", "_stop"])')
            if rows:
                self.db.write(self.name, [line_of(r.measurement, r.tags, {r.field: typed(r.kind, r.value)}, r.ns) for r in rows])
            start = end

    def uncovered(self, st: Dict[str, float], before: float) -> bool:
        """Is there anything older than ``before`` that the archive does not hold for good?"""
        settled = st.get('settled') or 0.0
        if not settled or self.late(st.get('late_seen') or 0.0):
            return True
        if settled < before and self.db.moment(self.bucket, iso(settled), iso(before), 'first') is not None:
            return True
        first = self.db.moment(self.bucket, FIRST_YEAR, iso(before), 'first')
        return first is not None and self.events(self.bucket, first, before) > self.events(self.name, first, before)

    def late(self, seen: float) -> List[Tuple[float, float]]:
        """(moment of the point, when it was written) of what came after its hour was done."""
        return [(r.ns / 1e9, float(r.value)) for r in self.db.points(
            f'from(bucket: "{flux_text(self.name)}") |> range(start: {FIRST_YEAR}) |> filter(fn: (r) => r["_measurement"] == "{LATE}"'
            f' and r["_field"] == "at" and r["_value"] > {float(seen)!r})')]


def late_line(oldest: float, now: float) -> str:
    """What a writer of old points leaves in the archive bucket, so that the archive goes back to them."""
    return line_of(LATE, {}, {'at': float(now)}, int(oldest) * 10 ** 9)


def work(db: Influx, spec: Dict[str, Any], known: List[Dict[str, Any]], until_clock: float,
         now=time.time, rest=time.sleep) -> Dict[str, Any]:
    """Bring one bucket's archive up to date, or as far as the time allows."""
    arc = Archive(db, spec['bucket'], known)
    if arc.source is None:
        return {'bucket': spec['bucket'], 'state': 'no_bucket'}
    if is_archive(arc.source):
        raise Refused('is_archive')
    arc.make()
    st, t0 = arc.state(), now()
    floor = lambda t: int(t // HOUR_S * HOUR_S)  # noqa: E731
    if not st.get('until') or st['until'] > t0:                      # nothing yet, or a clock that was wrong
        first = db.moment(arc.bucket, FIRST_YEAR, iso(t0), 'first')
        if first is None:
            return {'bucket': arc.bucket, 'state': 'empty'}
        begin = st['settled'] if st.get('until') and st.get('settled', t0) < t0 else floor(first)
        st = {'until': begin, 'settled': begin, 'born': st.get('born') or t0, 'late_seen': st.get('late_seen') or 0.0,
              'refused': st.get('refused') or 0.0}
        arc.save(st)
    late = arc.late(st['late_seen'])
    if late:
        back = floor(min(t for t, _at in late))
        st.update(until=min(st['until'], back), settled=min(st['settled'], back), late_seen=max(at for _t, at in late))
        arc.save(st)
    newest = db.moment(arc.bucket, iso(st['settled']), iso(t0), 'last')
    end = min(floor(t0 - LAG_S), floor(spec.get('oldest_unsent') or t0), floor(newest or 0) + HOUR_S)
    hours = Hours(db, arc.bucket, spec.get('holds') or {})
    done, empty, missed, why = 0, False, 0, None
    while now() < until_clock:
        began = now()
        second = st['until'] >= end
        hour = int(st['settled'] if second else st['until'])
        if second and hour + HOUR_S > min(end, t0 - SETTLE_S):
            break
        lines = hours.lines(hour, alive=hour < st['born'])
        lost = db.write(arc.name, lines) if lines else 0
        final = second or (st['settled'] == st['until'] and hour + HOUR_S <= t0 - SETTLE_S)
        st['refused'] += lost if final else 0                       # the second look writes the same rows again
        if lost and final:
            missed, why = missed + lost, why or getattr(db, 'refusal', None)
        nxt = hour + HOUR_S
        if not lines and empty:                                     # two hours of nothing: jump to what comes next
            after = db.moment(arc.bucket, iso(nxt), iso(max(end, nxt + 1)), 'first')
            nxt = floor(after) if after else end
        empty = not lines
        if second:
            # never past four days: what comes before then is told by nobody
            st['settled'] = max(hour + HOUR_S, min(nxt, st['until'], floor(t0 - SETTLE_S)))
        else:
            if final:
                st['settled'] = max(hour + HOUR_S, min(nxt, floor(t0 - SETTLE_S)))      # old already: once is enough
            st['until'] = nxt
        arc.save(st)
        done += 1
        rest(min(30.0, max(0.0, now() - began)))
    begin = db.moment(arc.bucket, FIRST_YEAR, iso(max(st['until'], STATE_AT + 1)), 'first') if now() < until_clock else None
    if begin is not None:
        arc.copy_events(begin, st['until'])
    return {'bucket': arc.bucket, 'state': 'ok', 'keep_s': keeps_for(arc.source), 'hours': done, 'behind': max(0.0, end - st['until']),
            'missed': missed, 'missed_why': why, **st}


def main() -> int:
    job = json.loads(sys.stdin.read())
    db = Influx(job['url'], job['token'], job['org'])
    stop = time.time() + float(job.get('budget_s') or 3000)

    def say(line: Dict[str, Any]) -> None:
        print(json.dumps(line), flush=True)
    try:
        known = db.buckets()
    except Exception as e:  # noqa: BLE001 — said to the gateway, which says it to the person
        say({'error': f'{type(e).__name__}: {e}'[:300]})
        return 1
    specs = {s['bucket']: s for s in job['buckets']}
    for b in known:                                                  # a deleted device's history is finished too
        name = str(b.get('description') or '')
        if name.startswith(MARK) and b['name'] == name[len(MARK):] + SUFFIX:
            specs.setdefault(name[len(MARK):], {'bucket': name[len(MARK):], 'holds': {'': job.get('hold') or HOLD_MIN_S}})
    for i, spec in enumerate(specs.values()):
        share = time.time() + max(60.0, (stop - time.time()) / (len(specs) - i))
        try:
            say(work(db, spec, known, min(stop, share)))
        except Refused as e:
            say({'bucket': spec['bucket'], 'state': 'refused', 'why': str(e)})
        except Exception as e:  # noqa: BLE001 — one bucket never stops the others
            say({'bucket': spec['bucket'], 'state': 'error', 'why': f'{type(e).__name__}: {e}'[:300]})
    return 0


if __name__ == '__main__':
    sys.exit(main())
