# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0078: a year of every point, then a row every 5 minutes, and nothing lost between the two."""
import json
import re
import time
from types import SimpleNamespace

import pytest

from multibus.devices import history_buckets as hb
from multibus.outputs import history_archive as ha
from multibus.outputs import history_store as hs
from multibus.outputs.influxdb_publisher import InfluxDBPublisher

HOUR, DAY = 3600, 86400
NOW = 1798200000 // DAY * DAY + 12 * HOUR + 600.0
T0 = int(NOW // DAY * DAY - 10 * DAY)


class FakeDb:
    """An InfluxDB of dicts: {bucket: {(measurement, tags, field, ns): (kind, text)}}."""
    url, token, org = 'http://db', 't', 'o'

    def __init__(self, *names, now=NOW):
        self.now, self.data = now, {n: {} for n in names}
        self.meta = [{'id': n, 'name': n, 'orgID': 'o1', 'type': 'user', 'retentionRules': []} for n in names]
        self.refuse = None

    def buckets(self):
        return self.meta

    def call(self, method, path, query, body=None, kind=''):
        if (method, path) == ('POST', 'buckets'):
            self.meta.append({'id': body['name'], 'type': 'user', **body})
            self.data[body['name']] = {}
            return json.dumps(self.meta[-1]).encode()
        assert method == 'PATCH'
        b = next(b for b in self.meta if b['id'] == path.split('/')[1])
        if body['retentionRules']:                       # an empty list leaves it as it was
            b.update(body)
        return json.dumps(b).encode()

    def put(self, bucket, m, tags, ts, **fields):
        for f, v in fields.items():
            kind = 'string' if isinstance(v, str) else 'double' if isinstance(v, float) else 'long'
            self.data[bucket][(m, tuple(sorted(tags.items())), f, round(ts * 1e9))] = (kind, str(v))

    def write(self, bucket, lines):
        lost = 0
        for line in lines:
            m = re.match(r'([^, ]+)((?:,(?:\\.|[^ \\])+)?) (.+) (\d+)$', line)
            if self.refuse and self.refuse in line:
                lost += 1
                continue
            tags = dict(p.split('=', 1) for p in re.split(r'(?<!\\),', m[2])[1:]) if m[2] else {}
            for f in m[3].split(','):
                k, v = f.split('=', 1)
                kind = 'string' if v[0] == '"' else 'long' if v[-1] == 'i' else 'double'
                self.data[bucket][(m[1], tuple(sorted((a, b.replace('\\', '')) for a, b in tags.items())), k, int(m[4]))] = (kind, v.strip('"').rstrip('i') if kind != 'string' else v.strip('"'))
        return lost

    def rows(self, flux):
        assert '/^pq_/' in flux
        n = sum(r.measurement.startswith('pq_') for r in self._in(flux.replace('from(bucket', 'x(bucket')))
        return iter([{'_value': ('long', str(n))}] if n else [])

    def _in(self, flux):
        bucket = re.search(r'bucket: "([^"]+)"', flux)[1]
        if bucket not in self.data:
            raise ha.InfluxError(404, 'bucket not found')
        a, b = re.search(r'range\(start: ([^,)]+)(?:, stop: ([^)]+))?\)', flux).groups()
        a, b = ha.nanos(a), ha.nanos(b) if b and b != 'now()' else self.now * 1e9
        want = re.search(r'"_measurement"\] == "(\w+)"', flux)
        seen = re.search(r'"_value"\] > ([\d.e+]+)', flux)
        return [ha.Row(ns, k, v, f, m, dict(t)) for (m, t, f, ns), (k, v) in self.data[bucket].items()
                if a <= ns < b and (not want or m == want[1]) and (not seen or float(v) > float(seen[1]))]

    def points(self, flux):
        rows = self._in(flux)
        if '|> last()' in flux:
            best = {}
            for r in sorted(rows, key=lambda r: r.ns):
                best[(r.measurement, tuple(sorted(r.tags.items())), r.field)] = r
            rows = list(best.values())
        return rows

    def moment(self, bucket, start, stop, which):
        found = [r.ns / 1e9 for r in self._in(f'bucket: "{bucket}" range(start: {start}, stop: {stop})')]
        return (min if which == 'first' else max)(found) if found else None

    def got(self, field='value', bucket='b_5m', name='p'):
        return {ns // 10 ** 9: float(v) for (m, t, f, ns), (k, v) in self.data[bucket].items() if f == field and dict(t).get('name') == name}


def reg(db, ts, v, name='p', device='d', address='1', bucket='b', **more):
    db.put(bucket, 'power', {'device': device, 'name': name, 'address': address, 'poll_group': 'g', **more}, ts, value=float(v), **{name: float(v)})


def run(db, now=None, oldest=None, holds=None, budget=1e9):
    db.now = now or db.now
    return ha.work(db, {'bucket': 'b', 'oldest_unsent': oldest, 'holds': holds or {'': 1260.0}}, db.buckets(), db.now + budget,
                   now=lambda: db.now, rest=lambda s: None)


@pytest.fixture
def db():
    d = FakeDb('b')
    for i in range(int((NOW - T0) / 600)):
        reg(d, T0 + i * 600, 100 + i % 3)
    return d


def test_a_row_every_five_minutes_and_the_whole_history_from_its_first_point(db):
    got = run(db)
    assert got['state'] == 'ok' and got['behind'] == 0
    rows = db.got()
    assert sorted(rows) == list(range(T0, int(got['until']), 300)) and rows[T0] == rows[T0 + 300] == 100
    assert got['until'] == (NOW - 3 * HOUR) // HOUR * HOUR and got['settled'] == NOW // HOUR * HOUR - 4 * DAY
    assert next(b for b in db.meta if b['name'] == 'b_5m') == {
        'id': 'b_5m', 'type': 'user', 'orgID': 'o1', 'name': 'b_5m', 'description': 'mbg-archive-of:b', 'retentionRules': []}
    assert db.got('p') == {}                                   # the register's second copy stays out
    assert not [t for (_m, t, _f, _ns) in db.data['b_5m'] if {'address', 'poll_group'} & set(dict(t))]


def test_a_second_run_does_only_what_is_new(db):
    run(db)
    assert run(db)['hours'] == 0
    assert run(db, now=NOW + HOUR)['hours'] == 2               # one new, one at four days


def test_somebody_elses_bucket_is_not_written(db):
    db.meta.append({'id': 'b_5m', 'name': 'b_5m', 'type': 'user', 'retentionRules': []})
    db.data['b_5m'] = {}
    with pytest.raises(ha.Refused, match='name_taken'):
        run(db)
    db.meta[-1].update(description='mbg-archive-of:b', retentionRules=[{'type': 'expire', 'everySeconds': 90 * DAY}])
    with pytest.raises(ha.Refused, match='archive_expires'):
        run(db)
    assert db.data['b_5m'] == {}


def test_it_waits_for_what_was_not_sent_yet(db):
    assert run(db, oldest=NOW - 30 * HOUR)['until'] == (NOW - 30 * HOUR) // HOUR * HOUR
    assert run(db)['until'] == (NOW - 3 * HOUR) // HOUR * HOUR


def test_points_that_came_late_are_gone_back_for(db):
    run(db)
    at = T0 + 2 * DAY + 301
    reg(db, at, 5000)
    assert db.got('value__max')[T0 + 2 * DAY + 300] < 5000
    db.write('b_5m', [ha.late_line(at, NOW)])
    got = run(db)
    assert db.got('value__max')[T0 + 2 * DAY + 300] == 5000 and got['late_seen'] == NOW
    assert run(db)['hours'] == 0


def test_the_second_look_replaces_every_field_of_a_row(db):
    late = int(NOW - 5 * HOUR) // HOUR * HOUR
    for key in [k for k in db.data['b'] if k[3] >= (late - 2 * HOUR) * 10 ** 9 and k[3] < (late + 100) * 10 ** 9]:
        del db.data['b'][key]
    reg(db, late + 200, 7)
    run(db)
    assert db.got('value__secs')[late] == 100
    reg(db, late, 7)
    run(db, now=NOW + 5 * DAY)
    assert db.got('value__secs')[late] == 300


def test_a_clock_from_the_future_does_not_leave_hours_out(db):
    run(db)
    db.write('b_5m', ['mbg_archive until=%r %d' % (NOW + 900 * DAY, ha.STATE_AT * 10 ** 9)])
    got = run(db)
    assert got['until'] == (NOW - 3 * HOUR) // HOUR * HOUR


def test_a_long_silence_is_jumped_over():
    d = FakeDb('b')
    for t in (T0 + 10, T0 + 8 * DAY + 10):
        reg(d, t, 1)
    got = run(d, holds={'': 900.0})
    assert got['hours'] < 40 and sorted(d.got())[-1] >= T0 + 8 * DAY


def test_what_a_series_last_said_goes_into_the_next_hour_and_a_dead_device_ends():
    d = FakeDb('b')
    reg(d, T0 + 10, 5)                                         # says it once
    for i in range(20):
        reg(d, T0 + i * 600, i, name='other')                  # its device keeps talking
    run(d)
    rows = d.got()
    assert rows[T0 + 2 * HOUR] == 5 and max(rows) <= T0 + 19 * 600 + 1260


def test_two_series_that_spoke_at_the_same_moment():
    d = FakeDb('b')
    for i in range(3):
        for a in ('1', '2'):
            reg(d, T0 + i * HOUR, i, address=a)
    d.at = None
    assert ha.Hours(d, 'b', {'': 1260.0}).lines(T0 + HOUR, False)


def test_two_addresses_of_one_value_are_one_row():
    d = FakeDb('b')
    for i in range(24):
        reg(d, T0 + i * 300, 10 if i < 12 else 20, address='1' if i < 12 else '40001')
    run(d)
    assert d.got()[T0 + HOUR + 600] == 20 and d.got()[T0 + 600] == 10


def test_a_short_fault_events_and_power_quality_stay_as_they_were():
    d, tags = FakeDb('b'), {'device': 'd', 'name': 'mode'}
    for dt, s in ((0, 'Run'), (100, 'Run'), (110, 'Fault'), (130, 'Run'), (HOUR + 5, 'Run')):
        d.put('b', 'status', tags, T0 + dt, mode=s, mode_code=float(s == 'Fault'))
    d.put('b', 'pq_events', {'device': 'd', 'cause': 'dip'}, T0 + 7.25, vmin=180.5, bound=3)
    d.put('b', 'rules', {'device': 'd', 'rule': 'r'}, T0 + 8, value=50.0)
    run(d)
    out = {(m, f, round(ns / 1e9 - T0, 3)): v for (m, _t, f, ns), v in d.data['b_5m'].items() if m != 'mbg_archive'}
    assert [k[2] for k in out if k[1] == 'mode'] == [0, 110, 130]
    assert out[('pq_events', 'vmin', 7.25)] == ('double', '180.5') and out[('pq_events', 'bound', 7.25)] == ('long', '3')
    assert out[('rules', 'value', 8.0)][1] == '50.0'


def test_what_the_database_refuses_is_counted_and_the_rest_goes_on(db):
    db.refuse = str((T0 + HOUR) * 10 ** 9)
    got = run(db)
    assert got['refused'] == 1 and got['missed'] == 1 and got['behind'] == 0
    assert run(db)['missed'] == 0 and run(db)['refused'] == 1        # told once, and still counted


def test_a_refusal_names_the_value_and_what_did_not_fit():
    said = ('{"code":"unprocessable entity","message":"failure writing points to database: partial write: field type conflict: '
            'input field \\"iu0_error_code\\" on measurement \\"status\\" is type string, already exists as type float dropped=2"}')
    assert ha.refusal_of(said) == 'status.iu0_error_code was a number and became a text in the same week'
    assert ha.refusal_of('something\n else') == 'something else'


def test_the_alarm_of_rows_left_out_ends_with_the_next_clean_run():
    w = hs.HistoryArchive(conf(), lambda: None, hb.specs, hb.general_hold)
    w.report['b'] = {'bucket': 'b', 'state': 'ok', 'refused': 2.0, 'missed': 2, 'missed_why': 'st.mode was a number'}
    assert w.troubles() == [('b', '2 rows are not in the 5-minute archive: st.mode was a number. The original points are not touched')]
    w.report['b'] = {'bucket': 'b', 'state': 'ok', 'refused': 2.0, 'missed': 0}
    assert w.troubles() == []


def test_a_silence_never_carries_the_second_look_past_four_days():
    d = FakeDb('b')
    reg(d, T0 + 10, 1)
    for i in range(20):
        reg(d, NOW - 30 * HOUR + i * 600, 1)
    run(d)
    assert run(d)['settled'] <= (NOW - 4 * DAY) // HOUR * HOUR
    at = NOW - 2 * DAY
    reg(d, at, 9)                                              # nobody said so
    run(d, now=NOW + 5 * DAY)
    assert d.got('value__max')[int(at // 300 * 300)] == 9


def test_old_power_quality_events_that_came_without_a_word_are_brought_over(db):
    run(db)
    db.put('b', 'pq_events', {'device': 'd'}, T0 + DAY + 5, vmin=100.0)
    arc = ha.Archive(db, 'b', db.buckets())
    assert arc.uncovered(arc.state(), NOW - 7 * DAY)
    run(db)
    assert not arc.uncovered(arc.state(), NOW - 7 * DAY)
    assert [v for (m, *_), v in db.data['b_5m'].items() if m == 'pq_events'] == [('double', '100.0')]


def test_an_archive_is_nobodys_source(db, monkeypatch):
    run(db)
    with pytest.raises(ha.Refused, match='is_archive'):
        ha.work(db, {'bucket': 'b_5m'}, db.buckets(), NOW + 9, now=lambda: NOW, rest=lambda s: None)
    monkeypatch.setattr(ha, 'Influx', lambda *a, **k: db)
    assert [r['bucket'] for r in overview(conf(bucket='b_5m'))] == []

def test_a_line_survives_any_name():
    assert ha.line_of('a b,c', {'n': 'x=1, y', 'e': ''}, {'f g': 1.5, 's': 'a"b\\'}, 7) == \
        'a\\ b\\,c,n=x\\=1\\,\\ y f\\ g=1.5,s="a\\"b\\\\" 7'
    assert ha.flux_text('a"b${x}\\') == 'a\\"b\\${x}\\\\'
    assert ha.nanos('2026-12-26T10:00:00.123456789Z') % 10 ** 9 == 123456789 and ha.nanos('2026-12-26T10:00:00.5Z') % 10 ** 9 == 500000000


# ── the gateway's side ───────────────────────────────────────────────────
def conf(**ix):
    ix = SimpleNamespace(**{'enabled': True, 'url': 'http://db', 'token': 't', 'org': 'o', 'bucket': 'b', 'raw_days': 365, 'archive': True,
                            'heartbeat_interval': 600, 'write_interval': 5, 'publish_mode': 'changed', **ix})
    return SimpleNamespace(influxdb=ix, devices=[], _raw_endpoints=[])


def overview(c):
    return hs.overview(c, hb.names(c))


def keep_raw(c, bucket, shown):
    return hs.keep_raw(c, bucket, shown, hb.names(c))


@pytest.fixture
def stored(db, monkeypatch):
    monkeypatch.setattr(ha, 'Influx', lambda *a, **k: db)
    monkeypatch.setattr(hs, 'time', SimpleNamespace(time=lambda: db.now, monotonic=time.monotonic))
    return db


def test_longer_is_one_click_and_shorter_waits_for_the_archive(stored):
    stored.meta[0]['retentionRules'] = [{'type': 'expire', 'everySeconds': 90 * DAY}]
    assert overview(conf())[0]['change'] == 'longer'
    with pytest.raises(hs.Changed):
        keep_raw(conf(raw_days=30), 'b', 365 * DAY)               # the setting changed under the open page
    assert ha.keeps_for(stored.meta[0]) == 90 * DAY
    keep_raw(conf(), 'b', 365 * DAY)
    assert ha.keeps_for(stored.meta[0]) == 365 * DAY
    row = overview(conf(raw_days=30))[0]
    assert row['change'] == 'shorter' and row['blocked'] == 'not_archived'
    with pytest.raises(hs.NotArchived):
        keep_raw(conf(raw_days=30), 'b', 30 * DAY)
    assert ha.keeps_for(stored.meta[0]) == 365 * DAY
    run(stored)
    assert overview(conf(raw_days=30))[0]['blocked'] is None
    stored.write('b_5m', [ha.late_line(T0, NOW)])                    # something came late: not now
    with pytest.raises(hs.NotArchived):
        keep_raw(conf(raw_days=30), 'b', 30 * DAY)
    run(stored)
    keep_raw(conf(raw_days=30), 'b', 30 * DAY)
    assert ha.keeps_for(stored.meta[0]) == 30 * DAY
    keep_raw(conf(raw_days=0), 'b', 0)
    assert ha.keeps_for(stored.meta[0]) == 0
    with pytest.raises(KeyError):
        keep_raw(conf(), 'nobody', 365 * DAY)


def test_a_device_that_stopped_long_ago_can_be_shortened(stored):
    for key in [k for k in stored.data['b'] if k[3] > (T0 + DAY) * 10 ** 9]:
        del stored.data['b'][key]
    run(stored)
    assert overview(conf(raw_days=30))[0]['blocked'] is None


def test_what_is_wrong_is_said_only_while_it_is():
    w = hs.HistoryArchive(conf(), lambda: None, hb.specs, hb.general_hold)
    w.report = {'a': {'state': 'ok', 'keep_s': 90 * DAY, 'until': NOW - 65 * DAY, 'behind': 0},
                'b': {'state': 'ok', 'keep_s': 90 * DAY, 'until': time.time() - 65 * DAY, 'behind': 9.0}, 'c': {'state': 'no_bucket'}}
    assert [b for b, _ in w.troubles()] == ['b', 'c']
    w.config.influxdb.archive = False
    assert w.troubles() == []


class Rows:
    """Answers the reader: raw points of one series, and the archive's windows."""

    def __init__(self, raw, old, until, first):
        self.raw, self.old, self.asked = raw, old, []
        self.until, self.first = until, first

    def points(self, flux):
        return [ha.Row(0, 'double', str(self.until), 'until', 'mbg_archive', {})]

    def moment(self, *a):
        return self.first

    def rows(self, flux):
        self.asked.append(flux)
        a, b = (ha.nanos(x) / 1e9 for x in re.search(r'range\(start: ([^,]+), stop: ([^)]+)\)', flux).groups())
        if '_5m' in flux:
            every = int(re.search(r'every: (\d+)s', flux)[1])
            got = {}
            for t, v, *secs in self.old:
                if a <= t < b:
                    got.setdefault(min(t // every * every + every, b), []).append((v, *(secs or [300])))
            for name, f in {'sum': lambda w: sum(v * s for v, s in w), 'secs': lambda w: sum(s for _v, s in w), 'low': lambda w: min(w)[0] - 1,
                            'high': lambda w: max(w)[0] + 1, 'last': lambda w: w[-1][0]}.items():
                for t, w in got.items():
                    yield {'_time': ('', ha.iso(t)), 'result': ('', name), '_value': ('', str(f(w)))}
        else:
            for t, v in self.raw:
                if a <= t < b:
                    yield {'_time': ('', ha.iso(t)), '_value': ('', str(v))}


def reader(rows):
    r = hs.Reader(SimpleNamespace(url='http://db', token='', org='o'))
    r.db = rows
    return r


def test_history_joins_the_archive_and_the_points_without_a_hole_or_a_double():
    raw = [(T0 + i * 60, 10.0) for i in range(600, 1200)]            # raw begins 10 h in
    old = [(T0 + i * 300, 7.0) for i in range(0, 180)]               # archived until 15 h
    for every, cut in ((300, 15 * HOUR), (60, 10 * HOUR)):
        db = Rows(raw, old, T0 + 15 * HOUR, T0 + 10 * HOUR)
        got = reader(db).series('b', '', 'value', T0, T0 + 20 * HOUR, every, 900)
        times = [r[0] for r in got['rows']]
        assert got['archived_before'] == T0 + cut and len(set(times)) == len(times)
        assert times == sorted(times) and times[-1] == T0 + 20 * HOUR
        assert {r[1] for r in got['rows'] if r[0] <= T0 + cut} == {7.0} and {r[1] for r in got['rows'] if r[0] > T0 + cut} == {10.0}
        assert got['rows'][0][1:] == (7.0, 6.0, 8.0, 7.0)


def test_history_does_not_touch_the_archive_when_the_points_are_there():
    db = Rows([(T0 + i * 60, 1.0) for i in range(100)], [], T0 + DAY, T0 - DAY)
    got = reader(db).series('b', '', 'value', T0, T0 + HOUR, 60, 900)
    assert got['archived_before'] is None and all('_5m' not in f for f in db.asked)


def test_too_many_points_are_left_to_the_database(monkeypatch):
    monkeypatch.setattr(hs, 'RAW_CAP', 50)
    db = Rows([(T0 + i * 60, 1.0) for i in range(100)], [], 0, T0 - DAY)
    assert reader(db).series('b', '', 'value', T0, T0 + 2 * HOUR, 60, 900)['rest'] == T0
    db = Rows([(T0 + 2 * HOUR + i * 60, 1.0) for i in range(100)], [(T0 + i * 300, 7.0) for i in range(24)], T0 + 2 * HOUR, T0 + 2 * HOUR)
    got = reader(db).series('b', '', 'value', T0, T0 + 4 * HOUR, 60, 900)
    assert got['rest'] == T0 + 2 * HOUR and len(got['rows']) == 24
    with pytest.raises(hs.TooFine):
        reader(db).series('b', '', 'value', T0, T0 + 365 * DAY, 1, 900)


def test_an_hour_known_in_part_is_weighed_by_what_was_known():
    db = Rows([], [(T0, 0.0, 300), (T0 + 300, 5000.0, 10)], T0 + DAY, T0 + DAY)
    got = reader(db).series('b', '', 'value', T0, T0 + HOUR, 3600, 900)['rows']
    assert len(got) == 1 and round(got[0][1], 1) == round(5000 * 10 / 310, 1)


def test_without_a_heartbeat_the_last_value_ends_with_its_device():
    db = Rows([(T0, 5.0)], [], 0, T0)
    db.rows = lambda flux, was=db.rows: iter([{'_time': ('', ha.iso(T0 + 1800))}]) if '|> last()' in flux else was(flux)
    got = reader(db).series('b', ' and r["device"] == "d"', 'value', T0, T0 + DAY, 300, 0)['rows']
    assert got[-1][0] == T0 + 1800 + 900


def test_an_installations_own_heartbeat_counts():
    assert hb.endpoint_hold(conf(), {'influxdb': {'heartbeat_interval': 3600}}) == 7260 and hb.endpoint_hold(conf(), {}) == 1260


def test_a_months_energy_is_read_across_the_archive_and_the_points(monkeypatch):
    import influxdb_client
    asked = []
    api = SimpleNamespace(query=lambda flux, org=None: asked.append(flux) or [])
    monkeypatch.setattr(influxdb_client, 'InfluxDBClient', lambda **k: SimpleNamespace(query_api=lambda: api, close=lambda: None))
    pub = object.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(enabled=True, url='', token='', org='', bucket='b')
    monkeypatch.setattr(pub, '_reader', lambda: SimpleNamespace(reach=lambda b: {'first_raw': ha.nanos('2026-03-10T10:07:00Z') / 1e9}), raising=False)
    pub.energy_report(2026, 3, [{'name': 'e', 'label': 'E', 'unit': 'kWh'}], device_tag='m')
    old = [f for f in asked if '"b_5m"' in f]
    assert len(asked) == 3 and len(old) == 2 and all('r["_field"]=="value__last"' in f for f in old)
    assert 'stop:2026-03-10T10:15:00Z' in old[1] and 'start:2026-03-10T10:15:00Z' in asked[-1] and 'r["_field"]=="value"' in asked[-1]


def test_old_points_that_go_in_late_are_told_to_the_archive(monkeypatch):
    said = []
    monkeypatch.setattr(ha.Influx, 'write', lambda self, bucket, lines: said.append((bucket, lines)) or 0)
    pub = object.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(url='', token='', org='', bucket='b', archive=True)
    pub._tell_archive('b', time.time() - HOUR)
    assert said == []
    pub._tell_archive('b', time.time() - 6 * DAY)
    pub._tell_archive('c', time.time() - DAY)
    assert said[0][0] == 'b_5m' and said[0][1][0].startswith('mbg_archive_late at=')


def test_a_bucket_is_made_with_the_days_of_the_settings():
    made = []
    pub = object.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(enabled=True, org='o', raw_days=365)
    api = SimpleNamespace(find_bucket_by_name=lambda n: None, create_bucket=lambda **k: made.append(k['retention_rules']))
    pub.client = SimpleNamespace(buckets_api=lambda: api, organizations_api=lambda: SimpleNamespace(find_organizations=lambda org: [SimpleNamespace(id='1')]))
    assert pub.ensure_bucket('x') and pub.ensure_bucket('pq', keep_days=0)
    assert made[0][0].every_seconds == 365 * DAY and made[1] == []


def test_the_process_gets_the_token_on_stdin_and_only_the_active_gateway_starts_it(monkeypatch):
    from multibus.core import role
    seen = {}

    class Proc:
        def __init__(self, args, **kw):
            seen.update(args=args, env=kw['env'])
            self.stdin = SimpleNamespace(write=lambda s: seen.update(job=json.loads(s)), close=lambda: None)
            self.stdout = SimpleNamespace(__iter__=None, close=lambda: None)

        def poll(self):
            return 0
    monkeypatch.setattr(hs.subprocess, 'Popen', Proc)
    monkeypatch.setattr(hs.HistoryArchive, '_lines', staticmethod(lambda s: [{'bucket': 'b', 'state': 'refused', 'why': 'name_taken'}]))
    monkeypatch.setenv('INFLUXDB_TOKEN', 'secret')
    w = hs.HistoryArchive(conf(token='secret'), lambda: None, hb.specs, hb.general_hold)
    w.once(SimpleNamespace(oldest_unsent=lambda: {'b': 5.0}))
    assert seen['job']['token'] == 'secret' and 'secret' not in ' '.join(seen['args']) and 'INFLUXDB_TOKEN' not in seen['env']
    assert seen['job']['buckets'] == [{'bucket': 'b', 'holds': {'': 1260.0}, 'oldest_unsent': 5.0}]
    assert w.troubles() == [('b', 'no 5-minute archive: a bucket with the name of its archive exists and is not ours')]
    assert w._may()
    monkeypatch.setattr(role, 'is_active', lambda: False)
    assert not w._may()


@pytest.mark.parametrize('v,ok', [(0, True), (30, True), (365, True), (3650, True), (29, False), (-1, False), (True, False), ('365', False), (4000, False)])
def test_the_days_a_person_may_set(v, ok):
    from multibus.core.config import raw_days_ok
    assert raw_days_ok(v) is ok
