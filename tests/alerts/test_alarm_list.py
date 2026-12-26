# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The alarm list (ADR-0073): raised, over, seen — and what leaves it when."""
import json

import pytest

from multibus.outputs.alerting.alarms import QUIET_S, AlarmList, about
from multibus.outputs.alerting.alerts import AlertManager
from tests.devices.test_devices_api import make_app, needs_tc


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def made(tmp_path):
    c = Clock()
    return AlarmList(tmp_path / 'alarms.json', clock=c, mono=c), c, tmp_path / 'alarms.json'


def down(a, sev='error', **kw):
    a.note(sev, 'dev:m', 'Meter', 'Meter is down', transition=True, episode='dev:m', context={'device_id': 'm'}, **kw)


def up(a):
    a.note('info', 'dev:m', 'Meter', 'Meter recovered', transition=True, episode='dev:m', resolves=True)


def test_it_leaves_only_when_it_is_over_and_seen(made):
    a, c, _p = made
    down(a)
    assert a.counts() == {'active': 1, 'unacknowledged': 1, 'worst': 'error'}
    up(a)
    assert a.counts() == {'active': 0, 'unacknowledged': 1, 'worst': 'error'} and not a.view()['history']
    one = a.view()['alarms'][0]
    assert a.acknowledge([one['id'], 'nobody'], 'ana', 'saw it') == [one['id']]
    got = a.view()
    assert not got['alarms'] and got['history'][0]['ack'] == {'ts': 1000.0, 'by': 'ana', 'note': 'saw it'}
    assert got['counts'] == {'active': 0, 'unacknowledged': 0, 'worst': None}


def test_seen_first_and_over_later(made):
    a, c, _p = made
    down(a)
    a.acknowledge([a.view()['alarms'][0]['id']], 'ana')
    assert a.counts()['active'] == 1 and a.counts()['unacknowledged'] == 0
    assert a.acknowledge([a.view()['alarms'][0]['id']], 'bob') == []          # who saw it first stays
    up(a)
    assert not a.view()['alarms'] and a.view()['history'][0]['cleared_by'] == 'Meter recovered'


def test_again_and_worse_ask_again(made):
    a, c, _p = made
    a.note('warn', 'thr:m:1', 'Meter', 'high', transition=True)
    a.acknowledge([a.view()['alarms'][0]['id']], 'ana')
    a.note('error', 'thr:m:1', 'Meter', 'very high', transition=True)
    assert a.counts() == {'active': 1, 'unacknowledged': 1, 'worst': 'error'}
    a.note('info', 'thr:m:1', 'Meter', 'back', transition=True)
    a.note('warn', 'thr:m:1', 'Meter', 'high', transition=True)
    one, = a.view()['alarms']
    assert one['count'] == 2 and one['cleared'] is None and one['ack'] is None


def test_a_repeated_one_is_over_when_it_stops(made):
    a, c, _p = made
    a.note('warn', 'lat:m', 'Meter', 'slow')
    a.acknowledge([a.view()['alarms'][0]['id']], 'ana')
    for _ in range(30):
        c.t += 5
        a.note('warn', 'lat:m', 'Meter', 'slow')
        a.sweep()
    assert a.counts() == {'active': 1, 'unacknowledged': 0, 'worst': 'warn'}   # seen, and not asked again
    c.t += QUIET_S
    a.sweep()
    assert not a.view()['alarms'] and len(a.view()['history']) == 1


def test_a_one_time_event_only_waits_to_be_seen(made):
    a, c, _p = made
    a.note('warning', 'role', 'gateway', 'this gateway took over', transition=True)
    assert a.counts() == {'active': 0, 'unacknowledged': 1, 'worst': 'warn'} and a.view()['alarms'][0]['event']


