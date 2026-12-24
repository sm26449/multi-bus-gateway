# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""A device that goes away is first returned to safe (ADR-0062, CX-FLOW-01).

A write lease is the promise that a value set on a device ends: removing the
device, a component, an installation or one of its units used to drop the
promise and leave the value there for ever."""
import threading
import time
from types import SimpleNamespace

import pytest

from multibus.control.command_dispatch import CommandDispatcher, Job
from multibus.control.write_lease import WriteLeaseManager
from tests.devices.test_devices_api import create_api, needs_tc

SECONDARY = """
devices:
  - id: inv-a
    name: Inverter A
    enabled: true
    template: carlo_gavazzi_em24
    connection: {protocol: tcp, host: 192.0.2.9, port: 1502, unit_id: 2}
    mqtt: {topic_prefix: meters/inv-a}
    influxdb: {bucket: inv-a}
"""

ENDPOINT = """
endpoints:
  - id: plant
    name: Plant
    enabled: true
    template: carlo_gavazzi_em24
    connection: {protocol: tcp, host: 192.0.2.20, port: 502}
    units: [1, 2]
"""


class Client:
    """A driver that only writes down what happens to it."""

    def __init__(self, log):
        self.log, self.connected, self.registers, self.poll_groups = log, True, [], {}

    def disconnect(self):
        self.log.append('disconnect')
        self.connected = False

    def connect(self):
        self.connected = True
        return True

    def start_polling(self):
        self.log.append('poll')

    def data_health(self):
        return {'status': 'ok', 'last_success_ts': None}

    def get_stats(self):
        return {}


def _app(tmp_path, monkeypatch, extra):
    from fastapi.testclient import TestClient
    import multibus.devices.device_runtime as dr
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path, extra_yaml=extra)
    log = []
    monkeypatch.setattr(dr, 'build_device_client', lambda *a, **k: Client(log))
    app, _ = create_api(cfg, None, None, None, devices=[
        (d, None if d.primary else Client(log)) for d in cfg.devices])
    alerts = []
    monkeypatch.setattr(app.state.alert_mgr, 'fire',
                        lambda sev, key, src, msg, **k: alerts.append((sev, key, msg)))
    return SimpleNamespace(cfg=cfg, app=app, log=log, alerts=alerts, leases=app.state.lease_mgr,
                           http=TestClient(app, raise_server_exceptions=False))


def _arm(g, dev, address=100, fail=None, outcome='success', ttl_ms=600_000):
    def revert(is_current):
        if not is_current():
            return 'skipped'
        if fail:
            raise RuntimeError(fail)
        g.log.append(f'safe:{dev}:{address}')
        return outcome
    g.leases.arm(dev, 'holding', address, ttl_ms, revert,
                 meta={'device': dev, 'register_type': 'holding', 'address': address, 'data_type': 'uint16',
                       'scale': 1.0, 'safe_value': 100, 'lease_ms': ttl_ms})


# ── a device ─────────────────────────────────────────────────────────────────

@needs_tc
def test_delete_returns_the_device_to_safe_before_it_disconnects(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a')
    r = g.http.delete('/api/devices/inv-a')
    assert r.status_code == 200, r.text
    assert g.log == ['safe:inv-a:100', 'disconnect']
    assert g.leases.snapshot() == [] and g.leases.load_persisted() == []


@needs_tc
@pytest.mark.parametrize('kw', [{'fail': 'no answer'}, {'outcome': 'mismatch'}])
def test_delete_is_refused_while_the_safe_value_is_not_confirmed(tmp_path, monkeypatch, kw):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a', **kw)
    r = g.http.delete('/api/devices/inv-a')
    assert r.status_code == 409, r.text
    det = r.json()['detail']
    assert det['errors'] and [(x['device'], x['address'], x['safe_value']) for x in det['leases']] == [('inv-a', 100, 100)]
    assert 'disconnect' not in g.log and g.cfg.get_device('inv-a') is not None
    assert [m['address'] for m in g.leases.load_persisted()] == [100]      # the promise stands
    assert g.app.state.registry.closing == set()                            # and it can be written again


@needs_tc
def test_force_deletes_anyway_and_says_what_was_left(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a', fail='no answer')
    r = g.http.delete('/api/devices/inv-a?force=true')
    assert r.status_code == 200, r.text
    assert [x['address'] for x in r.json()['leases_dropped']] == [100]
    assert g.cfg.get_device('inv-a') is None and g.leases.snapshot() == []
    assert any(sev == 'error' and 'inv-a' in msg and '100' in msg for sev, _k, msg in g.alerts)


@needs_tc
def test_a_dry_run_lists_the_leases_and_writes_nothing(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a')
    r = g.http.delete('/api/devices/inv-a?dry_run=true').json()
    assert r['status'] == 'valid' and [x['address'] for x in r['leases']] == [100]
    assert g.log == [] and len(g.leases.snapshot()) == 1


@needs_tc
def test_disabling_or_moving_a_device_returns_it_to_safe_first(tmp_path, monkeypatch):
    """The revert finds the device's client when it fires: a disabled device has
    none, and one moved to another address would write to other hardware."""
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a')
    assert g.http.put('/api/devices/inv-a', json={'enabled': False}).status_code == 200
    assert g.log[0] == 'safe:inv-a:100' and g.leases.snapshot() == []

    (tmp_path / 'b').mkdir()
    g = _app(tmp_path / 'b', monkeypatch, SECONDARY)
    _arm(g, 'inv-a', fail='no answer')
    r = g.http.put('/api/devices/inv-a', json={'connection': {'protocol': 'tcp', 'host': '192.0.2.77', 'port': 1502,
                                                             'unit_id': 2}})
    assert r.status_code == 409 and r.json()['detail']['leases'], r.text
    assert g.cfg.get_device('inv-a').connection.host == '192.0.2.9' and 'disconnect' not in g.log
    tag = g.http.get('/api/devices/inv-a').headers['etag']
    body = {'sections': {'polling': {'enabled': False}}}
    assert g.http.patch('/api/devices/inv-a', json=body, headers={'If-Match': tag}).status_code == 409
    r = g.http.patch('/api/devices/inv-a?force=true', json=body, headers={'If-Match': tag})
    assert r.status_code == 200 and g.cfg.get_device('inv-a').enabled is False, r.text


@needs_tc
def test_an_edit_that_keeps_the_wire_keeps_the_lease(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a')
    r = g.http.put('/api/devices/inv-a', json={'connection': {'protocol': 'tcp', 'host': '192.0.2.9', 'port': 1502,
                                                             'unit_id': 2, 'timeout': 7}})
    assert r.status_code == 200, r.text
    assert len(g.leases.snapshot()) == 1 and not any(x.startswith('safe') for x in g.log)


# ── an installation ──────────────────────────────────────────────────────────

@needs_tc
def test_deleting_an_installation_is_all_or_nothing(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, ENDPOINT)
    a, b = sorted(d.id for d in g.cfg.endpoint_devices('plant'))
    _arm(g, a)
    _arm(g, b, fail='no answer')
    r = g.http.delete('/api/endpoints/plant')
    assert r.status_code == 409, r.text
    assert [x['device'] for x in r.json()['detail']['leases']] == [b]
    assert 'disconnect' not in g.log and len(g.cfg.endpoint_devices('plant')) == 2
    assert g.http.delete('/api/endpoints/plant?force=true').status_code == 200
    assert g.leases.snapshot() == []


@needs_tc
def test_an_installation_edit_reverts_a_unit_that_goes_and_keeps_a_restarted_ones_lease(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, ENDPOINT)
    a, b = sorted(d.id for d in g.cfg.endpoint_devices('plant'))
    _arm(g, a)
    _arm(g, b)
    raw = g.http.get('/api/endpoints/plant').json()
    body = {'id': 'plant', 'name': 'Plant', 'enabled': True, 'template': raw['template'], 'units': [1],
            'connection': {'protocol': 'tcp', 'host': '192.0.2.20', 'port': 502, 'timeout': 9}}
    r = g.http.put('/api/endpoints/plant', json=body)
    assert r.status_code == 200, r.text
    assert f'safe:{b}:100' in g.log and f'safe:{a}:100' not in g.log
    assert [x['device'] for x in g.leases.snapshot()] == [a]              # restarted, same wire: the promise goes on


@needs_tc
def test_a_template_refresh_keeps_the_units_leases(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, ENDPOINT)
    a = sorted(d.id for d in g.cfg.endpoint_devices('plant'))[0]
    _arm(g, a)
    assert g.http.post('/api/endpoints/plant/refresh-from-template').status_code == 200
    assert [x['device'] for x in g.leases.snapshot()] == [a]


# ── a configuration that no longer has the device ────────────────────────────

@needs_tc
@pytest.mark.parametrize('fail', [None, 'no answer'])
def test_an_import_that_removes_a_device_returns_it_to_safe_or_says_so(tmp_path, monkeypatch, fail):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    _arm(g, 'inv-a', fail=fail)
    import yaml
    p = g.cfg.config_path
    raw = yaml.safe_load(p.read_text())
    raw['devices'] = [d for d in raw.get('devices') or [] if d.get('id') != 'inv-a']
    p.write_text(yaml.safe_dump(raw))
    g.app.state.ctx.reload_from_disk(apply=True)
    assert g.cfg.get_device('inv-a') is None and g.leases.snapshot() == []
    if fail:
        assert any(sev == 'error' and 'inv-a' in msg for sev, _k, msg in g.alerts)
    else:
        assert g.log.index('safe:inv-a:100') < g.log.index('disconnect')


# ── the lease manager's release ──────────────────────────────────────────────

def test_release_is_not_fooled_by_a_sweep_that_failed_meanwhile():
    """Design review 1: the sweeper's own failed attempt moved the expiry ahead,
    release()'s revert then read "not current", and the lease was dropped as done."""
    m = WriteLeaseManager(tick_s=0.01)
    gate, calls = threading.Event(), []

    def revert(is_current):
        first = not calls
        calls.append(1)
        if first:
            gate.wait(5)
            raise RuntimeError('no answer')
        if not is_current():
            return 'skipped'
        raise RuntimeError('no answer')
    m.arm('d', 'holding', 1, 1, revert)
    time.sleep(0.01)
    threading.Thread(target=m._sweep, daemon=True).start()
    while not calls:
        time.sleep(0.005)
    threading.Timer(0.2, gate.set).start()
    left = m.release({'d'}, timeout_s=3)
    assert [x['address'] for x in left] == [1] and len(m.snapshot()) == 1


