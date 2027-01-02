# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the quick actions did wrong on equipment that answers, or does not (tools/e2e/quick_live;
QA-H3 … QA-L9 in the findings register): each test failed before its fix."""
import copy
import json
import threading
import time

import pytest

from multibus.control.quick_actions import _one_cause, cause_of
from multibus.control.write_lease import WriteLeaseManager
from tests.commands.test_commands_api import needs_tc
from tests.commands.test_quick_actions import NO_EXPORT, RAW, RUN_AT, URL, _make, _one, _plant
from tests.commands.test_quick_actions_review import PV, _again, _bind, _expire, _paused, _run
from tests.rules.test_rules_arbiter import _drive_app, _freqs

KEY = ('pump', 'command', 8193)


def _until(cond, s=10.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return bool(cond())


# ── H3: a command that sends nothing changes nothing of the lease that stands ─

def _failing(tmp_path=None, after=1.5):
    """A lease that ran out on a device that refuses its safe value."""
    lm = WriteLeaseManager(tick_s=0.02, persist_path=tmp_path / 'l.json' if tmp_path else None)
    lm.ALERT_AFTER_S, said = after, []
    lm.on_failing = lambda **k: said.append(('failing', k['attempts']))
    lm.on_recovered = lambda **k: said.append(('recovered', k['attempts']))
    tries = []

    def revert(_is_current):
        tries.append(time.monotonic())
        raise RuntimeError('refused')
    lm.arm(*KEY, 1, revert, meta={'device': 'pump', 'command': 'run_at'})
    time.sleep(0.01)
    return lm, said, tries, revert


def test_a_controller_that_goes_on_asking_does_not_hide_a_return_that_fails():
    lm, said, tries, _r = _failing()
    lm.start()
    end = time.monotonic() + 3.5
    while time.monotonic() < end:
        token = lm.arm(*KEY, 60000, lambda _c: None, meta={'device': 'pump', 'command': 'run_at', 'x': 1}, provisional=True)
        time.sleep(0.03)
        lm.withdraw(token)                                 # the device answered with an exception: nothing went out
        time.sleep(0.01)
    lm.stop(revert_now=False)
    assert [w for w, _n in said] == ['failing'], said
    assert len(tries) >= 3                                 # and it was tried all the time


def test_a_withdrawn_lease_leaves_everything_as_it_was(tmp_path):
    lm, said, tries, revert = _failing(tmp_path)
    lm._sweep()
    assert _until(lambda: not lm._inflight) and lm._spell[KEY]['attempts'] == 1

    def state():
        return copy.deepcopy((lm._leases, lm._spell, lm._failing, lm._inflight)), lm.snapshot(), \
            lm.leases_of(['pump']), lm.export_mirror(), lm.load_persisted()
    lm._leases[KEY]['expiry'] = time.monotonic() - 5
    before = state()
    token = lm.arm(*KEY, 60000, lambda _c: None, meta={'device': 'pump', 'command': 'run_at', 'x': 1}, provisional=True)
    assert lm.load_persisted()[-1]['x'] == 1               # of two on one key a start takes the last
    assert lm._leases[KEY]['expiry'] < time.monotonic()    # its retries go on meanwhile
    lm.withdraw(token)
    assert state() == before and said == []


def test_a_write_that_went_out_ends_the_spell_once(tmp_path):
    lm, said, _t, _r = _failing(tmp_path, after=0.0)
    lm._sweep()
    assert _until(lambda: said and not lm._inflight) and [w for w, _n in said] == ['failing']
    lm.arm(*KEY, 60000, lambda _c: None, meta={'device': 'pump', 'x': 1}, provisional=True)
    assert len(said) == 1
    lm.arm(*KEY, 9000, lambda _c: None, meta={'device': 'pump', 'x': 1})
    assert [w for w, _n in said] == ['failing', 'recovered'] and not lm._spell and not lm._ahead
    assert lm.snapshot()[0]['lease_ms'] == 9000 and lm.load_persisted() == [{'device': 'pump', 'x': 1}]


def test_a_write_that_never_comes_back_is_ended_and_one_that_does_gives_the_old_lease_back():
    lm, told = WriteLeaseManager(tick_s=0.02), []
    lm.arm(*KEY, 60000, lambda _c: told.append('old'), meta={'device': 'pump', 'run': 'quick:a:1'})
    lm.arm(*KEY, 1, lambda _c: told.append('new'), meta={'device': 'pump', 'run': 'quick:b:1'}, provisional=True)
    time.sleep(0.01)
    lm._sweep()
    assert _until(lambda: told == ['new'] and not lm.snapshot())
    lm.arm(*KEY, 60000, lambda _c: told.append('old'), meta={'device': 'pump'})
    gate = threading.Event()
    token = lm.arm(*KEY, 1, lambda c: (gate.wait(5), c() and told.append('late')), meta={'device': 'pump', 'x': 2}, provisional=True)
    time.sleep(0.01)
    threading.Thread(target=lm._sweep).start()
    assert _until(lambda: KEY in lm._inflight)
    lm.withdraw(token)                                     # it had sent nothing after all
    gate.set()
    assert _until(lambda: not lm._inflight) and told == ['new'] and lm.snapshot()[0]['remaining_s'] > 50 and not lm._spell


@needs_tc
def test_a_command_the_device_refuses_leaves_the_failing_return_alone(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    url = '/api/devices/vfd1/commands/run_at'
    assert client.post(url, json={'value': 20, 'lease_s': 60}).json()['lease_armed'] is True
    lm, real, said = app.state.lease_manager, drive.write, []
    lm.stop(revert_now=False)
    lm.on_recovered = lambda **k: said.append(k)
    drive.write = lambda *a, **k: (False, 'ExceptionResponse(exception_code=4)')
    _expire(app)
    (key, spell), = lm._spell.items()
    spell['start'] -= 30
    was = dict(spell)
    r = client.post(url, json={'value': 25, 'lease_s': 60})
    assert r.status_code == 502 and 'nothing went out' in r.json()['reason']
    assert lm._spell[key] == was and lm._leases[key]['expiry'] < time.monotonic() + 5 and said == []
    drive.write = real
    assert client.post(url, json={'value': 25, 'lease_s': 60}).json()['lease_armed'] is True
    assert not lm._spell and lm.snapshot()[0]['remaining_s'] > 55


# ── M6: the end of a lease does not depend on the binding any more ───────────

@needs_tc
@pytest.mark.parametrize('how', ['safe removed', 'command off', 'other bounds', 'command gone', 'registers gone', 'safe changed'])
def test_the_value_goes_back_also_when_what_it_stood_on_changed(tmp_path, how):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target=PV)
    assert _run(client, aid).json()['status'] == 'done' and inv.mem[RAW] == 0
    dev = app.state.registry.find('pv-u1')[1]
    tpl = app.state.ctx.cs._modbus_template_of(dev)
    raw = tpl.commands['power_limit']
    if how == 'safe removed':
        raw.pop('safe')
        _bind(app, safe=None)
    elif how == 'command off':
        _bind(app, enabled=False)
    elif how == 'other bounds':
        raw.pop('safe')
        raw['params']['value']['max'] = 80                 # 100 % is no longer accepted
    elif how == 'safe changed':
        _bind(app, safe={'value': 70})
    else:
        del tpl.commands['power_limit']
        if how == 'registers gone':
            tpl.registers = [r for r in tpl.registers if int(r.address) != RAW]
    app.state.ctx.cs._commands_changed()
    r = client.post(f'{URL}/{aid}/stop')
    assert r.status_code == 200, r.text
    assert inv.mem[RAW] == (7000 if how == 'safe changed' else 10000)
    assert [m for m in app.state.lease_manager.snapshot() if m['device'] == 'pv-u1'] == []


@needs_tc
def test_the_safe_value_removed_during_a_lease_and_a_crash_after_it(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    bind = '/api/devices/vfd1/commands/set_frequency'
    assert client.put(bind, json={'enabled': True, 'safe': {'value': 40}}).status_code == 200
    assert client.post(bind, json={'value': 20, 'lease_s': 600}).json()['lease_armed'] is True
    assert client.put(bind, json={'safe': None}).status_code == 200
    app.state.lease_manager.stop(revert_now=False)
    app2, _c = _again(app, drive, rt)
    assert _until(lambda: _freqs(drive)[-1] == 40 and not app2.state.lease_manager.snapshot())


@needs_tc
def test_a_command_and_its_registers_gone_before_the_start_after_a_crash(tmp_path):
    """UPG-A9: the record has all its end needs; the map in the new process knows neither."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post('/api/devices/vfd1/commands/run_at', json={'value': 20, 'lease_s': 600}).json()['lease_armed'] is True
    app.state.lease_manager.stop(revert_now=False)
    path = tmp_path / 'write_leases.json'
    rows = json.loads(path.read_text())
    gone = {w['register'] for w in rows[0]['recipe']['writes']}
    from multibus.catalog.device_template import TemplateRegistry
    real = TemplateRegistry.get

    def get(self, tid):
        tpl = real(self, tid)
        if tpl is not None and 'run_at' in (tpl.commands or {}):
            tpl.commands.pop('run_at')
            tpl.registers = [r for r in tpl.registers if r.name not in gone]
        return tpl
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TemplateRegistry, 'get', get)
        app2, _c = _again(app, drive, rt)
        assert _until(lambda: _freqs(drive)[-1] == 0 and not app2.state.lease_manager.snapshot())


