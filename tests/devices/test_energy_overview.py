# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The energy overview (ADR-0067): signs, freshness, the balance, today's energy, the setup API."""
import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from multibus.devices import energy_overview as eo

GRID = {'device': 'm', 'power': 'p'}
FULL = {'solar': [{'device': 'pv', 'power': 'p'}], 'grid': GRID, 'battery': {'device': 'bat', 'power': 'p', 'soc': 'soc'}}


class World:
    """Devices with one store each; ``endpoints``: id → its devices."""

    def __init__(self, overview, endpoints=None, disabled=()):
        self.energy_overview, self.stores = overview, {}
        self.endpoints_ = endpoints or {}
        self.disabled = set(disabled)

    def put(self, dev, unit='W', age=0.0, **values):
        store = self.stores.setdefault(dev, {})
        for name, v in values.items():
            store[name] = {'name': name, 'value': v, 'unit': unit, 'interval': 5, 'ts': time.time() - age,
                           'mono': None if age is None else time.monotonic() - age}
        return self

    def _dev(self, did):
        ep = next((e for e, ds in self.endpoints_.items() if did in ds), '')
        return SimpleNamespace(id=did, name=did.upper(), enabled=did not in self.disabled, endpoint_id=ep, group_id='',
                               template='', influxdb_bucket='b', influxdb_device_tag=did)

    def get_device(self, did):
        return self._dev(did) if did in self.stores else None

    def get_raw_endpoint(self, ep):
        return {'id': ep, 'name': ep} if ep in self.endpoints_ else None

    def endpoint_devices(self, ep):
        return [self._dev(d) for d in self.endpoints_[ep]]

    def load_device_registers(self, dev, **kw):
        return [], {}

    def store_for(self, did):
        return self.stores.get(did)

    def now(self):
        return eo.now(self, self)


@pytest.fixture(autouse=True)
def no_aggregator(monkeypatch):
    monkeypatch.setattr(eo._agg, 'compute_endpoint_aggregates', lambda *a, **k: {})
    monkeypatch.setattr(eo._agg, 'asleep_units', lambda ep, g=None: frozenset())


def test_everything_adds_up_and_the_consumption_is_said_to_be_calculated():
    got = World(FULL).put('pv', p=12000).put('m', p=-3000).put('bat', p=2000).put('bat', unit='%', soc=63).now()
    r = got['roles']
    assert (r['solar']['w'], r['grid']['w'], r['battery']['w'], r['battery']['soc']) == (12000, -3000, 2000, 63)
    assert r['load'] == {'state': 'ok', 'w': 7000, 'calculated': True}
    b = got['balance']
    assert b['from'] == {'solar': 12000, 'battery': 0, 'grid': 0}
    assert b['to'] == {'load': 7000, 'battery': 2000, 'grid': 3000} and b['difference'] == 0


@pytest.mark.parametrize('role,word', [('grid', 'export'), ('battery', 'discharging')])
def test_the_operator_says_what_a_positive_value_means(role, word):
    cfg = {**FULL, role: {**FULL[role], 'positive_is': word}}
    w = World(cfg).put('pv', p=0).put('m', p=500).put('bat', p=500)
    assert w.now()['roles'][role]['w'] == -500


def test_a_load_that_reads_negative_while_consuming():
    cfg = {**FULL, 'load': {'device': 'm', 'power': 'l', 'positive_is': 'generation'}}
    got = World(cfg).put('pv', p=5000).put('m', p=0, l=-4000).put('bat', p=0).now()
    assert got['roles']['load']['w'] == 4000 and 'calculated' not in got['roles']['load']
    assert got['balance']['difference'] == 1000          # measured: what is missing is shown


@pytest.mark.parametrize('age', [400, None])
def test_an_old_or_undated_value_is_no_value_and_stops_the_balance(age):
    w = World(FULL).put('pv', p=9000).put('bat', p=0)
    w.put('m', p=100)
    w.stores['m']['p']['mono'] = None if age is None else time.monotonic() - age
    got = w.now()
    assert got['roles']['grid']['state'] == 'stale' and got['roles']['grid']['w'] is None
    assert got['roles']['load']['w'] is None and got['balance'] is None