def test_release_counts_what_the_sweeper_wrote_and_leaves_other_devices_alone():
    m = WriteLeaseManager(tick_s=0.01)
    wrote = []
    m.arm('d', 'holding', 1, 600_000, lambda ok: wrote.append('d') if ok() else None)
    m.arm('e', 'holding', 1, 600_000, lambda ok: wrote.append('e') if ok() else None)
    assert m.release({'d'}, timeout_s=2) == [] and wrote == ['d']
    assert [x['device'] for x in m.snapshot()] == ['e'] and m.snapshot()[0]['remaining_s'] > 500


def test_one_dead_device_does_not_spend_the_others_time():
    m = WriteLeaseManager()
    wrote = []
    m.arm('dead', 'holding', 1, 600_000, lambda ok: time.sleep(5))
    m.arm('live', 'holding', 1, 600_000, lambda ok: wrote.append('live') if ok() else None)
    t0 = time.monotonic()
    left = m.release({'dead', 'live'}, timeout_s=0.5)
    assert wrote == ['live'] and [x['device'] for x in left] == ['dead'] and time.monotonic() - t0 < 3


# ── nothing new slips in ─────────────────────────────────────────────────────

def _job(dev, run, kind='command'):
    return Job(lane='bus', device=dev, channel='c', command='x', params={}, run=run, kind=kind)


