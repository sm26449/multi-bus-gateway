# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A lease ends on the device it was taken on, whatever happens in between: a mismatch (LEASE-END-1), a
disk that is full, a second power cut (LEASE-DISK-1…3), another map (LEASE-MAP-1), a take-over (LEASE-HA-1)."""
import json

import pytest

from multibus.catalog.device_template import TemplateRegistry
from multibus.control.command_transport import check_lease_wire, lease_wire
from multibus.control.write_lease import LeaseNotKept, WriteLeaseManager
from tests.commands.test_quick_actions_live import _until
from tests.commands.test_quick_actions_review import _again, _expire
from tests.commands.test_raw_dispatch import _gw
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_arbiter import _drive_app, _freqs
from tests.rules.test_rules_recheck import _fast  # noqa: F401

URL = '/api/devices/vfd1/commands/run_at'
RAW = '/api/devices/ctrl/write'


def _leased(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.lease_manager.stop(revert_now=False)
    assert client.post(URL, json={'value': 20, 'lease_s': 600}).json()['lease_armed'] is True
    return app, client, rt, drive


# ── LEASE-END-1: another value than the safe one is not the end ──────────────

@needs_tc
def test_a_motor_that_reads_on_after_its_lease_is_stopped_again(tmp_path):
    app, client, rt, drive = _leased(tmp_path)
    lm, real = app.state.lease_manager, drive.write
    drive.write = lambda *a, **k: (True, None)                        # acknowledged, and nothing changes
    _expire(app)
    assert len(lm.snapshot()) == len(lm.load_persisted()) == 1
    assert 'another value' in next(iter(lm._leases.values()))['why']
    drive.write = real
    _expire(app)
    assert _freqs(drive)[-1] == 0 and lm.snapshot() == [] == lm.load_persisted()


def test_a_device_that_keeps_another_value_is_asked_more_and_more_seldom_and_alarmed():
    lm, said = WriteLeaseManager(), []
    lm.ALERT_AFTER_S, lm.on_failing = 0.0, lambda **k: said.append(k['reason'])
    lm.arm('pump', 'command', 1, 0, lambda _c: 'mismatch')
    waits = []
    for _n in range(9):
        lm._sweep()
        assert _until(lambda: not lm._inflight)
        waits.append(lm.snapshot()[0]['remaining_s'])
        lm._leases[('pump', 'command', 1)]['expiry'] = 0
    assert [round(w) for w in waits[:4]] == [3, 6, 12, 24] and round(waits[-1]) == 300
    assert len(said) == 1 and 'another value' in said[0]


@needs_tc
def test_a_raw_lease_ended_by_the_sweep_is_read_back_too(tmp_path, monkeypatch):
    """Nobody waits for it, so nobody else would see that the register kept its value."""
    g = _gw(tmp_path, monkeypatch)
    lm, f = g.app.state.lease_manager, g.fakes['ctrl']
    lm.stop(revert_now=False)
    assert g.client.post(RAW, json={'address': 200, 'value': 50, 'lease_ms': 60000}).status_code == 200
    real, read, reads = f.write_value, f.read_register, []
    f.write_value = lambda *a, **k: (True, None, [0])                 # acknowledged, and nothing changes
    f.read_register = lambda *a: (reads.append(a), read(*a))[1]
    _expire(g.app)
    assert f.reg[200] == 50 and len(lm.snapshot()) == 1 and len(reads) == 1          # one read for a try
    f.write_value = real
    _expire(g.app)
    assert f.reg[200] == 0 and lm.snapshot() == [] == lm.load_persisted()


@needs_tc
def test_a_raw_lease_whose_register_cannot_be_read_ends_when_it_is_written(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    lm, f = g.app.state.lease_manager, g.fakes['ctrl']
    lm.stop(revert_now=False)
    assert g.client.post(RAW, json={'address': 200, 'value': 50, 'lease_ms': 60000}).status_code == 200
    f.read_register = lambda *a: None
    _expire(g.app)
    assert f.reg[200] == 0 and lm.snapshot() == []


# ── LEASE-DISK-1, 2: on disk before the frame, or no frame ───────────────────

@needs_tc
def test_a_raw_lease_is_on_disk_before_its_frame(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    f, seen = g.fakes['ctrl'], []
    real = f.write_value

    def write_value(*a, **k):
        seen.append(WriteLeaseManager(persist_path=tmp_path / 'write_leases.json').load_persisted())
        return real(*a, **k)
    f.write_value = write_value
    assert g.client.post(RAW, json={'address': 200, 'value': 50, 'lease_ms': 60000}).status_code == 200
    (row,), = seen
    assert (row['address'], row['safe_value']) == (200, 0)
    lm = g.app.state.lease_manager
    assert len(lm.snapshot()) == 1 and not lm._ahead and lm.snapshot()[0]['remaining_s'] <= 60


@needs_tc
@pytest.mark.parametrize('how', ['refused', 'raised'])
def test_a_raw_write_that_did_not_end_well(tmp_path, monkeypatch, how):
    g = _gw(tmp_path, monkeypatch)
    lm = g.app.state.lease_manager

    def write_value(*a, **k):
        if how == 'raised':
            raise OSError('gone in the middle')
        return False, 'exception 2', None
    g.fakes['ctrl'].write_value = write_value
    assert g.client.post(RAW, json={'address': 200, 'value': 50, 'lease_ms': 60000}).status_code >= 400
    assert len(lm.snapshot()) == (1 if how == 'raised' else 0) and not lm._ahead


@needs_tc
def test_no_disk_no_start_but_always_a_stop(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    lm, tmp = app.state.lease_manager, tmp_path / 'write_leases.json.tmp'
    lm.stop(revert_now=False)
    tmp.mkdir()
    r = client.post(URL, json={'value': 20, 'lease_s': 600})
    assert r.status_code == 503 and 'cannot be saved' in r.json()['reason'] and drive.writes == []
    assert lm.snapshot() == []
    assert client.post(URL, json={'value': 0, 'lease_s': 600}).status_code == 200 and _freqs(drive) == [0]
    tmp.rmdir()
    ck.t += 60
    assert client.post(URL, json={'value': 20, 'lease_s': 600}).json()['lease_armed'] is True
    tmp.mkdir()                                                       # a renewal needs nothing new on disk
    assert client.post(URL, json={'value': 22, 'lease_s': 600}).json()['lease_armed'] is True
    _expire(app)
    assert _freqs(drive)[-1] == 0 and lm.snapshot() == [] and len(lm.load_persisted()) == 1
    tmp.rmdir()
    lm._sweep()                                                       # what could not be saved is tried again
    assert lm.load_persisted() == []


@needs_tc
def test_no_disk_no_raw_lease_but_its_safe_value(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    (tmp_path / 'write_leases.json.tmp').mkdir()
    r = g.client.post(RAW, json={'address': 200, 'value': 50, 'lease_ms': 60000})
    assert r.status_code == 503 and g.fakes['ctrl'].writes == []
    assert g.client.post(RAW, json={'address': 200, 'value': 0, 'lease_ms': 60000}).status_code == 200


def test_a_manager_without_a_file_asks_for_none():
    lm = WriteLeaseManager()
    assert lm.arm('a', 'holding', 1, 1000, lambda _c: None, meta={'device': 'a'}, provisional=True)
    assert issubclass(LeaseNotKept, RuntimeError)


# ── LEASE-DISK-3: a second power cut in the middle of the recovery ───────────

def _rows(path, *ids):
    lm = WriteLeaseManager(persist_path=path)
    for i in ids:
        lm.arm(i, 'holding', 123, 100, lambda _c: None, meta={
            'device': i, 'register_type': 'holding', 'address': 123, 'data_type': 'uint16', 'scale': 1, 'safe_value': 0})


def test_the_records_not_armed_yet_stay_on_disk(tmp_path):
    path = tmp_path / 'l.json'
    _rows(path, 'a', 'b')
    lm = WriteLeaseManager(persist_path=path)
    rows = lm.load_persisted()
    lm.arm('a', 'holding', 123, 100, lambda _c: None, meta=rows[0], fire_now=True)
    assert {m['device'] for m in WriteLeaseManager(persist_path=path).load_persisted()} == {'a', 'b'}
    lm._sweep()
    assert _until(lambda: not lm._inflight and not lm.snapshot())
    assert [m['device'] for m in lm.load_persisted()] == ['b']
    lm.clear('b', 'holding', 123)
    assert lm.load_persisted() == []


@needs_tc
def test_a_record_that_cannot_be_read_is_kept_and_said(tmp_path):
    app, client, rt, drive = _leased(tmp_path)
    path = tmp_path / 'write_leases.json'
    good, = json.loads(path.read_text())
    path.write_text(json.dumps([{'device': 'vfd1', 'address': 'x'}, good]))
    app2, _c = _again(app, drive, rt)
    lm2 = app2.state.lease_manager
    assert _until(lambda: _freqs(drive)[-1] == 0 and not lm2.snapshot())
    assert [m['address'] for m in lm2.load_persisted()] == ['x']
    lm2.clear_device('vfd1')
    assert lm2.load_persisted() == []


# ── LEASE-MAP-1: the same name, other registers ──────────────────────────────

def _other_map(mp, change):
    real = TemplateRegistry.get

    def get(self, tid):
        tpl = real(self, tid)
        if tpl is not None and 'run_at' in (tpl.commands or {}):
            change(tpl)
        return tpl
    mp.setattr(TemplateRegistry, 'get', get)


@needs_tc
@pytest.mark.parametrize('how', ['moved', 'registers gone'])
def test_what_was_written_is_put_back_where_it_was_written(tmp_path, how):
    app, client, rt, drive = _leased(tmp_path)
    gone = {w['register'] for w in json.loads((tmp_path / 'write_leases.json').read_text())[0]['recipe']['writes']}

    def change(tpl):
        if how == 'moved':
            for r in tpl.registers:
                if r.name in gone and r.address < 9000:
                    r.address += 1000
        else:
            tpl.registers = [r for r in tpl.registers if r.name not in gone]
    with pytest.MonkeyPatch.context() as mp:
        _other_map(mp, change)
        app2, _c = _again(app, drive, rt)
        assert _until(lambda: not app2.state.lease_manager.snapshot())
    assert (drive.mem[8193], drive.mem[8192]) == (0, 1) and not {9192, 9193} & {a for a, _v in drive.writes}


@needs_tc
def test_a_lease_is_not_ended_on_another_device_under_the_same_name(tmp_path):
    app, client, rt, drive = _leased(tmp_path)
    path, n = tmp_path / 'write_leases.json', len(drive.writes)
    row, = json.loads(path.read_text())
    path.write_text(json.dumps([{**row, 'wire': '192.0.2.77:502 unit 1'}]))
    app2, _c = _again(app, drive, rt)
    lm2 = app2.state.lease_manager
    lm2.stop(revert_now=False)
    _expire(app2)
    lease, = lm2._leases.values()
    assert '192.0.2.77' in lease['why'] and len(drive.writes) == n and len(lm2.load_persisted()) == 1


def test_the_name_of_a_serial_port_is_not_the_device():
    from types import SimpleNamespace as NS
    from multibus.core.config.models import ModbusConfig, SourceConfig

    def unit(protocol, **kw):
        return NS(parts=[(SourceConfig(id='s', protocol=protocol, connection=ModbusConfig(**kw)), NS(connection=object()))])
    usb0 = lease_wire(unit('rtu', serial_port='/dev/ttyUSB0', unit_id=3))
    check_lease_wire(usb0, unit('rtu', serial_port='/dev/ttyUSB1', unit_id=3), 'd')
    check_lease_wire('', unit('tcp', host='192.0.2.1'), 'd')          # the record of an older version
    for other in (unit('rtu', serial_port='/dev/ttyUSB0', unit_id=4), unit('tcp', host='192.0.2.1', unit_id=3)):
        with pytest.raises(RuntimeError, match='set the safe value by hand'):
            check_lease_wire(usb0, other, 'd')


# ── LEASE-HA-1: the partner ends it as this gateway would ────────────────────

@needs_tc
def test_a_take_over_ends_a_lease_whose_command_and_registers_are_gone(tmp_path):
    app, client, rt, drive = _leased(tmp_path)
    lm = app.state.lease_manager
    rows = lm.export_mirror()
    assert client.put('/api/role', json={'role': 'standby', 'epoch': 1}).status_code == 200
    assert _until(lambda: not lm.snapshot())
    tpl = app.state.ctx.cs._modbus_template_of(app.state.registry.find('vfd1')[1])
    gone = {w['register'] for w in rows[0]['recipe']['writes']}
    tpl.registers = [r for r in tpl.registers if r.name not in gone]
    del tpl.commands['run_at']
    app.state.ctx.cs._commands_changed()
    assert client.post('/api/state/mirror', json={'leases': json.loads(json.dumps(rows))}).status_code == 200
    assert client.put('/api/role', json={'role': 'active', 'epoch': 2}).status_code == 200
    assert _until(lambda: lm.snapshot())
    _expire(app)
    assert _freqs(drive)[-1] == 0 and lm.snapshot() == []