def test_no_consumption_is_worked_out_while_a_role_is_unsaid():
    cfg = {'solar': FULL['solar'], 'grid': GRID}
    got = World(cfg).put('pv', p=5000).put('m', p=-1000).now()
    assert got['unsaid'] == ['battery'] and 'load' not in got['roles'] and got['balance'] is None
    got = World({**cfg, 'absent': ['battery']}).put('pv', p=5000).put('m', p=-1000).now()
    assert got['roles']['load']['w'] == 4000


def test_the_grid_alone_is_the_grid_not_the_consumption():
    got = World({'grid': GRID, 'absent': ['battery', 'solar']}).put('m', p=800).now()
    assert list(got['roles']) == ['grid'] and got['balance'] is None


def test_wrong_signs_are_said_not_shown_as_a_number():
    got = World({**FULL, 'absent': []}).put('pv', p=1000).put('m', p=-5000).put('bat', p=0).now()
    assert got['roles']['load']['state'] == 'disagree' and got['roles']['load']['w'] is None
    got = World(FULL).put('pv', p=5000).put('m', p=-5040).put('bat', p=0).now()
    assert got['roles']['load']['w'] == 0                # the meters are not read at one instant


def test_an_installation_is_the_sum_of_its_units_and_a_silent_one_is_said():
    cfg = {'solar': [{'endpoint': 'plant', 'power': 'p'}], 'grid': GRID, 'absent': ['battery']}
    w = World(cfg, {'plant': ['a', 'b', 'c']}, disabled=['c']).put('a', p=1000).put('b', unit='kW', p=2).put('c', p=9999)
    w.put('m', p=0)
    assert w.now()['roles']['solar']['w'] == 3000
    w.put('b', unit='kW', age=500, p=2)
    got = w.now()
    assert got['roles']['solar']['state'] == 'partial' and got['roles']['solar']['w'] == 1000
    assert got['roles']['load']['w'] is None


def test_inverters_asleep_are_zero_and_the_night_still_has_a_consumption(monkeypatch):
    monkeypatch.setattr(eo._agg, 'asleep_units', lambda ep, g=None: frozenset({'a', 'b'}))
    cfg = {'solar': [{'endpoint': 'plant', 'power': 'p'}], 'grid': GRID, 'absent': ['battery']}
    got = World(cfg, {'plant': ['a', 'b']}).put('a', age=9000, p=5).put('b', age=9000, p=5).put('m', p=700).now()
    assert got['roles']['solar']['state'] == 'asleep' and got['roles']['load']['w'] == 700


def test_gone_disabled_and_not_a_power():
    w = World({'grid': {'device': 'nope', 'power': 'p'}}).put('m', p=1)
    assert w.now()['roles']['grid']['state'] == 'missing'
    w = World({'grid': {'device': 'm', 'power': 'renamed'}}).put('m', p=1)
    assert w.now()['roles']['grid']['state'] == 'missing'
    w.load_device_registers = lambda dev, **kw: ([SimpleNamespace(name='renamed', label='', unit='W')], {})
    assert w.now()['roles']['grid']['state'] == 'stale'                 # in its map, not read yet: it is not gone
    assert World({'grid': GRID}, disabled=['m']).put('m', p=1).now()['roles']['grid']['state'] == 'off'
    assert World({'grid': GRID}).put('m', unit='kWh', p=1).now()['roles']['grid']['state'] == 'unit'


def test_the_setup_is_judged_whole():
    clean, errs = eo.check({'solar': {'device': 'pv', 'power': 'p'}, 'absent': ['battery']})
    assert not errs and clean['solar'] == [{'device': 'pv', 'power': 'p', 'positive_is': 'generation'}]
    _c, errs = eo.check({'grid': {'device': 'm', 'endpoint': 'x', 'power': 'p'}, 'solar': [{'device': 'a', 'power': 'p'}] * 2,
                         'load': {'device': 'm', 'positive_is': 'import'}, 'x': 1, 'absent': ['grid']})
    assert set(errs) == {'grid', 'solar', 'load.power', 'load.positive_is', 'x', 'absent'}
    # written wrong by hand: that role is left out, the page is not
    assert list(eo.stored(SimpleNamespace(energy_overview={'grid': GRID, 'solar': 'pv'}))) == ['grid']