@needs_tc
def test_a_lease_kept_by_an_older_version_still_ends_and_an_older_one_reads_ours(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post('/api/devices/vfd1/commands/run_at', json={'value': 20, 'lease_s': 600}).json()['lease_armed'] is True
    app.state.lease_manager.stop(revert_now=False)
    path = tmp_path / 'write_leases.json'
    row, = json.loads(path.read_text())
    old = {'device', 'register_type', 'address', 'data_type', 'scale', 'offset', 'safe_value', 'lease_ms', 'command'}
    assert set(row) - old == {'safe', 'recipe', 'regs', 'wire'} and row['safe'] == {'value': 0}      # 3.105.1 asks for its own keys only
    path.write_text(json.dumps([{k: v for k, v in row.items() if k in old}]))
    app2, _c = _again(app, drive, rt)
    assert _until(lambda: _freqs(drive)[-1] == 0 and not app2.state.lease_manager.snapshot())


# ── M7: one unit that does not answer does not keep the others from ending ───

def _held(app, inv2):
    """Unit 2 answers its first read only when ``go`` is set."""
    go, asked, real = threading.Event(), threading.Event(), inv2.read_registers

    def read(*a, **k):
        asked.set()
        go.wait(15)
        return real(*a, **k)
    inv2.read_registers = read
    return go, asked


def _press_apart(client, aid, **body):
    out = {}
    t = threading.Thread(target=lambda: out.update(r=_run(client, aid, **body)))
    t.start()
    return t, out


def _unit(app, dev):
    return app.state.registry.find(dev)[2].parts[1][1].connection


@needs_tc
def test_a_group_is_active_and_can_be_stopped_while_a_unit_is_waited_for(tmp_path):
    inv, app, client = _plant(tmp_path)
    inv2 = _unit(app, 'pv-u2')
    aid = _make(client, target=PV)
    go, asked = _held(app, inv2)
    t, out = _press_apart(client, aid, press='press-0001')
    try:
        assert _until(lambda: _one(client, aid)['state'] == 'active' and asked.is_set())
        row = _one(client, aid)
        assert row['sending'] is True and row['active']['units'] == ['pv-u1'] and 0 < row['active']['remaining_s'] <= 60
        assert client.post(f'{URL}/{aid}/run', json={'press': 'press-0002'}).status_code == 409
        r = client.post(f'{URL}/{aid}/stop')
        assert r.status_code == 200 and r.json()['status'] == 'stopped' and inv.mem[RAW] == 10000
        row = _one(client, aid)
        assert (row['state'], row['sending'], row['last']['status']) == ('idle', False, 'stopped')
        assert _run(client, aid, press='press-0001').json()['repeated'] is True
        # another press may start; the first one's unit is still behind its read
        assert client.post(f'{URL}/{aid}/stop').status_code == 409
    finally:
        go.set()
        t.join(20)
    assert inv2.writes == [] and out['r'].status_code == 200 and out['r'].json()['status'] == 'stopped'
    row = _one(client, aid)
    assert row['last']['status'] == 'stopped' and row['state'] == 'idle' and app.state.lease_manager.snapshot() == []


@needs_tc
def test_stop_while_a_units_frames_go_out_ends_that_unit_too(tmp_path):
    inv, app, client = _plant(tmp_path)
    inv2 = _unit(app, 'pv-u2')
    aid = _make(client, target=PV)
    go, at, real = threading.Event(), threading.Event(), inv2.write

    def write(*a, **k):
        if not at.is_set():
            at.set()
            go.wait(15)
        return real(*a, **k)
    inv2.write = write
    t, _out = _press_apart(client, aid)
    assert at.wait(10)
    stop = {}
    s = threading.Thread(target=lambda: stop.update(r=client.post(f'{URL}/{aid}/stop')))
    s.start()
    time.sleep(0.3)
    go.set()
    s.join(20)
    t.join(20)
    assert stop['r'].status_code == 200, stop['r'].text
    assert _until(lambda: inv2.mem[RAW] == 10000 and inv.mem[RAW] == 10000 and not app.state.lease_manager.snapshot())
    assert _one(client, aid)['state'] == 'idle'


@needs_tc
def test_a_stop_during_the_send_leaves_no_rule_paused(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    client.post(f'{URL}/{aid}/stop')
    assert rt.owner_of('vfd1', 'run_at') == 'comfort'
    ck.t += 700
    n = len(drive.writes)
    go, asked = _held(app, drive)
    t, _out = _press_apart(client, aid)
    assert asked.wait(10)
    assert client.post(f'{URL}/{aid}/stop').status_code == 200
    go.set()
    t.join(20)
    assert len(drive.writes) == n and rt.owner_of('vfd1', 'run_at') == 'comfort'


# ── L5: a version before the quick actions does not keep the pause ───────────

@needs_tc
def test_the_state_file_does_not_leave_a_rule_paused_for_an_older_version(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    rec = json.loads((tmp_path / 'rules_state.json').read_text())
    rec = next(v for k, v in (rec.get('states') or rec.get('rules') or rec).items() if k == 'comfort:vfd1')
    assert rec['paused_until'] is None and 'paused_by' not in rec and rec['action_pause'][1] == f'quick:{aid}'
    client.post(f'{URL}/{aid}/stop')
    assert rt.override('comfort', 3600, who='ana') == []            # a person's own, before the press
    until = rt.states[('comfort', 'vfd1')].paused_until
    ck.t += 700
    assert _run(client, aid).json()['status'] == 'done'
    rec = json.loads((tmp_path / 'rules_state.json').read_text())
    rec = next(v for k, v in (rec.get('states') or rec.get('rules') or rec).items() if k == 'comfort:vfd1')
    assert rec['paused_until'] == until                             # that one stands, for any version


# ── L6: an away device is not a refusal ──────────────────────────────────────

@pytest.mark.parametrize('reason, code', [
    ('the device did not answer the pre-write read — nothing written', 'no_answer'),
    ('waited 42.1 s for the bus, longer than its 30 s — nothing written', 'bus_busy'),
    ('its caller waited too long for the bus — nothing written', 'bus_busy'),
    ('the source has sent nothing lately (or says it is offline) — nothing written', 'no_answer'),
    ('guard: soc has no current value — nothing written', 'no_answer'),
    ('guard: model is 7, not 123 — nothing written', 'guard'),
    ('still running after 40 s — its outcome will be in the log and the audit', 'unsure')])
def test_an_away_device_has_a_code_of_its_own(reason, code):
    assert cause_of({'status': 'error', 'reason': reason}) == code


def test_two_devices_on_one_dead_line_do_not_answer():
    assert _one_cause(['no_answer', 'bus_busy']) == _one_cause(['bus_busy', 'no_answer']) == 'no_answer'
    assert _one_cause(['bus_busy', 'bus_busy']) == 'bus_busy' and _one_cause(['guard', 'no_answer']) == 'mixed'


# ── L8: what runs is shown and can be stopped, whatever its definition says now ─

@needs_tc
@pytest.mark.parametrize('how', ['sequence deleted', 'sequence broken', 'action broken', 'target gone'])
def test_a_sequence_that_runs_stays_active_when_a_definition_breaks(tmp_path, how):
    inv, app, client = _plant(tmp_path)
    client.post('/api/sequences', json={'id': 'wait', 'label': 'Wait', 'steps': [{'wait_s': 30}, {'wait_s': 1}]})
    aid = _make(client, label='Wait', target={'sequence': 'wait'}, duration_s=0)
    assert _run(client, aid).json()['status'] == 'started'
    seqs, acts = app.state.sequence_store, app.state.quick_action_store
    if how == 'sequence deleted':
        seqs.save([])
    elif how == 'sequence broken':
        seqs.save([{**seqs.load()[0], 'steps': None, 'params': {'n': {'required': True}}}])
    else:
        acts.save([{**acts.load()[0], **({'color': 'none'} if how == 'action broken' else {'target': None})}])
    row = _one(client, aid)
    assert row['problem'] and row['state'] == 'active' and row['active']['step'] == 1 and row['active']['steps'] >= 1, row
    assert client.post(f'{URL}/{aid}/stop').status_code == 200
    assert _until(lambda: _one(client, aid)['state'] != 'active', 8)


@needs_tc
def test_a_lease_that_runs_stays_active_when_the_action_breaks(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    assert _run(client, aid).json()['status'] == 'done'
    acts = app.state.quick_action_store
    acts.save([{**acts.load()[0], 'target': None}])
    assert _one(client, aid)['state'] == 'active' and client.post(f'{URL}/{aid}/stop').status_code == 200
    assert inv.mem[RAW] == 10000 and NO_EXPORT and RUN_AT