def test_quiesce_waits_for_the_running_write_and_cancels_the_waiting_one():
    d = CommandDispatcher()
    go, on, done = threading.Event(), threading.Event(), []

    def slow(_j):
        on.set()
        go.wait(5)
        done.append('ran')
        return 200, {'status': 'success'}
    d.submit(_job('d', slow))
    assert on.wait(5)                     # it runs: before that it is one more that waits
    waiting = d.submit(_job('d', lambda j: (200, {'status': 'success'})))
    revert = d.submit(_job('d', lambda j: (200, {'status': 'success'}), kind='revert'))
    threading.Timer(0.2, go.set).start()
    assert d.quiesce({'d'}, 5) is True and done == ['ran']
    assert waiting.result[1]['status'] == 'cancelled'
    assert revert.wait(5)[1]['status'] == 'success'                         # a safe value is never cancelled
    hold = threading.Event()
    held = d.submit(_job('d', lambda j: (hold.wait(5), (200, {'status': 'success'}))[1]))
    while held.started is None:
        time.sleep(0.005)
    assert d.quiesce({'d'}, 0.2) is False
    hold.set()


@needs_tc
def test_a_lease_armed_by_a_write_that_was_running_is_reverted_too(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, SECONDARY)
    go = threading.Event()

    def run(_j):
        go.wait(5)
        _arm(g, 'inv-a')
        return 200, {'status': 'success'}
    g.app.state.command_dispatch.submit(_job('inv-a', run))
    threading.Timer(0.3, go.set).start()
    assert g.http.delete('/api/devices/inv-a').status_code == 200
    assert g.log == ['safe:inv-a:100', 'disconnect'] and g.leases.snapshot() == []