# ── energy today ─────────────────────────────────────────────────────────────

MID = 1_700_000_000.0


@pytest.mark.parametrize('live,before,first,last,want', [
    (110.0, (100.0, MID - 60), (100.1, MID + 60), (109.0, MID + 9000), {'v': 10.0}),
    (None, (100.0, MID - 60), (100.1, MID + 60), (109.0, MID + 9000), {'v': 9.0, 'until': MID + 9000}),
    # three silent days: what came in them is not today's
    (150.0, (100.0, MID - 3 * 86400), (140.0, MID + 36000), None, {'v': 10.0, 'since': MID + 36000}),
    # asleep since sunset and nothing moved: the day is whole
    (110.0, (100.0, MID - 25000), (100.0, MID + 25000), None, {'v': 10.0}),
    (110.0, None, (104.0, MID + 7200), None, {'v': 6.0, 'since': MID + 7200}),
    (3.0, (100.0, MID - 60), (100.1, MID + 60), None, {'why': 'counter reset'}),
    (None, (100.0, MID - 60), None, None, {'why': 'no value today'}),
    (5.0, None, None, None, {'why': 'no history'}),
    # nothing recorded for days, a live value now: which day it was counted in is not known
    (150.0, (100.0, MID - 3 * 86400), None, None, {'why': 'no history'}),
    (100.0, (100.0, MID - 3 * 86400), None, None, {'v': 0.0}),
])
def test_a_counter_since_midnight(live, before, first, last, want):
    assert eo.counted(live, before, first, last, MID) == pytest.approx(want)


def test_midnight_is_the_local_one_also_when_the_clock_changes():
    tz = ZoneInfo('Europe/Bucharest')
    at = datetime(2026, 10, 25, 12, tzinfo=tz).timestamp()
    mid, day = eo.midnight_of('Europe/Bucharest', at)
    assert day == '2026-10-25' and at - mid == 13 * 3600      # 25 hours that day
    assert eo.midnight_of('Not/AZone', at)[1] == '2026-10-25'


def _row(role, energy, live, daily=False, factor=1e-3, asleep=False):
    return {'role': role, 'energy': energy, 'live': live, 'daily': daily, 'factor': factor, 'asleep': asleep}


E = {'solar': [{'device': 'pv', 'power': 'p', 'energy': 'e'}], 'absent': ['battery'],
     'grid': {'device': 'm', 'power': 'p', 'energy_in': 'i', 'energy_out': 'o'}}


def test_the_consumption_of_today_only_from_whole_figures():
    rows = [_row('solar', 'energy', 41000.0, daily=True), _row('grid', 'energy_in', 12000.0), _row('grid', 'energy_out', 28000.0)]
    hist = {'before': (10000.0, MID - 5)}
    got = eo.today(rows, lambda r: hist, E, MID)
    assert got['solar']['energy']['kwh'] == 41 and got['grid']['energy_in']['kwh'] == 2 and got['grid']['energy_out']['kwh'] == 18
    assert got['load']['energy'] == {'kwh': 25.0, 'calculated': True}
    rows.append(_row('solar', 'energy', None, daily=True))    # a second inverter without an answer
    got = eo.today(rows, lambda r: hist, E, MID)
    assert got['solar']['energy']['partial'] and 'load' not in got
    got = eo.today(rows[:3], lambda r: None, E, MID)          # the database is silent
    assert got['grid']['energy_in']['kwh'] is None and 'load' not in got


def test_a_meter_that_went_quiet_today_is_said_and_no_consumption_is_worked_out():
    rows = [_row('solar', 'energy', 41000.0, daily=True), {**_row('grid', 'energy_in', 12000.0), 'until': MID + 36000},
            _row('grid', 'energy_out', 28000.0)]
    got = eo.today(rows, lambda r: {'before': (10000.0, MID - 5)}, E, MID)
    assert got['grid']['energy_in'] == {'kwh': 2.0, 'of': 1, 'got': 1, 'until': MID + 36000} and 'load' not in got


