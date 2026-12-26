# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A full disk is said: by the save, on Status, in the event log and as an alarm; and what /health
says of the devices."""
import errno
import os
from types import SimpleNamespace

import pytest

from multibus.core import storage
from tests.devices.test_devices_api import make_app, needs_tc


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(storage, '_failed', {})


def _disk(monkeypatch, free, total=10 ** 10, flag=0):
    monkeypatch.setattr(storage.os, 'statvfs', lambda p: SimpleNamespace(
        f_bavail=free, f_blocks=total, f_frsize=1, f_flag=flag))


@pytest.mark.parametrize('free, total, flag, state, ok', [
    (10 ** 9, 10 ** 10, 0, 'ok', True),
    (90 * 10 ** 6, 10 ** 10, 0, 'low', True),
    (90 * 10 ** 6, 2 * 10 ** 8, 0, 'ok', True),            # a small card, half of it free
    (1000, 10 ** 10, 0, 'full', False),
    (10 ** 9, 10 ** 10, os.ST_RDONLY, 'readonly', False),
])
def test_the_state_of_the_disk(tmp_path, monkeypatch, free, total, flag, state, ok):
    _disk(monkeypatch, free, total, flag)
    got = storage.look(tmp_path)
    assert (got['state'], got['ok']) == (state, ok)
    assert bool(got['why']) == bool(got['text']) == (state != 'ok')
    assert list(tmp_path.iterdir()) == []                  # looking writes nothing


def test_near_the_limit_it_does_not_come_and_go(tmp_path, monkeypatch):
    said = []
    for free in (99, 101, 99, 110, 119, 130, 101):
        _disk(monkeypatch, free * 1024 * 1024)
        said.append(storage.look(tmp_path)['state'])
    assert said == ['low'] * 5 + ['ok'] * 2


def test_a_failed_write_is_remembered_until_one_works(tmp_path, monkeypatch):
    assert storage.note(OSError(errno.ENOSPC, 'full'), tmp_path).code == 'disk_full'
    works = [False]
    monkeypatch.setattr(storage, '_works', lambda d: works[0])
    assert storage.look(tmp_path)['state'] == 'full'       # a quota: statvfs still shows room
    works[0] = True
    assert storage.look(tmp_path)['state'] == 'ok'
    monkeypatch.undo()
    assert storage._works(tmp_path) and list(tmp_path.iterdir()) == []


def test_only_the_configuration_directory_counts_for_a_refused_permission(tmp_path):
    assert storage.code_of(PermissionError(errno.EACCES, 'no', '/dev/ttyUSB0'), tmp_path) == ''
    assert storage.code_of(PermissionError(errno.EACCES, 'no', str(tmp_path / 'config.yaml.tmp')), tmp_path) == 'disk_readonly'
    assert storage.code_of(ConnectionRefusedError(errno.ECONNREFUSED, 'x'), tmp_path) == ''
    try:
        raise RuntimeError('wrapped') from OSError(errno.ENOSPC, 'full')
    except RuntimeError as e:
        assert storage.code_of(e) == 'disk_full'


@needs_tc
@pytest.mark.parametrize('method, path, body', [
    ('post', '/api/config/mqtt', {'port': 1884}),
    ('post', '/api/config/influxdb', {'bucket': 'x'}),
    ('post', '/api/config/preview', {'max_requests': 5, 'listen_s': 5}),
])
def test_a_save_on_a_full_disk_answers_in_words(tmp_path, monkeypatch, method, path, body):
    cfg, client = make_app(tmp_path)

    def full():
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(cfg, 'save_yaml_config', full)
    r = getattr(client, method)(path, json=body)
    assert r.status_code == 507, r.text
    assert r.json()['detail']['why']['code'] == 'disk_full'
    assert 'the disk is full' in r.json()['detail']['errors'][0]


@needs_tc
def test_status_says_it(tmp_path, monkeypatch):
    _cfg, client = make_app(tmp_path)
    assert client.get('/api/status').json()['storage']['ok'] is True
    _disk(monkeypatch, 0)
    got = client.get('/api/status').json()['storage']
    assert got['ok'] is False and got['why']['code'] == 'disk_full'


def test_the_alarm_ends_by_itself_and_points_to_status():
    from multibus.outputs.alerting import alarms
    assert alarms._kind('config-storage', 'error', False, None) == 'repeat'
    assert alarms.about('config-storage') == {'type': 'status', 'id': 'gateway'}


def test_the_event_and_the_alarm_are_raised_once_each_way(tmp_path, monkeypatch):
    """The harvester itself, three looks: full, full, fine again."""
    from multibus.outputs.alerting import alert_harvest as H
    from multibus.outputs.alerting.alerts import AlertManager
    from tests.alerts.test_episode_harvester import Influx, Rounds, _harvester
    clock, fires = [1_000_000.0], []
    monkeypatch.setattr(H, '_wall', lambda: clock[0])
    looks = [{'ok': False, 'state': 'full', 'text': 'FULL'}] * 2 + [{'ok': True, 'state': 'ok', 'text': ''}]
    monkeypatch.setattr(H.storage, 'look', lambda d: looks.pop(0) if len(looks) > 1 else looks[0])
    am = AlertManager({'enabled': False}, None, None, scope=lambda: 'gw')
    am.fire = lambda *a, **k: fires.append(a[1])
    config = SimpleNamespace(devices=[], config_path=tmp_path / 'config.yaml',
                             mqtt=SimpleNamespace(enabled=False), influxdb=SimpleNamespace(enabled=False))
    h = _harvester(am, config, Influx(), Rounds(5, clock, lambda i: None))
    h.run()
    assert [e for e in h.log if e[1] == 'config'] == [
        ('error', 'config', 'FULL'), ('info', 'config', 'the configuration directory can be written again')]
    assert fires.count('config-storage') == 2
    am.stop()


# ── /health ──────────────────────────────────────────────────────────────────

class _Client:
    def __init__(self, status, connected=True):
        self.status, self.connected = status, connected

    def data_health(self, threshold=30):
        return {'status': self.status}

    def get_stats(self):
        return {'connected': self.connected}


@needs_tc
@pytest.mark.parametrize('words, status', [
    (['down'], 'down'), (['ok', 'down'], 'degraded'), (['stale'], 'down'), (['ok', 'ok'], 'ok'),
    (['idle'], 'ok'), ([], 'ok'), (['degraded', 'ok'], 'degraded')])
def test_health_says_what_the_devices_say(tmp_path, words, status):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    base = cfg.devices[0]
    import dataclasses
    devs = [(dataclasses.replace(base, id=f'd{i}', primary=False), _Client(w)) for i, w in enumerate(words)]
    app, _ = create_api(cfg, None, None, None, devices=devs)
    r = TestClient(app).get('/health')
    assert r.status_code == 200 and r.json()['status'] == status
    assert 'd0' not in r.text                              # counts only: it answers without a login