@needs_tc
def test_a_rule_that_keeps_trying_a_dead_device_does_not_hold_its_removal(tmp_path, monkeypatch):
    """Review S4: a rule's write arms no lease; waiting for it only refused the change."""
    g = _app(tmp_path, monkeypatch, SECONDARY)
    go, started = threading.Event(), threading.Event()

    def run(_j):
        started.set()
        go.wait(20)
        return 502, {'status': 'error'}
    job = _job('inv-a', run)
    job.ctx['via'] = 'rule:ov'
    g.app.state.command_dispatch.submit(job)
    assert started.wait(5)
    t0 = time.monotonic()
    r = g.http.delete('/api/devices/inv-a')
    go.set()
    assert r.status_code == 200, r.text
    assert time.monotonic() - t0 < 4


def test_a_mismatch_the_sweeper_saw_is_no_confirmation_while_someone_waits():
    """Review M1: the sweeper's own revert, already running, answered with another value."""
    m = WriteLeaseManager(tick_s=0.01)
    gate, calls = threading.Event(), []

    def revert(is_current):
        calls.append(1)
        gate.wait(5)
        return 'mismatch'
    m.arm('d', 'holding', 1, 1, revert)
    time.sleep(0.01)
    threading.Thread(target=m._sweep, daemon=True).start()
    while not calls:
        time.sleep(0.005)
    threading.Timer(0.2, gate.set).start()
    left = m.release({'d'}, timeout_s=3)
    assert [x['address'] for x in left] == [1] and 'another value' in left[0]['reason']
    assert m._returning == {}


@needs_tc
def test_a_write_that_outlives_a_forced_move_arms_nothing_for_the_new_wire(tmp_path, monkeypatch):
    """Review M3: its revert would write the safe value to other hardware."""
    g = _app(tmp_path, monkeypatch, SECONDARY)
    monkeypatch.setattr(g.app.state.ctx.safe_return, 'BUDGET_S', 0.4)
    old = g.cfg.get_device('inv-a')
    go = threading.Event()

    def run(_j):
        go.wait(20)
        return 200, {'status': 'success'}
    g.app.state.command_dispatch.submit(_job('inv-a', run))
    with g.app.state.ctx.safe_return.leaving(['inv-a'], 'moving', force=True):
        _arm(g, 'inv-a')                                   # the write ends while the change is made
    go.set()
    assert g.leases.snapshot() == []
    registry = g.app.state.ctx.registry
    assert registry.still_as(old) is True
    body = {'id': 'inv-a', 'name': 'Inverter A', 'enabled': True, 'template': 'carlo_gavazzi_em24',
            'connection': {'protocol': 'tcp', 'host': '192.0.2.10', 'port': 1502, 'unit_id': 2}}
    assert g.http.put('/api/devices/inv-a', json=body).status_code == 200
    assert registry.still_as(old) is False
    now = g.cfg.get_device('inv-a')
    from dataclasses import replace
    for change in ({'enabled': False}, {'template': 'schneider_iem3000'}):      # second review, 6
        monkeypatch.setattr(registry, 'find', lambda _id, _c=change: (0, replace(now, **_c), None))
        assert registry.still_as(now) is False, change


@needs_tc
def test_devices_that_stay_take_no_write_until_an_import_is_in_effect(tmp_path, monkeypatch):
    """Review S6: while a leased device is waited for, the others still run on
    the settings of before — the write lock a restore forces included."""
    two = SECONDARY + SECONDARY.split('devices:\n')[1].replace('inv-a', 'inv-b').replace('192.0.2.9', '192.0.2.8')
    g = _app(tmp_path, monkeypatch, two)
    seen = []
    registry = g.app.state.ctx.registry

    def revert(is_current):
        seen.append(sorted(d for d in ('inv-a', 'inv-b') if registry.is_closing(d)))
        return 'success'
    g.leases.arm('inv-a', 'holding', 1, 600_000, revert, meta={'device': 'inv-a', 'register_type': 'holding',
                 'address': 1, 'data_type': 'uint16', 'scale': 1.0, 'safe_value': 1, 'lease_ms': 600_000})
    _arm(g, 'inv-b', address=7)
    import yaml
    p = g.cfg.config_path
    raw = yaml.safe_load(p.read_text())
    raw['devices'] = [d for d in raw.get('devices') or [] if d.get('id') != 'inv-a']
    p.write_text(yaml.safe_dump(raw))
    g.app.state.ctx.reload_from_disk(apply=True)
    assert seen == [['inv-a', 'inv-b']] and not registry.closing
    assert [x['device'] for x in g.leases.snapshot()] == ['inv-b']      # it stays, and so does its lease


