# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0091: the two CSV addresses, over the real application."""
import http.client
import socket
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from multibus.api import create_api
from multibus.core import clock
from multibus.core.config import Config
from multibus.core.config.models import DeviceConfig
from multibus.outputs.history_export import MAX_POINTS, NotRead, Stopped

NOW = 1798700000.0            # 2026-12-31 08:53:20 in Bucharest


class Db:
    """The publisher as the routes see it: a value a window, and the questions it was asked."""

    def __init__(self):
        self.config = SimpleNamespace(enabled=True, bucket='main')
        self.asked, self.months, self.fail_after = [], [], None
        self.points, self.slow, self.reading, self.stop = 1000, 0, threading.Lock(), None

    def history_export(self, bucket, tag, aggregate, group, every, hold, stop):
        db = self
        db.stop = stop

        class Source:
            def _asked(self, what):
                db.asked.append(what)
                if db.fail_after is not None and len(db.asked) > db.fail_after:
                    raise NotRead({'error': 'the database did not answer', 'why': {'code': 'timed_out'}})

            def plan(self, names, a, b):
                self._asked(('plan', a, b, bucket, tag, group))
                return a, db.points

            def rows(self, name, a, b, cut):
                self._asked((name, a, b))
                with db.reading:
                    if db.slow:
                        stop.wait(db.slow)
                    if stop.is_set():
                        raise Stopped
                    return [(i * every, 1.5, 1, 2, 2) for i in range(int(a // every) + 1, int(b // every) + 1)]
        return Source()

    def names_kept(self, bucket, tag):
        if self.fail_after is not None:
            raise OSError('down')
        return ['power_active_total', 'p1', 'old_thing'] if tag == 'main' else []

    def _not_answered(self, e):
        return {'error': str(e), 'why': {'code': 'no_answer'}}

    def query_history(self, name, *_a, **kw):
        self.asked.append((name, _a, kw))
        return {'series_mean': []}

    def energy_report(self, year, month, regs, tz, bucket, tag, marks):
        self.months.append((year, month))
        t = [{'name': r['name'], 'label': r['label'], 'unit': r['unit'], 'delta': 3.5} for r in regs]
        return {'year': year, 'month': month, 'totals': t,
                'daily': [{**x, 'days': [{'date': f'{year}-{month:02d}-01', 'delta': 3.5}]} for x in t]}


@pytest.fixture
def served(tmp_path, monkeypatch):
    for k in ('API_KEY', 'JANITZA_API_KEY'):
        monkeypatch.delenv(k, raising=False)
    cfg = Config(str(tmp_path / 'config.yaml'))
    cfg.selected_registers = [SimpleNamespace(name=n, label=lb, unit='W', influxdb_enabled=True, address=i, register_type='holding')
                              for i, (n, lb) in enumerate((('p1', 'Power one'), ('p2', '=evil()')))]
    cfg.load_energy_fields = lambda *_a: fields
    cfg.fields = fields = [{'name': 'imp', 'label': 'Import', 'unit': 'kWh', 'div': 1}]
    monkeypatch.setattr(type(cfg), 'primary_id', property(lambda self: 'main'), raising=False)
    monkeypatch.setattr(cfg, 'load_calculated', lambda *_a: [])
    app, _ = create_api(cfg, None, None, None)
    db = Db()
    monkeypatch.setattr(type(app.state.ctx), 'influxdb_publisher', property(lambda self: db), raising=False)
    clock.set_timezone('Europe/Bucharest')
    clock.set_now(lambda: NOW)
    yield app, db
    clock.set_now(None)


def test_a_day_of_two_measurements(served):
    app, db = served
    r = TestClient(app).get('/api/history.csv?name=p1&name=p2&name=p1&start=2026-12-30&stop=2026-12-30&every=1h&format=excel_comma')
    assert r.status_code == 200, r.text
    lines = r.content.decode('utf-8-sig').splitlines()
    assert lines[0] == "interval_start;interval_end;utc_offset;Power one [W];'=evil() [W];source"
    assert lines[1] == '2026-12-30 00:00:00;2026-12-30 01:00:00;UTC+02:00;1,5;1,5;points' and len(lines) == 25
    assert 'filename="history_main_2026-12-30_1h.csv"' in r.headers['content-disposition'] and r.headers['content-type'].startswith('text/csv')
    assert [q[0] for q in db.asked] == ['plan', 'p1', 'p2'] and db.stop.is_set()


@pytest.mark.parametrize('q,code', [
    ('name=p1&start=-1095d&every=1m', 'too_many'), ('name=nope', 'unknown'), ('name=p1&fn=sum', 'fn'), ('name=p1&format=xls', 'format'),
    ('name=p1&start=2027-02-01', 'empty'), ('&'.join(f'name=n{i}' for i in range(21)), 'names')])
def test_a_wrong_question_asks_the_database_nothing(served, q, code):
    app, db = served
    r = TestClient(app).get('/api/history.csv?' + q)
    assert r.status_code == 422 and r.json()['detail']['code'] == code and r.json()['detail']['errors']
    assert not db.asked


def test_a_device_that_is_not_there(served):
    assert TestClient(served[0]).get('/api/history.csv?name=p1&device=ghost').status_code == 404


def test_a_database_that_does_not_answer_is_said_before_the_file_begins(served):
    app, db = served
    db.fail_after = 0
    r = TestClient(app).get('/api/history.csv?name=p1')
    assert r.status_code == 502 and r.json()['detail']['why']['code'] == 'timed_out'


def test_more_points_than_one_file_may_read_are_refused_with_their_number(served):
    app, db = served
    db.points = MAX_POINTS + 1
    r = TestClient(app).get('/api/history.csv?name=p1')
    assert r.status_code == 422 and r.json()['detail']['code'] == 'too_much' and r.json()['detail']['points'] == MAX_POINTS + 1
    assert [q[0] for q in db.asked] == ['plan']


@pytest.fixture
def port(served):
    """The same over a real socket."""
    import uvicorn
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        n = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(served[0], host='127.0.0.1', port=n, log_level='critical', lifespan='off'))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield n
    server.should_exit = True
    t.join(10)


LONG = '/api/history.csv?name=p1&start=-30d&every=1m'


def test_a_file_that_breaks_off_half_way_is_not_taken_for_a_whole_one(served, port):
    _app, db = served
    for gzip in ({}, {'Accept-Encoding': 'gzip'}):
        db.asked.clear()
        db.fail_after = 3
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
        c.request('GET', LONG, headers=gzip)
        r = c.getresponse()
        assert r.status == 200
        with pytest.raises((http.client.IncompleteRead, ConnectionError)):
            r.read()
        c.close()
    db.fail_after = None
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
    c.request('GET', LONG)
    body = c.getresponse().read().decode().splitlines()
    assert len(body) == 30 * 1440 + 1 and len(set(body)) == len(body)
    c.close()


def test_a_client_that_leaves_ends_the_reading_and_the_next_one_is_served(served, port):
    _app, db = served
    db.slow = 30
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    c.request('GET', LONG)
    r = c.getresponse()
    assert r.read(10)                              # the head comes at once, before the first stretch is read
    for _ in range(100):
        if db.reading.locked():
            break
        time.sleep(0.05)
    first = db.stop
    r.close()
    c.close()
    assert first.wait(10), 'the worker was not told'
    db.slow = 0
    t = time.monotonic()
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    c.request('GET', '/api/history.csv?name=p1')
    assert c.getresponse().read().count(b'points') > 200 and time.monotonic() - t < 10
    c.close()


def test_a_month_and_a_year_of_energy(served):
    app, db = served
    c = TestClient(app)
    r = c.get('/api/energy.csv?year=2026&month=12')
    assert r.status_code == 200, r.text
    assert db.months == [(2026, 12)] and r.text.splitlines()[0].startswith('day,') and r.text.splitlines()[1].startswith('2026-12-01,3.5')
    db.months.clear()
    r = c.get('/api/energy.csv?year=2026&by=month')
    assert [m for _y, m in db.months] == list(range(1, 13)) and len(r.text.splitlines()) == 13
    assert 'energy_2026_by-month.csv' in r.headers['content-disposition']


def test_a_device_without_counters_gives_no_empty_file(served):
    app, _db = served
    app.state.ctx.config.fields.clear()
    r = TestClient(app).get('/api/energy.csv?year=2026&month=12&device=main')
    assert r.status_code == 422 and r.json()['detail']['code'] == 'no_counters'


@pytest.mark.parametrize('q', ['year=2027&month=1', 'year=2026&by=week', 'year=2026&format=pdf', 'year=2026&month=13'])
def test_an_energy_question_that_has_no_answer(served, q):
    app, db = served
    assert TestClient(app).get('/api/energy.csv?' + q).status_code == 422 and not db.months


@pytest.fixture
def had(served, monkeypatch):
    """The primary as a real configuration has it: a device, with a tag of its own."""
    cfg = served[0].state.ctx.config
    dev = DeviceConfig(id='main', name='Main', influxdb_device_tag='main')
    of = cfg.get_device
    monkeypatch.setattr(cfg, 'get_device', lambda i: dev if i == 'main' else of(i))
    return served


def test_what_is_measured_no_more_is_listed_when_asked_for(had):
    """F12: after a change of template the points are still there; so is their name."""
    c = TestClient(had[0])
    assert 'past' not in c.get('/api/history/registers').json()
    past = c.get('/api/history/registers?past=true').json()['past']
    assert [x['name'] for x in past] == ['power_active_total', 'old_thing']            # p1 is measured today
    assert past[0]['unit'] == 'W' and past[1]['unit'] == ''                            # the dictionary's, or none


def test_the_past_is_read_by_the_devices_own_tag(had):
    """The primary is read without a tag; a name it has no more could be another device's in that bucket."""
    app, db = had
    c = TestClient(app)
    c.get('/api/history?name=old_thing')
    c.get('/api/history?name=p1')
    assert 'main' in repr(db.asked[0][1:]) and db.asked[0][0] == 'old_thing'
    assert 'main' not in repr(db.asked[1][1:])


def test_the_past_goes_in_the_file_too(had):
    app, db = had
    r = TestClient(app).get('/api/history.csv?name=power_active_total&start=2026-12-30&stop=2026-12-30&every=1h')
    assert r.status_code == 200 and 'main' in db.asked[0]


def test_the_totals_an_installation_has_no_more(served, monkeypatch):
    """F12: they are fields of their own, kept under the installation and, for a later group, its group."""
    app, db = served
    cfg, asked = app.state.ctx.config, []
    monkeypatch.setattr(cfg, 'get_raw_endpoint', lambda i: {'id': 'plant', 'aggregate': {'influxdb': {'bucket': 'b2'}}} if i == 'plant' else None)
    db.totals_kept = lambda bucket, eid, group='': asked.append((eid, group)) or ['power_active_total', 'old_total']
    c = TestClient(app)
    past = c.get('/api/history/registers?device=plant&past=true').json()['past']
    assert {x['name'] for x in past} == {'power_active_total', 'old_total'}
    assert c.get('/api/history/registers?device=plant&past=true&group=meters').status_code == 200
    assert asked == [('plant', ''), ('plant', 'meters')]


def test_the_totals_are_asked_as_they_are_written():
    from multibus.outputs.influxdb_publisher import InfluxDBPublisher
    asked, pub = [], InfluxDBPublisher.__new__(InfluxDBPublisher)
    names = ['energy', 'energy__max', 'energy__secs', 'odd__name']

    class Reader:
        class db:
            @staticmethod
            def rows(flux):
                asked.append(flux)
                return [{'_value': ('string', n)} for n in names]
    pub.config, pub._reader = SimpleNamespace(bucket='main'), lambda: Reader
    assert pub.totals_kept('b', 'plant') == ['energy', 'odd__name']           # without the archive's own parts
    assert 'bucket: "b"' in asked[0] and 'bucket: "b_5m"' in asked[1] and 'tag: "_field"' in asked[0]
    assert '(r) => r["aggregate"] == "endpoint" and not exists r["group"] and r["device"] == "plant"' in asked[0]
    pub.totals_kept('b', 'plant', 'meters')
    assert 'r["group"] == "meters"' in asked[2]


def test_a_database_that_does_not_answer_says_so_about_the_past(had):
    app, db = had
    db.fail_after = 0
    c = TestClient(app)
    assert c.get('/api/history/registers').status_code == 200 and c.get('/api/history/registers?past=true').status_code == 502