def test_what_nobody_will_clear(made):
    a, c, _p = made
    down(a)
    a.note('warn', 'thr:m:1', 'Meter', 'high', transition=True)
    a.sweep(probe=lambda e: ('good', 'reads'), held=lambda e: True, edges={'thr:m:1': 'warning_high'})
    assert a.counts()['active'] == 2                     # its tracker will say so itself
    a.sweep(probe=lambda e: 1 / 0, edges={'thr:m:1': 'warning_high'})
    assert a.counts()['active'] == 2                     # not known is not over
    dropped = []
    a.sweep(probe=lambda e: ('gone', 'removed'), edges={}, forget=dropped.append)
    assert [e['key'] for e in dropped] == ['dev:m']      # its tracker may raise it again
    assert a.counts()['active'] == 0 and {e['cleared_by'] for e in a.view()['alarms']} == {'removed', 'no longer watched'}


def test_it_survives_a_restart(made):
    a, c, path = made
    down(a)
    a.note('warn', 'thr:m:1', 'Meter', 'high', transition=True)
    a.note('info', 'x', 'y', 'nothing was open')
    assert not path.exists()                             # noted, not written: that is the harvester's turn
    a.flush()
    b = AlarmList(path, clock=c, mono=c)
    assert b.counts() == {'active': 2, 'unacknowledged': 2, 'worst': 'error'}
    assert (path.stat().st_mode & 0o777) == 0o600
    path.write_text('{broken')
    assert AlarmList(path).view()['alarms'] == []
    path.write_text(json.dumps([1]))
    assert AlarmList(path).view()['alarms'] == []


def test_it_is_bounded_and_the_ones_that_are_over_go_first(made, monkeypatch):
    from multibus.outputs.alerting import alarms
    monkeypatch.setattr(alarms, 'MAX_ACTIVE', 3)
    a, c, _p = made
    down(a)
    for i in range(6):
        c.t += 1
        a.note('warn', f'svc:{i}', 's', 'm', transition=True)
    assert len(a.view()['alarms']) == 3 and a.counts()['active'] == 1


def test_a_full_disk_does_not_stop_an_alert(made, monkeypatch, caplog):
    from multibus.outputs.alerting import alarms
    a, c, _p = made
    monkeypatch.setattr(alarms.os, 'open', lambda *_a: (_ for _ in ()).throw(OSError(28, 'no space')))
    down(a)
    a.flush()
    up(a)
    a.flush()
    assert a.counts()['unacknowledged'] == 1 and caplog.text.count('cannot be written') == 1


def test_the_manager_notes_also_what_no_channel_sends():
    m = AlertManager({'enabled': False})
    m.fire('error', 'config', 'Config', 'not loaded')
    m.fire('error', 'config', 'Config', 'not loaded')
    assert m.recent() == [] and m.alarms.view()['alarms'][0]['count'] == 1


def test_what_is_said_once_stays_until_it_is_seen_or_taken_back(made):
    a, c, _p = made
    a.note('error', 'rule:ov:u1', 'rules', 'cannot apply')
    a.note('error', 'lease:m:5', 'lease', 'given up', transition=True)
    c.t += 10 * QUIET_S
    a.sweep(edges={})
    assert a.counts()['active'] == 2                      # nobody said that it is over
    a.over('rule:ov:u1', 'a command went through')
    a.over('rule:ov:u1', 'twice')
    by = {e['key']: e for e in a.view()['alarms']}
    assert by['rule:ov:u1']['cleared_by'] == 'a command went through' and by['lease:m:5']['cleared'] is None
    a.acknowledge([e['id'] for e in by.values()], 'ana')
    assert not a.view()['alarms'] and len(a.view()['history']) == 2


def test_after_a_restart_each_kind_finds_its_end(made):
    a, c, path = made
    a.note('error', 'rules:stalled', 'rules', 'stalled', episode='rules:stalled')
    for k in ('thr:m:1', 'thr:m:2', 'thr:m:3', 'lease:m:5'):
        a.note('warn', k, 'Meter', 'high', transition=True)
    a.flush()
    b = AlarmList(path, clock=c, mono=c)

    def active():
        return {e['key'] for e in b.view()['alarms'] if not e['cleared']}
    assert active() == {'rules:stalled', 'thr:m:1', 'thr:m:2', 'thr:m:3'}     # leases died with the process
    b.sweep(probe=lambda e: ('good', 'runs'), held=lambda e: None, edges={'thr:m:1': 'normal', 'thr:m:2': 'danger_high'})
    assert active() == {'thr:m:2', 'thr:m:3'}             # not judged yet is not over
    c.t += 601
    b.sweep(edges={'thr:m:2': 'danger_high'})
    assert active() == {'thr:m:2'}
    b.note('error', 'rules:stalled', 'rules', 'stalled', episode='rules:stalled')
    b.sweep(probe=lambda e: ('good', 'runs'), held=lambda e: None, edges={'thr:m:2': 'danger_high'})
    assert 'rules:stalled' in active()                    # this run raised it: this run ends it


