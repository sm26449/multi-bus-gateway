# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The point list (ADR-0074): one row per measurement, its source, its names outside, its quality."""
import csv
import io
from types import SimpleNamespace as NS

from multibus.commissioning import point_list
from multibus.core.config import SelectedRegister
from tests.devices.test_devices_api import make_app, needs_tc


def reg(name, address=1, **kw):
    kw.setdefault('influxdb_measurement', 'm')
    return SelectedRegister(address=address, name=name, label=kw.pop('label', ''), unit=kw.pop('unit', 'V'),
                            data_type='uint16', poll_group='normal', **kw)


def dev(**kw):
    return NS(**{'id': 'd', 'name': 'Meter', 'enabled': True, 'protocol': 'tcp', 'mqtt_enabled': True,
                 'influxdb_enabled': True, 'opcua_enabled': True, 'opcua_fields': [], **kw})


def rows(d, regs, store, **kw):
    return {p['name']: p for p in point_list.device_points(d, regs, store, now=1000.0, **kw)}


def test_quality_is_judged_by_the_points_own_rhythm():
    store = {1: {'name': 'fast', 'value': 1, 'ts': 930, 'interval': 5}, 2: {'name': 'slow', 'value': 2, 'ts': 700, 'interval': 300},
             3: {'name': 'undated', 'value': 3}, 4: {'name': 'zero', 'value': 0, 'ts': 999, 'interval': 5}}
    got = rows(dev(), [reg(n) for n in ('fast', 'slow', 'undated', 'zero', 'never')], store)
    assert {n: p['quality'] for n, p in got.items()} == {'fast': 'old', 'slow': 'good', 'undated': 'missing',
                                                         'zero': 'good', 'never': 'missing'}
    off = rows(dev(enabled=False), [reg('fast')], store)['fast']
    assert off['quality'] == 'off' and off['value'] is None and not off['opcua_node']
    assert point_list.counts(got.values()) == {'good': 2, 'verify': 0, 'held': 0, 'old': 1, 'missing': 2, 'off': 0}


def test_a_doubtful_value_is_never_good_and_a_large_counter_is():
    """FE-04: the preview's judgement holds for the value in the list too."""
    seen = {'swapped': ('V', 10653532160.0), 'tiny': ('A', 3e-30), 'hot': ('°C', 900), 'grid': ('Wh', 2.4e9), 'react': ('kvarh', 3.1e9),
            'moment': ('s', 1798102298), 'serial': ('', 2105123456), 'counter': ('Wh', 9e18), 'plain': ('V', 230.1)}
    got = rows(dev(), [reg(n, i, unit=u) for i, (n, (u, _v)) in enumerate(seen.items())],
               {i: {'name': n, 'value': v, 'ts': 999, 'interval': 5} for i, (n, (_u, v)) in enumerate(seen.items())})
    assert {n for n, p in got.items() if p['quality'] == 'verify'} == {'swapped', 'tiny', 'hot', 'counter'}
    assert all(p['verify'] is (p['quality'] == 'verify') for p in got.values())
    late = rows(dev(), [reg('v')], {1: {'name': 'v', 'value': 2e10, 'ts': 10, 'interval': 5}})['v']
    assert (late['quality'], late['verify']) == ('old', True)          # read apart from verify


def test_a_value_of_a_silent_device_is_held_however_recent():
    """FE-03: the slow group of a meter that was unplugged read good for minutes."""
    store = {1: {'name': 'v', 'value': 231, 'ts': 979, 'interval': 300}}
    for word in ('reconnecting', 'down', 'stale'):
        p = rows(dev(), [reg('v'), reg('never', 2)], store, state=word)
        assert (p['v']['quality'], p['v']['device_state'], p['v']['read_at']) == ('held', word, 979)
        assert p['never']['quality'] == 'missing'
    for word in ('ok', 'slow', 'partial', ''):
        p = rows(dev(), [reg('v')], store, state=word)['v']
        assert (p['quality'], p['device_state']) == ('good', '')
    assert rows(dev(enabled=False), [reg('v')], store, state='down')['v']['quality'] == 'off'