def test_an_inverter_not_read_since_a_restart_still_has_its_unit(monkeypatch):
    """EO-NIGHT-4: it sleeps, the store is empty, and its energy of the day is in the history."""
    w = World({'solar': [{'device': 'a', 'power': 'p', 'energy': 'e'}]})
    w.stores['a'] = {}
    monkeypatch.setattr(w, 'load_device_registers', lambda dev, **kw: ([SimpleNamespace(name='e', label='', unit='Wh', daily=False)], {}))
    rows = eo.items(w, w, None, w.energy_overview, MID)
    assert rows[0]['live'] is None and rows[0]['factor'] == 1e-3
    got = eo.today(rows, lambda r: {'before': (100000.0, MID - 60), 'first': (100000.0, MID + 60), 'last': (109100.0, MID + 60000)},
                   w.energy_overview, MID)
    assert got['solar']['energy']['kwh'] == 9.1


def test_asleep_now_does_not_make_the_day_of_an_inverter_that_stopped_at_eleven_whole():
    DARK = MID + 16 * 3600
    solar = {**_row('solar', 'energy', 41000.0, daily=True, asleep=True), 'dark_from': DARK}
    rest = [_row('grid', 'energy_in', 12000.0, daily=True), _row('grid', 'energy_out', 28000.0, daily=True)]
    got = eo.today([{**solar, 'until': DARK + 600}, *rest], lambda r: None, E, MID)
    assert 'until' not in got['solar']['energy'] and got['load']['energy']['kwh'] == 25.0
    got = eo.today([{**solar, 'until': MID + 11 * 3600}, *rest], lambda r: None, E, MID)
    assert got['solar']['energy']['until'] == MID + 11 * 3600 and 'load' not in got
    # silent since yesterday: 0 kWh only before the first light, in the evening it is not known
    for dark, want in ((MID - 6 * 3600, {'kwh': 0.0, 'of': 1, 'got': 1}),
                       (DARK, {'kwh': None, 'of': 1, 'got': 0, 'why': 'no value today'})):
        for daily in (True, False):
            row = {**_row('solar', 'energy', None, daily=daily, asleep=True), 'dark_from': dark}
            assert eo.today([row], lambda r: {'before': (5.0, MID - 9000)}, E, MID)['solar']['energy'] == want


def test_since_when_the_sun_is_low():
    from multibus.core import sun
    noon = datetime(2026, 12, 24, 12, 0, tzinfo=ZoneInfo('Europe/Paris')).timestamp()
    assert sun.low_since(48.85, 2.35, noon) == noon                        # 17 degrees up
    evening = noon + 9 * 3600
    dark = sun.low_since(48.85, 2.35, evening)
    assert noon + 2 * 3600 < dark < noon + 4 * 3600
    morning = noon - 5 * 3600                                             # still dark since the day before
    assert sun.low_since(48.85, 2.35, morning) < noon - 12 * 3600


def test_an_inverter_not_awake_yet_made_nothing_today():
    got = eo.today([{**_row('solar', 'energy', None, asleep=True), 'dark_from': MID - 9000}], lambda r: {'before': (5.0, MID - 9000)}, E, MID)
    assert got['solar']['energy']['kwh'] == 0


# ── what is proposed ─────────────────────────────────────────────────────────

def _src(kind, power=(), energy=(), percent=(), **who):
    return {**who, 'kind': kind, 'name': 'x', 'fields': {
        'power': [{'name': n} for n in power], 'energy': [{'name': n} for n in energy], 'percent': [{'name': n} for n in percent]}}


def test_a_hybrids_output_is_never_proposed_as_solar():
    deye = _src('inverter', ['power_active_total', 'power_pv', 'power_grid', 'battery_power'], percent=['soc'], device='deye')
    got = eo.proposal([deye], lambda d: {})
    assert got['solar'][0]['power'] == 'power_pv' and got['grid']['power'] == 'power_grid'
    assert got['battery'] == {'device': 'deye', 'power': 'battery_power', 'positive_is': 'charging', 'soc': 'soc'}