def test_an_acknowledge_covers_only_what_was_on_the_screen(made):
    a, c, _p = made
    a.note('warn', 'thr:m:1', 'Meter', 'high', transition=True)
    a.note('warn', 'thr:m:2', 'Meter', 'high', transition=True)
    seen = a.view()
    a.note('error', 'thr:m:1', 'Meter', 'very high', transition=True)
    done = a.acknowledge([e['id'] for e in seen['alarms']], 'ana', rev=seen['rev'])
    assert len(done) == 1 and {e['key']: bool(e['ack']) for e in a.view()['alarms']} == {'thr:m:1': False, 'thr:m:2': True}
    assert len(a.acknowledge([e['id'] for e in seen['alarms']], 'ana', rev=a.view()['rev'])) == 1


def test_a_full_list_still_takes_the_newest(made, monkeypatch):
    from multibus.outputs.alerting import alarms
    monkeypatch.setattr(alarms, 'MAX_ACTIVE', 2)
    a, c, _p = made
    for i in range(4):
        c.t += 1
        a.note('error', f'dev:{i}', 'm', f'down {i}', transition=True, episode=f'dev:{i}')
    assert {e['message'] for e in a.view()['alarms']} == {'down 2', 'down 3'}


@needs_tc
@pytest.mark.parametrize("key, device, want", [
    ('dev:m', None, ('device', 'm')), ('thr:m:1', None, ('device', 'm')), ('pq_m', None, ('device', 'm')),
    ('whatever', 'm', ('device', 'm')), ('rule:r1', None, ('rule', 'r1')), ('rule-fail:r1:x', 'm', ('rule', 'r1')),
    ('sequence:s1', None, ('sequence', 's1')), ('vmeter:v1', None, ('virtual_meter', 'v1')),
    ('mqtt', None, ('settings', 'mqtt')), ('influx-auth', None, ('settings', 'influxdb')),
    ('config', None, ('status', 'gateway')), ('test', None, None),
])
def test_an_alarm_names_what_it_is_about(key, device, want):
    assert about(key, device) == (want and {'type': want[0], 'id': want[1]})


def test_the_page_gets_what_each_one_is_about(made):
    a, _c, _p = made
    down(a)
    assert a.view()['alarms'][0]['about'] == {'type': 'device', 'id': 'm'}


def test_the_api(tmp_path):
    _cfg, client = make_app(tmp_path)
    client.app.state.alert_mgr.fire('error', 'dev:m', 'Meter', 'down', transition=True, episode='dev:m')
    got = client.get('/api/alarms').json()
    assert got['counts'] == client.get('/api/status').json()['alarms'] == {'active': 1, 'unacknowledged': 1, 'worst': 'error'}
    for bad in ({}, {'ids': []}, {'ids': [1]}, {'ids': ['x'], 'note': 'n' * 301}, {'ids': ['x'], 'note': 3}, {'ids': ['x'], 'rev': 'new'}, {'ids': ['x'], 'rev': True}):
        assert client.post('/api/alarms/ack', json=bad).status_code == 422
    one = got['alarms'][0]['id']
    assert client.post('/api/alarms/ack', json={'ids': [one]}).json()['acknowledged'] == [one]
    assert client.post('/api/alarms/ack', json={'ids': [one]}).json()['acknowledged'] == []
    from fastapi.testclient import TestClient
    scraper = TestClient(client.app, client=('127.0.0.1', 50000))        # /metrics answers only there by default
    assert 'gateway_alarms_unacknowledged 0' in scraper.get('/metrics').text
