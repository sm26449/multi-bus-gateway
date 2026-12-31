# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0091: the export goes along a range in slices and says what the History page says."""
import random
import re
import threading
import time
from collections import defaultdict
from types import SimpleNamespace

import pytest

from multibus.outputs import history_archive as ha
from multibus.outputs import history_csv as hc
from multibus.outputs import history_export as hx
from multibus.outputs.history_store import Reader

T0 = 1798000200                                    # on five minutes, not on an hour


class Db:
    """As much of InfluxDB as the two readers ask for; {bucket: {(name, field): [(second, value)]}}."""

    def __init__(self, points):
        self.data = {'b': {(n, 'value'): sorted(p) for n, p in points.items()}, 'b_5m': defaultdict(list)}
        self.asked, self.brought, self.fail = [], 0, None

    def archive(self, until):
        from multibus.core.history_windows import windows
        for (n, _f), pts in list(self.data['b'].items()):
            for t, w in windows(pts, T0, until, 300, 900).items():
                for f, v in (('sum', w.mean * w.secs), ('secs', w.secs), ('min', w.low), ('max', w.high), ('last', w.last)):
                    self.data['b_5m'][(n, f'value__{f}')].append((t, v))

    def rows(self, flux):
        self.asked.append(flux)
        if self.fail:
            raise self.fail
        out = []
        for q in flux.split('from(')[1:]:
            bucket, a = re.search(r'bucket: "(\w+)"', q)[1], ha.nanos(re.search(r'start: ([^,)]+)', q)[1]) / 1e9
            b = re.search(r'stop: ([^)]+)\)', q)
            b = ha.nanos(b[1]) / 1e9 if b else 1e12
            name, field = re.search(r'"name"\] == "(\w+)"', q), re.search(r'"_field"\] == "(\w+)"', q)
            assert name or 'last()' in q
            pts = sorted((t, v) for (n, f), p in self.data[bucket].items() for t, v in p
                         if a <= t < b and (not name or n == name[1]) and (not field or f == field[1]))
            win = re.search(r'aggregateWindow\(every: (\d+)s, fn: (\w+)', q)
            if win:
                every, by = int(win[1]), defaultdict(list)
                for t, v in pts:
                    by[t // every].append(v)
                fn = {'sum': sum, 'min': min, 'max': max, 'last': lambda x: x[-1]}[win[2]]
                out += [{'_time': ('', ha.iso(min((k + 1) * every, b))), '_value': ('', str(fn(v))), 'result': ('', re.search(r'yield\(name: "(\w+)"', q)[1])}
                        for k, v in by.items()]
                continue
            if 'count()' in q:
                out += [{'_value': ('', str(len(pts)))}] if pts else []
                continue
            pts = pts[-1:] if 'last()' in q else pts[:1] if 'first()' in q else pts
            most = re.search(r'limit\(n: (\d+)', q)
            pts = pts[:int(most[1])] if most else pts
            self.brought += len(pts)
            out += [{'_time': ('', ha.iso_ms(t)), '_value': ('', str(v))} for t, v in pts]
        return iter(out)


def _reader(db, reach):
    r = Reader(SimpleNamespace(url='', token='', org=''))
    r.db, r.reach = db, lambda bucket: reach
    return r


def _where(name):
    return f' and r["name"] == "{name}" and r["device"] == "d"', 'value'


def _export(db, every, hold, reach=None, stop=None, said=None):
    g = hx.Gentle(stop or threading.Event(), said or (lambda e: {'error': str(e)}))
    g.stop.wait = lambda s: None                   # the pauses have a test of their own
    return hx.Export(_reader(db, reach or {}), 'b', _where, every, hold, g)


def _whole(ex, name, a, b, points=0):
    cut, n = ex.plan([name], a, b)
    r, out = hc.Range(a, b, ex.every, ''), []
    for x, y in hc.stretches(r, points or n):
        out += ex.rows(name, x, y, cut)
    return out, cut


def _data(seed, seconds):
    rnd, t, out = random.Random(seed), T0 - 5000, []
    while t < T0 + seconds:
        t += rnd.choice((1, 1, 5, 5, 10, 60, 60, 700 if rnd.random() < .2 else 5, 9000 if rnd.random() < .05 else 5))
        out.append((float(t), round(rnd.uniform(-50, 50), 2)))
        if rnd.random() < .003:                    # a burst
            out += [(t + i / 100, float(i)) for i in range(1, 80)]
            t += 1
    return out


@pytest.mark.parametrize('hold', [0, 900.0, 1260.0])
@pytest.mark.parametrize('every', [1, 7, 60, 300, 3600])
def test_the_figures_are_those_of_the_history_page(every, hold, monkeypatch):
    monkeypatch.setattr(hx, 'SLICE', 40)
    monkeypatch.setattr(hc, 'STRETCH', 50)
    a, b = T0 + 137, T0 + 137 + 6 * 3600
    db = Db({'p': _data(every, 7 * 3600)})
    monkeypatch.setattr('multibus.outputs.history_store.ROWS_CAP', 10 ** 6)
    page = _reader(db, {}).series('b', *_where('p'), a, b, every, hold)['rows']
    got, _cut = _whole(_export(db, every, hold), 'p', a, b)
    assert [r[0] for r in got] == [r[0] for r in page] and len(got) >= 5
    for x, y in zip(got, page):
        assert x == pytest.approx(y, abs=1e-6), x[0]


@pytest.mark.parametrize('every', [60, 120, 300, 900, 3600])
def test_from_the_archive_into_the_points_no_time_is_twice_or_missing(every):
    a, b, raw = T0 - T0 % 3600, T0 + 20 * 3600, T0 + 8 * 3600 + 1234
    db = Db({'p': [(float(t), float((t // 600) % 7)) for t in range(T0 - 3600, b, 60)]})
    db.archive(T0 + 18 * 3600)
    db.data['b'][('p', 'value')] = [p for p in db.data['b'][('p', 'value')] if p[0] >= raw]
    ex = _export(db, every, 900.0, {'first_raw': raw, 'until': T0 + 18 * 3600})
    got, cut = _whole(ex, 'p', a, b)
    assert cut % every == 0 and cut % 300 == 0 and (cut >= T0 + 17 * 3600 if every >= 300 else raw <= cut < raw + 900)
    at = T0 if every < 900 else a
    for end, mean, low, high, last in got:
        step = every if end > cut else max(every, 300)
        begin = max((-(-end // step) - 1) * step, a)
        assert at in (begin, a) or begin == T0, (begin, at)
        at = end
        assert low <= mean <= high
    assert at == b


def test_a_step_the_archive_cannot_be_cut_to_is_refused():
    from datetime import timezone
    for every, ok in (('7m', False), ('301s', False), ('10m', True), ('2m', True), ('7s', True), ('1d', True)):
        if ok:
            hc.ask('-6h', 'now()', every, timezone.utc, T0)
        else:
            with pytest.raises(hc.BadQuestion) as e:
                hc.ask('-6h', 'now()', every, timezone.utc, T0)
            assert e.value.code == 'every'


def test_each_point_is_brought_once_even_with_the_heartbeat_off():
    n = 5 * 3600 // 5
    db = Db({'p': [(T0 + i * 5.0, float(i)) for i in range(n)]})
    got, _ = _whole(_export(db, 1, 0), 'p', T0, T0 + 5 * 3600)
    assert len(got) == 5 * 3600 and db.brought < n * 1.05


def test_a_value_that_stopped_is_not_drawn_on():
    db = Db({'p': [(T0 + 10.0, 5.0)], 'other': [(T0 + 1000.0, 1.0)]})
    for hold, until in ((1200.0, T0 + 1210), (0, T0 + 1900)):       # hold 0: 15 minutes after its device's last word
        got, _ = _whole(_export(db, 60, hold), 'p', T0, T0 + 7200)
        assert got[-1][0] == -(-until // 60) * 60 and all(r[1] == 5.0 for r in got)


def test_it_pauses_after_every_question_and_leaves_off_when_nobody_waits():
    stop, waits = threading.Event(), []
    g = hx.Gentle(stop, None)
    stop.wait = waits.append
    g(lambda: time.sleep(0.02))
    assert waits and waits[0] >= 0.02
    stop.set()
    with pytest.raises(hx.Stopped):
        g(lambda: pytest.fail('asked'))


def test_a_database_that_does_not_answer_is_said():
    db = Db({'p': []})
    db.fail = ConnectionRefusedError(111, 'x')
    with pytest.raises(hx.NotRead) as e:
        _export(db, 60, 60, said=lambda ex: {'error': 'said', 'why': type(ex).__name__}).plan(['p'], T0, T0 + 60)
    assert e.value.res == {'error': 'said', 'why': 'ConnectionRefusedError'}


def test_many_points_make_short_stretches():
    r = hc.Range(0, 30 * 86400, 3600, '1h')
    few, many = list(hc.stretches(r, 1000)), list(hc.stretches(r, 10_000_000))
    assert len(few) == 1 and len(many) > 40
    assert many[0][0] == 0 and many[-1][1] == r.stop and all(x[1] == y[0] for x, y in zip(many, many[1:]))
