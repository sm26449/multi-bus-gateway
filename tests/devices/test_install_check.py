# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0094: the installation check, against meters wired wrongly on purpose (their phasors, not made-up numbers)."""
import json
import re
import time
from pathlib import Path
import cmath
import math

import pytest

from multibus.commissioning import install_check as ic
from multibus.devices.energy_overview import tolerance

DEG = math.pi / 180
U = [cmath.rect(230, -120 * k * DEG) for k in range(3)]


def meter(loads=((2000, 0.95), (1500, 0.95), (1000, 0.95)), clamps=(0, 1, 2), turned=(), inputs=(0, 1, 2), gives=False, ct=1.0):
    """What a three-phase meter reads: ``loads`` (W, factor) of L1..L3, the clamp of each of its channels on which
    phase, which are turned round, and which phase each voltage input is on."""
    amps = []
    for k, (w, pf) in enumerate(loads):
        i = cmath.rect(abs(w) / 230 / pf, cmath.phase(U[k]) - math.acos(pf))
        amps.append(-i if gives or w < 0 else i)
    u = [U[k] for k in inputs]
    i = [amps[k] * (-1 if n in turned else 1) * ct for n, k in enumerate(clamps)]
    p = [(a * b.conjugate()).real for a, b in zip(u, i)]
    v = {'frequency': 50.01, 'power_active_total': sum(p)}
    for n, name in enumerate(ic.PHASES):
        v[f'voltage_{name}_n'], v[f'current_{name}'], v[f'power_active_{name}'] = abs(u[n]), abs(i[n]), p[n]
    for a, b in ic.LINES:
        v[f'voltage_{a}_{b}'] = abs(u[ic.PHASES.index(a)] - u[ic.PHASES.index(b)])
    return v


def codes(found, level=None):
    return {f['code'] for f in found if level is None or f['level'] == level}


def test_a_healthy_meter_is_all_ok():
    for v in (meter(), meter(gives=True), meter(loads=((5000, 1.0), (300, 0.8), (4000, 0.9)))):
        found = ic.live(v, True)
        assert codes(found) == {'voltages_fit', 'powers_fit', 'sum_fits'}, found
        assert codes(found, 'ok') == codes(found)


def test_two_clamps_changed_over():
    found = {f['code']: f for f in ic.live(meter(clamps=(1, 0, 2)), True)}
    assert found['low_factor']['level'] == 'look' and {'L1', 'L2'} >= set(found['low_factor']['phases'])
    assert 'powers_fit' not in found


def test_one_clamp_turned_round():
    found = {f['code']: f for f in ic.live(meter(turned=(1,)), True)}
    assert found['mixed_signs'] == {'code': 'mixed_signs', 'level': 'look', 'out': ['L2'], 'into': ['L1', 'L3']}


def test_an_inverter_with_phases_of_both_signs_is_not_a_clamp():
    assert 'mixed_signs' not in codes(ic.live(meter(turned=(1,)), False))


def test_two_voltage_inputs_on_one_phase():
    found = [f for f in ic.live(meter(inputs=(0, 0, 2)), True) if f['code'] == 'same_phase']
    assert [f['pair'] for f in found] == ['L1–L2'] and found[0]['level'] == 'wrong'


def test_a_phase_without_voltage():
    v = meter()
    v['voltage_l3_n'] = 3.0
    assert {'code': 'phase_missing', 'level': 'wrong', 'phase': 'L3', 'v': 3.0} in ic.live(v, True)


def test_a_current_of_the_wrong_scale():
    v = meter()
    for p in ic.PHASES:
        v[f'current_{p}'] /= 5                       # the transformer ratio is missing from the current only
    f = next(f for f in ic.live(v, True) if f['code'] == 'power_above_apparent')
    assert f['level'] == 'wrong' and f['phases'] == ['L1', 'L2', 'L3'] and f['w'] == 2000


def test_a_total_that_is_not_the_sum():
    v = meter()
    v['power_active_total'] *= 1.4
    assert 'sum_differs' in codes(ic.live(v, True), 'look')