def test_the_connection_point_and_the_inverter_group_are_proposed():
    meter = _src('meter', ['power_active_total'], ['energy_active_import', 'energy_active_export'], device='m')
    unit = _src('inverter', ['power_active_total'], device='u1')
    plant = _src('inverter', ['power_active_total'], ['energy_active_export'], endpoint='pv', group='inverters')
    got = eo.proposal([meter, unit, plant], lambda d: {'role': 'connection_point', 'positive_is': 'export'} if d == 'm' else {})
    assert got['grid']['positive_is'] == 'export' and got['grid']['energy_in'] == 'energy_active_import'
    assert got['solar'][0]['endpoint'] == 'pv' and 'battery' not in got


def test_an_ac_output_is_not_proposed_where_something_knows_of_a_battery():
    sun = _src('inverter', ['power_active_total'], device='sun2000')
    luna = _src('battery', ['battery_power'], ['battery_energy_charged_total'], ['soc'], device='luna')
    got = eo.proposal([sun, luna], lambda d: {})
    assert 'solar' not in got and got['battery']['energy_in'] == 'battery_energy_charged_total'
    site = _src('site', ['power_pv', 'power_load'], ['energy_today'], device='site')
    assert eo.proposal([sun, luna, site], lambda d: {})['solar'][0]['device'] == 'site'


def test_one_pack_is_never_proposed_as_the_battery():
    packs = [_src('battery', ['battery_power'], percent=['soc'], device=f'p{i}', of='bank/units') for i in (1, 2)]
    bank = _src('battery', ['battery_power'], percent=['soc'], endpoint='bank', group='units', units=2)
    got = eo.proposal([*packs, bank], lambda d: {})['battery']
    assert got['endpoint'] == 'bank' and 'soc' not in got


def test_one_of_two_batteries_on_their_own_is_not_the_battery():
    two = [_src('battery', ['battery_power'], percent=['soc'], device=f'p{i}') for i in (1, 2)]
    assert 'battery' not in eo.proposal(two, lambda d: {}) and 'battery' in eo.proposal(two[:1], lambda d: {})


def test_a_batterys_own_meter_is_proposed_when_only_it_counts_the_energy():
    gx = _src('site', ['battery_power'], percent=['soc'], device='gx')
    one = _src('battery', ['battery_power'], ['charged_energy', 'discharged_energy'], ['soc'], device='b1')
    got = eo.proposal([gx, one], lambda d: {})['battery']
    assert got['device'] == 'b1' and got['energy_in'] == 'charged_energy'
    assert eo.proposal([gx, one, {**one, 'device': 'b2'}], lambda d: {})['battery']['device'] == 'gx'


# ── API ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def api(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None, connected=False, disconnect=lambda: None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    return TestClient(app), cfg, app


def test_set_up_read_and_removed(api):
    client, cfg, app = api
    assert client.get('/api/overview').json()['configured'] is False
    assert client.get('/api/overview/today').json() == {'roles': {}}
    r = client.get('/api/overview/config')
    assert r.status_code == 200 and r.json()['config'] == {}
    did = cfg.devices[0].id
    body = {'grid': {'device': did, 'power': 'x', 'energy_in': 'e'}}
    ok = client.put('/api/overview/config', json=body, headers={'If-Match': r.headers['ETag']})
    assert ok.status_code == 200, ok.text
    assert client.put('/api/overview/config', json={}, headers={'If-Match': r.headers['ETag']}).status_code == 412
    from multibus.core.config import Config
    assert Config(str(cfg.config_path)).energy_overview['grid']['device'] == did
    app.state.registry.ensure_store(did)[1] = {'name': 'x', 'value': 5, 'unit': 'W', 'interval': 5,
                                               'mono': time.monotonic(), 'ts': time.time()}
    assert client.get('/api/overview').json()['roles']['grid']['w'] == 5
    assert client.get('/api/overview/today').status_code == 200          # no InfluxDB: no figure, no error
    bad = client.put('/api/overview/config', json={'grid': {'device': 'nope', 'power': 'x'}})
    assert bad.status_code == 422 and 'does not exist' in bad.text
    assert client.put('/api/overview/config', json={}).status_code == 200
    assert Config(str(cfg.config_path)).energy_overview == {}