# ── a bridge edit moves the devices behind it (review S1) ────────────────────

BRIDGE = """
bridges:
  - {id: ws, name: Panel, type: rtu_transparent, host: 192.0.2.60, ports: [{port: 4196}, {port: 4197}]}
devices:
  - id: inv-a
    name: Inverter A
    enabled: true
    template: carlo_gavazzi_em24
    connection: {bridge: ws, bridge_port: 4196, unit_id: 2}
  - id: inv-b
    name: Inverter B
    enabled: true
    template: carlo_gavazzi_em24
    connection: {bridge: ws, bridge_port: 4197, unit_id: 3}
"""


def _bridge(**kw):
    return {'id': 'ws', 'name': 'Panel', 'type': 'rtu_transparent', 'host': '192.0.2.60',
            'ports': [{'port': 4196}, {'port': 4197}], **kw}


@needs_tc
def test_a_bridge_moved_to_another_host_returns_its_devices_to_safe_first(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, BRIDGE)
    _arm(g, 'inv-a')
    _arm(g, 'inv-b', address=7)
    r = g.http.put('/api/bridges/ws', json=_bridge(host='192.0.2.61'))
    assert r.status_code == 200, r.text
    assert {'safe:inv-a:100', 'safe:inv-b:7'} == {x for x in g.log if x.startswith('safe:')}
    assert max(g.log.index('safe:inv-a:100'), g.log.index('safe:inv-b:7')) < g.log.index('disconnect')
    assert g.leases.snapshot() == []


@needs_tc
def test_a_renumbered_bus_returns_only_its_own_devices(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, BRIDGE)
    _arm(g, 'inv-a')
    _arm(g, 'inv-b', address=7)
    r = g.http.put('/api/bridges/ws', json=_bridge(ports=[{'port': 4296}, {'port': 4197}]))
    assert r.status_code == 200, r.text
    assert [x for x in g.log if x.startswith('safe:')] == ['safe:inv-a:100']
    assert [x['device'] for x in g.leases.snapshot()] == ['inv-b']


@needs_tc
def test_a_bridge_edit_is_refused_when_a_device_does_not_confirm_and_force_goes_on(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, BRIDGE)
    _arm(g, 'inv-a', fail='no answer')
    r = g.http.put('/api/bridges/ws', json=_bridge(host='192.0.2.61'))
    assert r.status_code == 409 and r.json()['detail']['leases'][0]['device'] == 'inv-a'
    assert g.cfg.get_raw_bridge('ws')['host'] == '192.0.2.60' and 'disconnect' not in g.log
    r = g.http.put('/api/bridges/ws?force=true', json=_bridge(host='192.0.2.61'))
    assert r.status_code == 200 and [x['device'] for x in r.json()['leases_dropped']] == ['inv-a']
    assert g.cfg.get_raw_bridge('ws')['host'] == '192.0.2.61' and g.leases.snapshot() == []


@needs_tc
def test_a_renamed_bridge_keeps_the_leases(tmp_path, monkeypatch):
    g = _app(tmp_path, monkeypatch, BRIDGE)
    _arm(g, 'inv-a')
    assert g.http.put('/api/bridges/ws', json=_bridge(name='Other')).status_code == 200
    assert not [x for x in g.log if x.startswith('safe:')] and len(g.leases.snapshot()) == 1


@needs_tc
def test_an_imported_bridge_that_is_refused_says_where_to_go_on(tmp_path, monkeypatch):
    """Second review 3: the import has no `force`; its text must not offer one."""
    g = _app(tmp_path, monkeypatch, BRIDGE)
    _arm(g, 'inv-a', fail='no answer')
    import yaml
    r = g.http.post('/api/bridges/import', json={'apply': True, 'replace': True,
                    'yaml': yaml.safe_dump({'bridges': [_bridge(host='192.0.2.61')]})})
    (b,) = r.json()['bridges']
    assert b['status'] == 'invalid' and 'inv-a did not confirm' in b['errors'][0]
    assert 'force' not in ' '.join(b['errors']) and 'edit this bridge' in b['errors'][-1]
    assert g.cfg.get_raw_bridge('ws')['host'] == '192.0.2.60' and len(g.leases.snapshot()) == 1