@pytest.mark.parametrize('w', [0, 20, 60])
def test_an_idle_circuit_is_not_judged(w):
    found = ic.live(meter(loads=((w, 0.3), (w, 0.3), (w, 0.3)) if w else ((0, 1), (0, 1), (0, 1))), True)
    assert codes(found) <= {'voltages_fit'}


@pytest.mark.parametrize('u, code', [(230, None), (120, None), (277, None), (57.7, 'voltage_unusual'), (2300, 'voltage_unusual')])
def test_a_voltage_nobody_has(u, code):
    found = ic.voltages({'voltage_l1_n': u})
    assert (code in codes(found)) if code else codes(found) == {'voltages_fit'}


def test_values_are_brought_to_one_unit_and_old_ones_left_out():
    store = {'power_active_total': {'value': 3.2, 'unit': 'kW'}, 'voltage_l1_n': {'value': 231, 'unit': 'V'},
             'current_l1': {'value': 5, 'unit': 'A', 'old': True}, 'frequency': {'value': True, 'unit': 'Hz'}, 'current_l2': {'value': 5, 'unit': 'furlong'}}
    assert ic.values(store, lambda s, n: s.get(n), lambda e: not e.get('old')) == {'power_active_total': 3200.0, 'voltage_l1_n': 231.0}


# ── counters ──
def day(watts, scale_in=1.0, scale_out=1.0, turned=False, per_phase=0.0, n=288):
    """Power and counters of a day; ``per_phase`` W run both ways at once on two phases."""
    t0, i, o = 1.7e9, 5e6, 2e6
    p, ci, co = [], [(t0, i)], [(t0, o)]
    for k in range(n):
        w, t = watts(k), t0 + 300 * (k + 1)
        a, b = max(w, 0) + per_phase, max(-w, 0) + per_phase
        if turned:
            a, b = b, a
        i, o = i + a / 12 * scale_in, o + b / 12 * scale_out
        p.append((t, w)), ci.append((t, i)), co.append((t, o))
    return p, ci, co


def house(k):
    return 800 - 9000 * max(0.0, math.sin((k - 84) / 120 * math.pi)) * (84 <= k <= 204)


def test_counters_that_follow_the_power():
    for args in ({}, {'per_phase': 1500}):
        assert ic.counters(*day(house, **args))['code'] == 'counters_fit'


def test_counters_changed_over():
    f = ic.counters(*day(house, turned=True))
    assert f['code'] == 'counters_turned' and f['level'] == 'look' and f['counted'] == -f['power']


@pytest.mark.parametrize('k', [10, 1000, 0.001])
def test_counters_of_another_scale(k):
    f = ic.counters(*day(lambda _k: 900, scale_in=k, scale_out=k))
    assert (f['code'], f['level'], f['times']) == ('counters_scale', 'wrong', 10 if k == 10 else 1000)


def test_a_transformer_ratio_in_one_of_the_two():
    f = ic.counters(*day(lambda _k: 900, scale_in=40))
    assert f['code'] == 'counters_scale' and f['level'] == 'wrong' and f['ratio'] == 40.0


def test_a_counter_that_stands():
    assert ic.counters(*day(lambda _k: 900, scale_in=0))['code'] == 'counters_stand'


@pytest.mark.parametrize('case', ['short', 'nothing', 'even', 'back', 'one'])
def test_what_cannot_be_judged_is_not(case):
    p, i, o = day(house if case != 'even' else lambda k: 1000 if k % 2 else -1000)
    if case == 'short':
        p = p[:20]
    if case == 'nothing':
        p = [(t, 5.0) for t, _w in p]
    if case == 'back':
        i[100:] = [(t, v - 1e6) for t, v in i[100:]]
    if case == 'one':
        o = None
    assert ic.counters(p, i, o)['code'] == 'counters_wait'


def test_an_inverter_has_no_direction():
    p, made, _o = day(lambda k: 3000 if k > 100 else 200)
    for sign in (1, -1):
        assert ic.counters([(t, sign * w) for t, w in p], made, None, signed=False)['code'] == 'counters_fit'