def test_the_same_inverter_by_two_ways_is_refused_at_the_second(api):
    client, cfg, _app = api
    did = cfg.devices[0].id
    twice = {'solar': [{'device': did, 'power': 'x'}, {'device': did, 'power': 'x', 'energy': 'e'}]}
    r = client.put('/api/overview/config', json=twice)
    assert r.status_code == 422 and 'counted twice' in r.text


def test_a_lone_inverter_at_night_through_the_api(api, monkeypatch):
    """The real night rule, on a device of no installation (its template sleeps with the sun)."""
    client, cfg, app = api
    did = cfg.devices[0].id
    from multibus.devices import endpoint_aggregator as agg
    from multibus.outputs.alerting import sun_sleep
    monkeypatch.setattr(sun_sleep, 'sleeps_with_sun', lambda dev, get: True)
    monkeypatch.setattr(agg, '_sun_elevation', lambda place: -20.0)
    app.state.registry.ensure_store(did)[1] = {'name': 'x', 'value': 5, 'unit': 'W', 'interval': 5,
                                               'mono': time.monotonic() - 7200, 'ts': time.time() - 7200}
    body = {'solar': [{'device': did, 'power': 'x', 'energy': 'e'}]}
    assert client.put('/api/overview/config', json=body).status_code == 200
    r = client.get('/api/overview')
    assert r.status_code == 200 and r.json()['roles']['solar']['state'] == 'asleep'
    assert client.get('/api/overview/today').status_code == 200
    monkeypatch.setattr(agg, '_sun_elevation', lambda place: 40.0)
    assert client.get('/api/overview').json()['roles']['solar']['state'] == 'stale'


def test_one_unreadable_bucket_does_not_silence_the_others(monkeypatch):
    import influxdb_client
    from multibus.core.config import InfluxDBConfig
    from multibus.outputs.influxdb_publisher import InfluxDBPublisher
    seen = []

    class Api:
        def query(self, flux, org=None):
            seen.append(flux)
            if '"gone"' in flux:
                raise RuntimeError('bucket not found')
            rec = SimpleNamespace(get_value=lambda: 7.0, get_time=lambda: datetime.fromtimestamp(MID - 5, ZoneInfo('UTC')),
                                  values={'result': 'before'})
            return [SimpleNamespace(records=[rec])]
    monkeypatch.setattr(influxdb_client, 'InfluxDBClient', lambda **k: SimpleNamespace(query_api=Api, close=lambda: None))
    pub = InfluxDBPublisher.__new__(InfluxDBPublisher)
    pub.config = InfluxDBConfig(enabled=True)
    got = pub.counters_around([{'bucket': 'gone', 'device': 'a', 'name': 'e'},
                               {'bucket': 'b', 'device': 'd"x', 'name': '$${e'}], MID)
    assert got == [None, {'before': (7.0, MID - 5)}]
    assert '$' not in seen[1] and 'r["device"] == "dx"' in seen[1]


def test_a_source_that_is_gone_or_off_is_said_and_no_consumption_is_worked_out(api):
    client, cfg, app = api
    did = cfg.devices[0].id
    app.state.registry.ensure_store(did)[1] = {'name': 'e', 'value': 5, 'unit': 'kWh', 'interval': 5,
                                               'mono': time.monotonic(), 'ts': time.time()}
    conf = {'solar': [{'device': did, 'power': 'x', 'energy': 'e'}, {'device': 'gone', 'power': 'x', 'energy': 'e'}]}
    rows = eo.items(cfg, app.state.registry, None, conf, MID)
    assert [r.get('why') for r in rows] == [None, 'source missing']
    rows[0].update(live=5.0, daily=True)
    grid = [_row('grid', 'energy_in', 2.0, daily=True, factor=1), _row('grid', 'energy_out', 1.0, daily=True, factor=1)]
    full = {**E, 'solar': conf['solar']}
    got = eo.today([*rows, *grid], lambda r: None, full, MID)
    assert got['solar']['energy']['partial'] is True and got['solar']['energy']['of'] == 2 and 'load' not in got
    assert 'load' in eo.today([rows[0], *grid], lambda r: None, full, MID)
    cfg.devices[0].enabled = False
    assert [r['why'] for r in eo.items(cfg, app.state.registry, None, conf, MID)] == ['source off', 'source missing']