def test_a_name_is_said_only_where_it_goes_out():
    kw = dict(topic=lambda r: f'p/{r.name}', opcua=True, influx=lambda r: r.influxdb_measurement)
    one = rows(dev(opcua_fields=['b']), [reg('a'), reg('b', mqtt_enabled=False, influxdb_enabled=False)], {}, **kw)
    assert (one['a']['mqtt_topic'], one['a']['influx_measurement'], one['a']['opcua_node']) == ('p/a', 'm', '')
    assert (one['b']['mqtt_topic'], one['b']['influx_measurement'], one['b']['opcua_node']) == ('', '', 'Devices/d/b')
    assert rows(dev(mqtt_enabled=False), [reg('a')], {}, **kw)['a']['mqtt_topic'] == ''
    off = rows(dev(enabled=False), [reg('a')], {}, **kw)['a']
    assert not off['mqtt_topic'] and not off['influx_measurement'] and not off['opcua_node']


def test_sources_and_access():
    regs = [reg('h'), reg('i', 7, register_type='input'), reg('j', json_path='Body.x'), reg('t', topic='a/b', json_path='v'),
            reg('c'), reg('b', 0x100, can_id=0x351, start_bit=16)]
    got = rows(dev(protocol='http'), regs, {}, calculated=['c'], rule=lambda r: ('RW', NS(write_min=0, write_max=9)))
    assert [(got[n]['source'], got[n]['address']) for n in 'hijtcb'] == [
        ('holding', 1), ('input', 7), ('http', 'Body.x'), ('mqtt', 'a/b · v'), ('calculated', ''), ('can', '0x351 bit 16')]
    assert [got[n]['access'] for n in 'hijtcb'] == ['RW', 'R', 'R', 'R', 'R', 'R'] and got['h']['max'] == 9
    cmd = rows(dev(), [reg('h', scale_from='h_sf')], {}, rule=lambda r: ('command', NS(write_min=0, write_max=9)))['h']
    assert (cmd['access'], cmd['scale_from'], cmd['max']) == ('command', 'h_sf', 9)
    assert rows(dev(), [reg('h')], {}, rule=lambda r: ('R', NS(write_min=0, write_max=9)))['h']['max'] is None


def test_the_csv_runs_no_formula_and_keeps_numbers():
    pts = list(rows(dev(name='=1+1'), [reg('a', label='-5')], {1: {'name': 'a', 'value': -3.5, 'ts': 999}}).values())
    head, row = list(csv.reader(io.StringIO(point_list.as_csv(pts))))
    got = dict(zip(head, row))
    assert tuple(head) == point_list.COLUMNS and got['device_name'] == "'=1+1" and got['label'] == "'-5"
    assert got['value'] == '-3.5' and got['read_at'] == '1970-01-01T00:16:39+00:00'


@needs_tc
def test_the_api_lists_every_device_and_survives_a_broken_one(tmp_path, monkeypatch):
    cfg, client = make_app(tmp_path)
    all_ = client.get('/api/points').json()
    assert all_['points'] and not all_['failed'] and sum(all_['counts'].values()) == len(all_['points'])
    first = all_['points'][0]['device']
    assert {p['device'] for p in client.get('/api/points', params={'device': first}).json()['points']} == {first}
    assert client.get('/api/points', params={'device': 'nope'}).status_code == 404
    assert len(client.get('/api/points.csv').text.splitlines()) == len(all_['points']) + 1
    monkeypatch.setattr(cfg, 'unit_registers', lambda d: 1 / 0)
    broken = client.get('/api/points').json()
    assert broken['failed'] == [d.id for d in cfg.devices] and not broken['points']


@needs_tc
def test_the_api_says_a_reconnecting_device_at_once(tmp_path):
    import time
    cfg, client = make_app(tmp_path)
    registry, name = client.app.state.registry, client.get('/api/points').json()['points'][0]
    dead = NS(connected=False, data_health=lambda: {'status': 'ok'}, get_stats=dict)
    registry._pairs[:] = [(d, dead) for d in cfg.devices]
    registry.store_for(name['device'])[1] = {'name': name['name'], 'value': 5, 'ts': time.time() - 21, 'interval': 300}
    p = next(p for p in client.get('/api/points').json()['points'] if p['tag'] == name['tag'])
    assert (p['quality'], p['device_state']) == ('held', 'reconnecting')
    dead.connected = True
    assert next(p for p in client.get('/api/points').json()['points'] if p['tag'] == name['tag'])['quality'] == 'good'