def test_an_import_counter_alone_beside_an_export_judges_nothing():
    p, i, _o = day(lambda k: -1000)
    assert ic.counters(p, i, None)['code'] == 'counters_wait'


def test_a_gap_takes_nothing_from_one_side():
    """Four windows of a heavy load without power, the counters going on (they are read elsewhere)."""
    p, i, o = day(lambda k: 6000 if 100 <= k < 104 else 200)
    p = [x for k, x in enumerate(p) if not 100 <= k < 104]
    assert ic.counters(p, i, o)['code'] == 'counters_fit'


def test_a_counter_in_whole_kilowatt_hours():
    def whole(series):
        return [(t, v // 1000 * 1000) for t, v in series]
    p, i, o = day(lambda k: 60)                                         # 1.4 kWh in the day: one or two steps
    assert ic.counters(p, whole(i), o)['code'] == 'counters_wait'
    p, i, o = day(lambda k: 60, n=100)
    assert ic.counters(p, [(t, 5e6) for t, _v in i], o)['code'] == 'counters_wait'          # not one step yet
    p, i, o = day(lambda k: 2000)
    assert ic.counters(p, whole(i), o)['code'] == 'counters_fit'


@pytest.mark.parametrize('v,expected', [
    ({'l1': 231.0, 'l2': 0.2, 'l3': 0.1}, {'one_phase'}),                               # a three-phase meter on one phase
    ({'l1': 121.0, 'l2': 120.0, 'l1_l2': 241.0}, {'voltages_fit'}),                      # split phase
    ({'l1': 230.0, 'l2': 231.0, 'l3': 80.0}, {'voltage_unusual'}),                       # a loose neutral
    ({'l1': 401.0, 'l2': 400.0, 'l3': 399.0}, {'voltage_unusual'}),                      # line voltages under phase names
    ({'l1': 230.0, 'l2': 231.0, 'l3': 0.4}, {'phase_missing'}),
])
def test_networks_that_are_not_three_times_230(v, expected):
    assert codes(ic.voltages({f'voltage_{k}' if '_' in k else f'voltage_{k}_n': x for k, x in v.items()})) == expected


def test_a_load_that_starts_between_two_readings():
    v = {'voltage_l1_n': 230.0, 'current_l1': 2.0, 'power_active_l1': 2300.0}
    at = {'current_l1': 100.0, 'power_active_l1': 130.0, 'voltage_l1_n': 130.0}
    assert 'power_above_apparent' in codes(ic.powers(v, True)) and not ic.powers(v, True, at)
    assert 'power_above_apparent' in codes(ic.powers(v, True, dict(at, current_l1=128.0)))


def test_a_unit_as_it_is_written():
    now_ = {'l1': {'value': 5.0, 'unit': 'mW', 'mono': 7.0}, 'l2': {'value': 5.0, 'unit': 'MW', 'mono': 8.0}, 'l3': {'value': 5.0, 'unit': 'V'}}
    at = {}
    got = ic.values({}, lambda _s, n: now_.get(n[-2:]) if n.startswith('power_active_l') else None, lambda e: True, at)
    assert got == {'power_active_l1': 0.005, 'power_active_l2': 5e6} and at == {'power_active_l1': 7.0, 'power_active_l2': 8.0}


# ── the place ──
def now(solar=None, grid=None, battery=None):
    roles = {k: {'w': v, 'state': 'ok'} for k, v in (('solar', solar), ('grid', grid), ('battery', battery)) if v is not None}
    load = (solar or 0) + (grid or 0) - (battery or 0)
    roles['load'] = {'calculated': True, 'state': 'ok', 'w': load} if load >= 0 else {'calculated': True, 'state': 'disagree', 'w': None}
    return {'configured': True, 'unsaid': [], 'roles': roles}


def test_the_place():
    assert ic.place({'configured': False}, tolerance)[0]['code'] == 'place_unset'
    assert codes(ic.place(now(5000, -4000, 200), tolerance)) == {'load_fits'}
    # a grid meter whose import is negative, at night: the house takes 900 W, the battery is quiet
    assert ic.place(now(0, -900, 0), tolerance) == [{'code': 'load_negative', 'level': 'wrong', 'w': -900, 'would': ['grid']}]
    assert 'solar_negative' in codes(ic.place(now(-3000, 4000, 0), tolerance), 'wrong')
    assert ic.place({'configured': True, 'unsaid': ['battery'], 'roles': {}}, tolerance)[0] == {'code': 'place_unsaid', 'level': 'info', 'roles': ['battery']}


def test_at_rest_a_low_factor_says_nothing():
    """The grid point held at zero by a battery: 3 A of filters and supplies, no power (seen on a real one)."""
    v = {'voltage_l1_n': 241.0, 'voltage_l2_n': 240.0, 'voltage_l3_n': 240.0, 'current_l1': 2.5, 'current_l2': 1.4, 'current_l3': 3.5,
         'power_active_l1': 28.0, 'power_active_l2': 20.0, 'power_active_l3': 34.0, 'power_active_total': 82.0}
    assert codes(ic.live(v, True)) == {'voltages_fit'}


# ── the API ──
@pytest.fixture
def api(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None, connected=False, disconnect=lambda: None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    cfg.unit_registers = lambda dev, shared=False: [SimpleNamespace(name=n, unit=u) for n, u in UNITS.items()] if dev is cfg.devices[0] else []    # every source it has
    return TestClient(app), cfg, app


UNITS = {'voltage_l1_n': 'V', 'voltage_l2_n': 'V', 'voltage_l3_n': 'V', 'power_active_total': 'kW', 'energy_active_import': 'kWh', 'energy_active_export': 'kWh'}


def held(app, did, age=0.0, **values):
    store = app.state.registry.ensure_store(did)
    for n, (name, value) in enumerate(values.items(), 1):
        store[n] = {'name': name, 'value': value, 'unit': UNITS[name], 'interval': 5, 'mono': time.monotonic() - age, 'ts': time.time() - age}


def test_read_through_the_api(api):
    client, cfg, app = api
    did = cfg.devices[0].id
    got = client.get('/api/install-check').json()
    assert [(d['id'], d['state'], d['found'], d['counters']) for d in got['devices']] == [(did, 'silent', [], False)]     # what reads no AC circuit is not listed
    assert got['place'] == [{'code': 'place_unset', 'level': 'info'}]
    held(app, did, voltage_l1_n=230.0, voltage_l2_n=231.0, voltage_l3_n=0.4)
    d = client.get('/api/install-check').json()['devices'][0]
    assert d['state'] == 'read' and d['found'][0] == {'code': 'phase_missing', 'level': 'wrong', 'phase': 'L3', 'v': 0.4}
    held(app, did, age=3600, voltage_l1_n=230.0, voltage_l2_n=231.0, voltage_l3_n=0.4)
    assert client.get('/api/install-check').json()['devices'][0]['state'] == 'silent'           # an old value judges nothing


def test_one_device_that_cannot_be_read_does_not_hide_the_others(api):
    client, cfg, app = api
    held(app, cfg.devices[0].id, voltage_l1_n=230.0, voltage_l2_n=231.0, voltage_l3_n=229.0)
    whole = cfg.unit_registers

    def half(dev, shared=False):
        if dev is not cfg.devices[0]:
            raise ValueError('its file is broken')
        return whole(dev, shared)
    cfg.unit_registers = half
    states = {d['id']: d['state'] for d in client.get('/api/install-check').json()['devices']}
    assert states.pop(cfg.devices[0].id) == 'read' and set(states.values()) <= {'failed'}


def test_the_counters_through_the_api(api, monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from multibus.routes import install_check as route
    client, cfg, app = api
    did = cfg.devices[0].id
    url = '/api/install-check/counters?device='
    assert client.get(url + did).status_code == 503                      # InfluxDB is off
    assert client.get(url + 'nope').status_code == 404
    asked, answer, ranges = [], {}, set()
    monkeypatch.setattr(route, 'device_kind', lambda dev, tpl: (kind[0], ''))
    kind = ['meter']
    power, into, out_ = day(lambda k: 2000 if k % 3 else -500)

    def query_history(name, **kw):
        asked.append((name, kw['fn'], kw['every']))
        ranges.add((kw['start'], kw['stop']))
        if name in answer:
            return answer[name]
        rows, unit = {'power_active_total': (power, 1000), 'energy_active_import': (into, 1000), 'energy_active_export': (out_, 1000)}[name]
        return {'series': [{'t': datetime.fromtimestamp(t, timezone.utc).isoformat().replace('+00:00', 'Z'), 'v': v / unit} for t, v in rows]}
    monkeypatch.setattr(route, 'history_db', lambda ctx: SimpleNamespace(query_history=query_history))
    got = client.get(url + did).json()
    assert got['code'] == 'counters_fit' and got['level'] == 'ok', got
    assert asked == [('power_active_total', 'mean', '5m'), ('energy_active_import', 'last', '5m'), ('energy_active_export', 'last', '5m')]
    (start, stop), = ranges                                             # the same whole windows for each
    assert start.endswith(('0:00Z', '5:00Z')) and stop.endswith(('0:00Z', '5:00Z')) and start[11:] == stop[11:]
    # its power said on the dashboard to be positive when it exports: then these counters are the ones turned
    monkeypatch.setattr(cfg, 'energy_overview', {'grid': {'device': did, 'power': 'power_active_total', 'positive_is': 'export', 'energy_in': 'energy_active_import'}}, raising=False)
    assert client.get(url + did).json()['code'] == 'counters_turned'
    monkeypatch.setattr(cfg, 'energy_overview', {}, raising=False)
    kind[0] = 'inverter'                                                # import and export of a hybrid are the grid's, its power is its own
    assert client.get(url + did).status_code == 422
    kind[0] = 'meter'
    answer['power_active_total'] = {'series': []}
    asked.clear()
    assert client.get(url + did).json()['code'] == 'counters_wait' and len(asked) == 1       # nothing to hold them against: not asked for
    answer['power_active_total'] = {'error': 'timeout'}
    assert client.get(url + did).status_code >= 400
    cfg.unit_registers = lambda dev, shared=False: [SimpleNamespace(name='power_active_total', unit='W')]
    assert client.get(url + did).status_code == 422


# ── the words ──
def test_every_finding_has_its_words_in_the_page():
    ui = Path(ic.__file__).parents[2] / 'ui'
    said = set(re.findall(r"_said\('(\w+)'", Path(ic.__file__).read_text()))
    js = (ui / 'js' / 'app-install-check.js').read_text()
    words = set(re.findall(r'^            (\w+): \(\) =>', js, re.M))
    assert said | {'counters_failed'} == words
    en, ro = (json.loads((ui / 'languages' / f'{x}.json').read_text()) for x in ('en', 'ro'))
    keys = {k for k in en if k.startswith('icheck.')}
    assert len(keys) > 70 and keys == {k for k in ro if k.startswith('icheck.')}
    for k in keys:
        assert set(re.findall(r'\{\w+\}', en[k])) == set(re.findall(r'\{\w+\}', ro[k])), k


def test_a_voltage_of_another_moment_is_not_compared():
    v = meter()
    ages = {n: 100.0 for n in v}
    ages.update({n: 70.0 for n in v if n.startswith('voltage')})
    v['voltage_l1_n'] = 120.0
    assert 'power_above_apparent' not in codes(ic.live(v, True, ages))


def test_a_split_phase_supply_has_no_third_phase():
    v = {'voltage_l1_n': 120.0, 'voltage_l2_n': 120.5, 'voltage_l3_n': 0.0, 'voltage_l1_l2': 240.4}
    assert not codes(ic.voltages(v), 'wrong')


def test_a_counter_that_is_expected_and_says_nothing_is_not_judged():
    power, into, _out = day(house)
    assert ic.counters(power, into, [])['code'] == 'counters_wait'