@pytest.mark.parametrize('daily', [False, True])
def test_a_unit_switched_off_at_noon_keeps_its_morning(monkeypatch, daily):
    monkeypatch.setattr(eo, 'is_daily', lambda *a: daily)
    cfg = {'solar': [{'endpoint': 'plant', 'power': 'p', 'energy': 'e'}]}
    noon = MID + 12 * 3600
    w = World(cfg, {'plant': ['a', 'b', 'c']}, disabled=['b', 'c'])
    for d in 'abc':
        w.put(d, unit='kWh', e=30.0)
    for d in 'bc':
        w.stores[d]['e'].update(ts=MID - 3600)           # nothing read since the restart
    rows = eo.items(w, w, None, cfg, MID)
    assert [(r['dev'].id, r.get('off', False)) for r in rows] == [('a', False), ('b', True), ('c', True)]
    rows[0]['live'] = 30.0
    hist = {'a': {'before': (20.0, MID - 5), 'first': (20.0, MID + 5), 'last': (30.0, noon)},
            'b': {'before': (20.0, MID - 5), 'first': (20.0, MID + 5), 'last': (24.0, noon)},
            'c': {'before': (20.0, MID - 5)}}
    cell = eo.today(rows, lambda r: hist[r['dev'].id], cfg, MID)['solar']['energy']
    assert cell['kwh'] == (54.0 if daily else 14.0) and cell['until'] == noon
    assert cell['of'] == cell['got'] == 2 and 'partial' not in cell          # c was off before today


def test_a_device_named_by_itself_and_by_its_installation_counts_once():
    cfg = {**FULL, 'solar': [{'endpoint': 'roof', 'power': 'p'}, {'device': 'pv', 'power': 'p'}]}
    w = World(cfg, {'roof': ['pv', 'pv2']}).put('pv', p=20000).put('pv2', p=3500).put('m', p=-19800).put('bat', p=1200)
    assert w.now()['roles']['solar']['w'] == 23500 and w.now()['roles']['load']['w'] == 2500
    cfg['solar'].reverse()                                       # the other way round too
    assert w.now()['roles']['solar']['w'] == 23500
    assert 'PV is already in another source' in eo.Reader(w, w).counted_twice(cfg)['solar[1]']


def test_the_energy_of_a_source_named_twice_is_asked_once():
    cfg = {'solar': [{'endpoint': 'roof', 'power': 'p', 'energy': 'e'}, {'device': 'pv', 'power': 'p', 'energy': 'e'}]}
    w = World(cfg, {'roof': ['pv', 'pv2']}).put('pv', p=1, e=5).put('pv2', p=1, e=5)
    assert [r['dev'].id for r in eo.items(w, w, None, cfg, 0.0)] == ['pv', 'pv2']


def test_two_powers_of_one_inverter_are_two_sources():
    cfg = {'solar': [{'device': 'pv', 'power': 'p'}, {'device': 'pv', 'power': 'q'}]}
    w = World(cfg).put('pv', p=1000, q=500)
    assert w.now()['roles']['solar']['w'] == 1500 and eo.Reader(w, w).counted_twice(cfg) == {}


def test_the_total_of_an_installation_beside_its_inverters_is_refused():
    w = World({}, {'roof': ['site', 'pv']}).put('site', p=1).put('pv', p=1)
    real = w._dev
    w._dev = lambda did: SimpleNamespace(**{**vars(real(did)), 'role': {'site': 'site', 'pv': 'inverter'}.get(did, '')})
    got = eo.Reader(w, w).counted_twice({'solar': [{'device': 'site', 'power': 'p'}, {'device': 'pv', 'power': 'p'}]})
    assert 'total of its installation' in got['solar[1]']
