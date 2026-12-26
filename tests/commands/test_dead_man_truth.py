# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""An outside controller's dead-man: it never writes over a safety rule, it runs when the device may
have taken a write that failed, it ends when a later setting takes its place — and only then."""
import time
from types import SimpleNamespace

from tests.commands.test_commands import _Inverter
from tests.commands.test_raw_dispatch import _bus, _gw, _lane, needs_tc
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _freqs, _rule
from tests.rules.test_rules_recheck import _bg, _fast, _limits, _lock, _plant  # noqa: F401
from tests.commands.test_commands_api import _app

LIMIT = "/api/devices/pv-u1/commands/power_limit"
KEY = ('pv-u1', 'command', 40232)


def _until(true, timeout=8.0):
    end = time.monotonic() + timeout
    while not true():
        assert time.monotonic() < end
        time.sleep(0.01)


@needs_tc
def test_a_revert_writes_nothing_while_a_safety_rule_holds_the_channel(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.put("/api/devices/vfd1/commands/set_frequency",
                      json={'enabled': True, 'lease_s': 60, 'safe': {'value': 40}}).status_code == 200
    r = client.post("/api/devices/vfd1/commands/set_frequency", json={'value': 21})
    assert r.json()['lease_armed'] is True, r.text
    assert client.post("/api/rules", json=_rule('hot', 'safety', ALWAYS, 0)).status_code == 200
    rt.tick()
    assert _freqs(drive)[-1] == 0
    n = len(drive.writes)
    mgr = app.state.lease_manager
    for le in list(mgr._leases.values()):
        le['revert'](lambda: True)                         # over, and not a failure
    assert len(drive.writes) == n and _freqs(drive)[-1] == 0


@needs_tc
def test_a_safety_rule_that_takes_the_channel_while_the_revert_waits_wins(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0, rule=False)
    assert client.post(LIMIT, json={'value': 40, 'lease_s': 60}).status_code == 200
    n = len(invs['pv-u1'].writes)
    asked = []
    monkeypatch.setattr(rt, 'safety_holder', lambda d, c: asked.append(d) and None)
    revert = app.state.lease_manager._leases[KEY]['revert']
    with _lock(app):
        t, out = _bg(revert, lambda: True)
        _until(lambda: asked and any(v['running'] for v in app.state.command_dispatch.lanes().values()))
        monkeypatch.setattr(rt, 'safety_holder', lambda d, c: 'hot')
    t.join(10)
    assert not t.is_alive() and len(invs['pv-u1'].writes) == n
    assert 'r' in out                                      # ended, not raised: never tried again


class _LostReply(_Inverter):
    """It takes the write; its answer is lost."""
    lost = False
    last_write_unsure = False

    def write(self, address, register_type='holding', values=None, **kw):
        ok = super().write(address, register_type, values)
        self.last_write_unsure = self.lost
        return (False, 'no answer') if self.lost else ok


@needs_tc
def test_a_write_whose_answer_was_lost_still_takes_its_dead_man(tmp_path):
    inv = _LostReply(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    inv.lost = True
    r = client.post(LIMIT, json={'value': 40, 'lease_s': 60})
    assert r.json()['status'] not in ('success', 'unverified') and inv.mem[40232] == 4000
    inv.lost = False
    app.state.lease_manager._leases[KEY]['revert'](lambda: True)
    assert inv.mem[40232] == 10000


@needs_tc
def test_a_write_the_device_refused_takes_none(tmp_path):
    inv = _Inverter(sf=-2, write_ok=False)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    client.post(LIMIT, json={'value': 40, 'lease_s': 60})
    assert KEY not in app.state.lease_manager._leases


@needs_tc
def test_a_raw_write_whose_answer_was_lost_takes_its_dead_man_and_says_so(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    f = g.fakes['ctrl']
    f.connection, real = SimpleNamespace(last_write_unsure=True), f.write_value
    f.write_value = lambda *a, **k: (real(*a, **k), (False, 'no answer', None))[1]
    r = g.client.post('/api/devices/ctrl/write', json={'address': 200, 'value': 6, 'lease_ms': 60000})
    assert r.status_code >= 400 and f.reg[200] == 6 and 'its lease runs' in r.text
    lease, = g.app.state.lease_manager._leases.values()
    f.write_value = real
    lease['revert'](lambda: True)
    assert f.reg[200] == 0


@needs_tc
def test_a_later_setting_without_a_lease_ends_the_older_dead_man(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv})
    assert client.post(LIMIT, json={'value': 40, 'lease_s': 60}).json()['lease_armed'] is True
    r = client.post(LIMIT, json={'value': 70})
    assert r.status_code == 200 and r.json()['lease_ended'] is True
    assert KEY not in app.state.lease_manager._leases and inv.mem[40232] == 7000


@needs_tc
def test_a_setting_of_one_register_keeps_the_dead_man_of_a_command_that_wrote_two(tmp_path):
    """run_at writes the frequency and starts the drive; set_frequency says nothing about the start."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.put("/api/devices/vfd1/commands/run_at",
                      json={'enabled': True, 'lease_s': 60, 'safe': {'value': 0}}).status_code == 200
    r = client.post("/api/devices/vfd1/commands/run_at", json={'value': 30})
    assert r.json()['lease_armed'] is True, r.text
    r = client.post("/api/devices/vfd1/commands/set_frequency", json={'value': 20})
    assert r.status_code == 200 and not r.json().get('lease_ended')
    assert len(app.state.lease_manager._leases) == 1


@needs_tc
def test_writes_switched_off_stop_the_ones_that_wait_and_never_a_revert(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0, rule=False)
    inv = invs['pv-u1']
    assert client.post(LIMIT, json={'value': 40, 'lease_s': 60}).status_code == 200
    with _lock(app):
        t, out = _bg(client.post, LIMIT, json={'value': 30})
        _until(lambda: any(v['running'] for v in app.state.command_dispatch.lanes().values()))
        cfg.security.allow_writes = False
    t.join(10)
    assert out['r'].status_code == 403 and _limits(inv) == [4000]
    app.state.lease_manager._leases[KEY]['revert'](lambda: True)
    assert _limits(inv) == [4000, 10000]


@needs_tc
def test_a_raw_write_that_waits_stops_when_writes_are_switched_off(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    with _bus(g):
        t, out = _bg(g.client.post, '/api/devices/ctrl/write', json={'address': 200, 'value': 6})
        _lane(g)
        g.cfg.security.allow_writes = False
    t.join(10)
    assert out['r'].status_code == 403 and g.fakes['ctrl'].writes == []


@needs_tc
def test_a_new_frequency_does_not_take_the_start_out_of_its_dead_man(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    for name, safe in (('run_at', 0), ('set_frequency', 20)):
        assert client.put(f"/api/devices/vfd1/commands/{name}",
                          json={'enabled': True, 'lease_s': 60, 'safe': {'value': safe}}).status_code == 200
    assert client.post("/api/devices/vfd1/commands/run_at", json={'value': 30}).json()['lease_armed'] is True
    assert client.post("/api/devices/vfd1/commands/set_frequency", json={'value': 35}).json()['lease_armed'] is True
    held = [le['meta']['command'] for le in app.state.lease_manager._leases.values()]
    assert held == ['run_at']                              # one dead-man, and it still stops the motor
    # the other way round the wider one takes over by itself
    assert client.post("/api/devices/vfd1/commands/run_at", json={'value': 25}).json()['lease_armed'] is True
    assert [le['meta']['command'] for le in app.state.lease_manager._leases.values()] == ['run_at']
