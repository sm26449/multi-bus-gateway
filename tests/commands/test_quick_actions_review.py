# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Quick actions, the independent review of 2026-12-26 (QA-H1 … QA-L4 in the findings register): each
test failed before its fix."""
import json
import threading
import time

import pytest
import yaml

from multibus.control.write_lease import WriteLeaseManager
from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _Facade, needs_tc
from tests.commands.test_quick_actions import LIMIT, NO_EXPORT, RAW, RUN_AT, URL, _make, _one, _plant
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _freqs, _rule

PV = {'endpoint': 'pv', 'group': 'inverters', 'command': 'power_limit', 'params': {'value': 0, 'revert_s': 0}}


def _bind(app, **over):
    """The group's binding of power_limit, as an administrator changes it."""
    for c in app.state.registry.find('pv-u1')[1].commands:
        if c['name'] == 'power_limit':
            c.update(over)


def _run(client, aid, **body):
    return client.post(f'{URL}/{aid}/run', json=body)


def _paused(tmp_path, dur=600):
    """An action that paused the rule 'comfort' and is active."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.quick_actions._clock = rt._clock
    client.post('/api/rules', json=_rule('comfort', 'schedule', ALWAYS, 30))
    aid = _make(client, label='Slow', target=RUN_AT, duration_s=dur, pause_rules=True)
    assert _run(client, aid).json()['status'] == 'done'
    assert rt.owner_of('vfd1', 'run_at') is None
    return app, client, rt, drive, ck, aid


def _again(app, drive, rt):
    """The same configuration in a new process."""
    from fastapi.testclient import TestClient

    from multibus.api import create_api
    cfg = app.state.ctx.config
    app2, _ = create_api(cfg, None, None, None, devices=[(d, _Facade(drive) if d.id == 'vfd1' else None) for d in cfg.devices])
    app2.state.rules_runtime._clock = rt._clock
    client = TestClient(app2, raise_server_exceptions=False)
    client.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    return app2, client


def _expire(app):
    lm = app.state.lease_manager
    for lease in lm._leases.values():
        lease['expiry'] = 0
    lm._sweep()
    end = time.monotonic() + 8
    while lm._inflight and time.monotonic() < end:
        time.sleep(0.02)


# ── H1: what the save refuses, the press refuses ─────────────────────────────

@needs_tc
def test_a_safe_value_removed_after_the_save_refuses_the_press_before_any_write(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    t = {'device': 'vfd1', 'command': 'set_frequency', 'params': {'value': 20}}
    assert client.put('/api/devices/vfd1/commands/set_frequency', json={'enabled': True, 'safe': {'value': 40}}).status_code == 200
    aid = _make(client, label='S', target=t, duration_s=60)
    assert _one(client, aid)['problem'] is None
    assert client.put('/api/devices/vfd1/commands/set_frequency', json={'safe': None}).status_code == 200
    n, row = len(drive.writes), _one(client, aid)
    assert row['problem']['code'] == 'no_safe' and 'no safe value' in row['problem']['text'] and row['plan'] is None
    r = _run(client, aid)
    assert r.status_code == 409 and r.json()['problem']['code'] == 'no_safe', r.text
    assert client.post(f'{URL}/{aid}/dry-run').status_code == 409
    assert len(drive.writes) == n and app.state.lease_manager.snapshot() == []


# ── H2: a pause ends with the lease of its press, whatever ended it ──────────

@needs_tc
def test_a_second_press_starts_the_pause_again_too(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    ck.t += 500
    assert _run(client, aid).json()['status'] == 'done'
    assert _one(client, aid)['active']['remaining_s'] > 550
    ck.t += 120                                                    # 480 s of the second press are left
    rt.tick()
    time.sleep(0.3)
    rt.tick()
    assert rt.owner_of('vfd1', 'run_at') is None and _one(client, aid)['state'] == 'active' and _freqs(drive)[-1] == 20


@needs_tc
def test_stop_after_a_second_press_lifts_the_pause(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    ck.t += 100
    assert _run(client, aid).json()['status'] == 'done'
    ck.t += 100
    assert client.post(f'{URL}/{aid}/stop').status_code == 200
    assert rt.owner_of('vfd1', 'run_at') == 'comfort'


@needs_tc
def test_a_clean_restart_ends_the_pause(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path, 86400)
    app.state.lease_manager.stop()
    assert _freqs(drive)[-1] == 0
    app2, _c = _again(app, drive, rt)
    assert app2.state.rules_runtime.owner_of('vfd1', 'run_at') == 'comfort'


@needs_tc
def test_after_a_crash_the_pause_ends_with_the_safe_value(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path, 86400)
    app.state.lease_manager.stop(revert_now=False)
    app2, _c = _again(app, drive, rt)
    rt2, end = app2.state.rules_runtime, time.monotonic() + 15
    while rt2.owner_of('vfd1', 'run_at') is None and time.monotonic() < end:
        time.sleep(0.05)
    assert rt2.owner_of('vfd1', 'run_at') == 'comfort' and app2.state.lease_manager.snapshot() == []


@needs_tc
def test_a_pause_whose_lease_never_was_saved_is_lifted_at_the_start(tmp_path):
    """The process died between the pause and the lease: nothing would ever end it."""
    app, client, rt, drive, ck, aid = _paused(tmp_path, 86400)
    app.state.lease_manager.stop(revert_now=False)
    (tmp_path / 'write_leases.json').unlink()
    app2, _c = _again(app, drive, rt)
    assert app2.state.rules_runtime.owner_of('vfd1', 'run_at') == 'comfort'


@needs_tc
@pytest.mark.parametrize('how', ['taken over', 'the time is over'])
def test_the_pause_ends_when_the_lease_does(tmp_path, how):
    app, client, rt, drive, ck, aid = _paused(tmp_path, 86400)
    ck.t += 700
    if how == 'taken over':
        assert client.post('/api/devices/vfd1/commands/run_at', json={'value': 25}).status_code == 200
        assert _one(client, aid)['last']['status'] == 'taken_over'
    else:
        _expire(app)
        assert _one(client, aid)['last']['status'] == 'done'
    assert rt.owner_of('vfd1', 'run_at') == 'comfort' and _one(client, aid)['state'] == 'idle'


@needs_tc
def test_a_pause_a_person_had_set_comes_back_and_one_set_meanwhile_stays(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    client.post(f'{URL}/{aid}/stop')
    assert rt.override('comfort', 3600, who='ana') == []            # before the press
    ck.t += 700
    assert _run(client, aid).json()['status'] == 'done'
    client.post(f'{URL}/{aid}/stop')
    assert rt.states[('comfort', 'vfd1')].paused_until == 1000 + 3600 and rt.owner_of('vfd1', 'run_at') is None
    ck.t += 700
    assert _run(client, aid).json()['status'] == 'done'
    assert rt.override('comfort', 7200, who='ana') == []            # during it
    client.post(f'{URL}/{aid}/stop')
    assert rt.states[('comfort', 'vfd1')].paused_until == ck.t + 7200


@needs_tc
def test_a_partner_that_takes_over_knows_whose_pause_it_is(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    data = json.loads(json.dumps(rt.export_mirror()))
    st = rt.states[('comfort', 'vfd1')]
    st.paused_until = st.paused_by = st.paused_before = None
    rt.import_mirror(data)
    assert rt.owner_of('vfd1', 'run_at') is None
    client.post(f'{URL}/{aid}/stop')
    assert rt.owner_of('vfd1', 'run_at') == 'comfort'


# ── M1: the return is on disk before the first frame ─────────────────────────

@needs_tc
def test_the_lease_is_on_disk_before_the_first_frame(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    aid = _make(client, label='Slow', target=RUN_AT, duration_s=600)
    lm, real, seen = app.state.lease_manager, drive.write, []

    def write(*a, **k):
        seen.append(lm.load_persisted())
        return real(*a, **k)
    drive.write = write
    assert _run(client, aid).json()['status'] == 'done'
    assert seen and all(rows and rows[0]['command'] == 'run_at' and rows[0]['run'].startswith(f'quick:{aid}:') for rows in seen), seen
    assert 590 < _one(client, aid)['active']['remaining_s'] <= 600      # and its time counts from the write


@needs_tc
def test_a_press_that_certainly_sent_nothing_leaves_no_lease(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid, lm = _make(client), app.state.lease_manager
    inv.write_ok = False                                           # refused by the wire: it did not go out
    assert _run(client, aid).json()['status'] == 'failed'
    assert lm.snapshot() == [] and lm.load_persisted() == []


@needs_tc
def test_a_failed_second_press_leaves_the_first_lease_as_it_was(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid, lm = _make(client), app.state.lease_manager
    _run(client, aid)
    lease, = lm._leases.values()
    lease['expiry'] -= 40
    inv.write_ok = False
    assert _run(client, aid).json()['status'] == 'failed'
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['remaining_s'] <= 20 and len(lm.load_persisted()) == 1


@needs_tc
def test_one_that_may_have_gone_out_keeps_its_return(tmp_path):
    """The write raised half-way: nobody knows what the device took, so its safe value is written."""
    inv, app, client = _plant(tmp_path)
    aid, lm, real = _make(client), app.state.lease_manager, inv.write

    def broken(address, *a, **k):
        real(address, *a, **k)
        raise RuntimeError('the driver broke')
    inv.write = broken
    r = _run(client, aid)
    assert r.status_code >= 500 and r.json()['reason'], r.text        # in words, not a bare 500
    assert inv.mem[RAW] == 0 and len(lm.load_persisted()) == 1
    inv.write = real
    _expire(app)
    assert inv.mem[RAW] == 10000 and lm.snapshot() == []


def test_a_provisional_lease_is_taken_back_or_becomes_the_lease(tmp_path):
    lm = WriteLeaseManager(persist_path=tmp_path / 'l.json')
    a, b = {'device': 'd', 'command': 'a', 'safe_value': 1}, {'device': 'd', 'command': 'b', 'safe_value': 2}
    lm.arm('d', 'command', 1, 60000, lambda cur: None, meta=a)
    token = lm.arm('d', 'command', 1, 90000, lambda cur: None, meta=b, provisional=True)
    assert lm.load_persisted() == [a, b]                           # another command on the same register: the last is ended
    lm.withdraw(token)
    assert lm.load_persisted() == [a] and lm.snapshot()[0]['remaining_s'] <= 60
    lm.withdraw(token)
    assert len(lm.snapshot()) == 1                                 # only its own
    late = lm.arm('d', 'command', 1, 90000, lambda cur: None, meta=b, provisional=True)
    lm.arm('d', 'command', 1, 60000, lambda cur: None, meta=b)
    lm.withdraw(late)
    assert lm.load_persisted() == [b]                              # renewed since: it stays


@needs_tc
def test_an_id_from_outside_never_passes_for_an_action(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    r = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 50, 'revert_s': 0, 'lease_s': 60, 'id': f'quick:{aid}:1'})
    assert r.status_code == 200 and r.json()['lease_armed'] is True, r.text
    assert _one(client, aid)['state'] == 'idle' and client.post(f'{URL}/{aid}/stop').status_code == 409


# ── M2: a broken entry ───────────────────────────────────────────────────────

@needs_tc
def test_a_broken_entry_is_neither_pressed_nor_tried(tmp_path):
    inv, app, client = _plant(tmp_path)
    (tmp_path / 'quick_actions.yaml').write_text(yaml.safe_dump({'quick_actions': [
        {**NO_EXPORT, 'id': 'b', 'duration_s': 1, 'color': 'zz'}, {'id': 'c', 'label': 'C'}]}))
    for aid in 'bc':
        assert _one(client, aid)['problem']['code'] == 'broken'
        for path in ('run', 'dry-run'):
            r = client.post(f'{URL}/{aid}/{path}', json={})
            assert r.status_code == 409 and r.json()['problem']['code'] == 'broken' and r.json()['reason'], r.text
    assert inv.writes == []


# ── M3: what was confirmed is what is sent ───────────────────────────────────

@needs_tc
def test_an_action_changed_after_the_question_is_not_sent(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target={**LIMIT, 'params': {'value': 50, 'revert_s': 0}})
    asked = _one(client, aid)
    assert asked['version'] and asked['plan']['units'][0]['params'][0]['value'] == 50
    client.put(f'{URL}/{aid}', json={**NO_EXPORT})
    r = _run(client, aid, press='press-0001', version=asked['version'])
    assert r.status_code == 409 and r.json()['code'] == 'changed' and 'changed' in r.json()['reason'] and inv.writes == []
    assert _run(client, aid, press='press-0002', version=_one(client, aid)['version']).json()['status'] == 'done'
    client.put(f'{URL}/{aid}', json={**NO_EXPORT, 'label': 'A new name'})      # what it does is the same
    assert _one(client, aid)['label'] == 'A new name'


@needs_tc
def test_a_safe_value_changed_after_the_question_is_a_change_too(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    asked = _one(client, aid)['version']
    _bind(app, safe={'value': 80})
    assert _run(client, aid, version=asked).status_code == 409 and inv.writes == []


# ── M4: one time: the action's, else the command's own lease ─────────────────

@needs_tc
def test_the_devices_own_timer_is_not_shorter_than_the_commands_lease(tmp_path):
    inv, app, client = _plant(tmp_path)
    _bind(app, lease_s=3600)
    aid = _make(client, target={**LIMIT, 'params': {'value': 0}}, duration_s=0)
    assert _run(client, aid).json()['status'] == 'done'
    row = _one(client, aid)
    assert row['lease_s'] == 3600 and 3590 < row['active']['remaining_s'] <= 3600
    assert inv.mem[RAW + 2] == 3660                                # WMaxLimPct_RvrtTms
    r = client.post(URL, json={**NO_EXPORT, 'duration_s': 0, 'target': {**LIMIT, 'params': {'value': 0, 'revert_s': 60}}})
    assert r.status_code == 422 and 'drops the value by itself after 60 s' in r.text


# ── M5: the end is confirmed ─────────────────────────────────────────────────

@needs_tc
def test_another_value_at_the_end_is_not_taken_for_the_safe_one(tmp_path):
    class Stuck(_Inverter):
        stuck = True

        def write(self, address, register_type='holding', values=None, **kw):
            ok = super().write(address, register_type, values, **kw)
            if self.stuck and values and values[0] == 10000:
                self.mem[RAW] = 0
            return ok
    inv, app, client = _plant(tmp_path, inv=Stuck(sf=-2))
    aid = _make(client)
    _run(client, aid)
    _expire(app)
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['returning'] is True and 'another value' in row['active']['reason']
    inv.stuck = False
    _expire(app)
    assert inv.mem[RAW] == 10000 and _one(client, aid)['state'] == 'idle'


# ── L1, L2: whose run, which units ───────────────────────────────────────────

@needs_tc
def test_two_actions_on_one_sequence_only_the_one_that_started_it_is_active(tmp_path):
    inv, app, client = _plant(tmp_path)
    client.post('/api/sequences', json={'id': 'wait', 'label': 'W', 'steps': [{'wait_s': 30}]})
    a, b = (_make(client, label=x, target={'sequence': 'wait'}, duration_s=0) for x in 'AB')
    _run(client, a)
    assert _one(client, b)['state'] == 'idle' and client.post(f'{URL}/{b}/stop').status_code == 409
    assert _one(client, a)['state'] == 'active'
    assert json.loads((tmp_path / 'sequences_running.json').read_text())['wait']['source'] == f'quick:{a}'
    client.post(f'{URL}/{a}/stop')
    end = time.monotonic() + 8
    while _one(client, a)['state'] != 'idle' and time.monotonic() < end:
        time.sleep(0.05)
    assert _one(client, a)['last']['status'] == 'stopped' and _one(client, b)['last'] is None


@needs_tc
def test_the_units_of_a_group_that_were_taken_over_are_named(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target=PV)
    _run(client, aid)
    client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 50, 'revert_s': 0})
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['units'] == ['pv-u2']
    assert row['last']['status'] == 'taken_over' and row['last']['taken'] == ['pv-u1']
    assert _run(client, aid).json()['status'] == 'done'
    assert _one(client, aid)['last']['status'] == 'done'


# ── L3: a restore ends what runs ─────────────────────────────────────────────

@needs_tc
def test_a_restore_ends_a_timed_action_first(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    sid = client.post('/api/config/snapshots', json={}).json()['snapshot']['id']
    client.put(f'{URL}/{aid}', json={**NO_EXPORT, 'target': {**LIMIT, 'params': {'value': 50, 'revert_s': 0}}})
    _run(client, aid)
    assert inv.mem[RAW] == 5000
    r = client.post(f'/api/config/snapshots/{sid}/restore')
    assert r.status_code == 200, r.text
    row = _one(client, aid)
    assert inv.mem[RAW] == 10000 and app.state.lease_manager.snapshot() == []
    assert row['state'] == 'idle' and row['writes'][0]['value'] == 0


# ── L4: a change against a press, a restart, the clock ───────────────────────

@needs_tc
def test_a_change_and_a_press_do_not_cross(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid, q = _make(client), app.state.quick_actions
    go, inside, real, out = threading.Event(), threading.Event(), q.d.submit, []

    def slow(*a, **k):
        inside.set()
        go.wait(10)
        return real(*a, **k)
    q.d = q.d._replace(submit=slow)
    t = threading.Thread(target=lambda: out.append(_run(client, aid)))
    t.start()
    assert inside.wait(10)
    for r in (client.delete(f'{URL}/{aid}'), client.put(f'{URL}/{aid}', json={**NO_EXPORT, 'duration_s': 90})):
        assert r.status_code == 409 and 'being sent' in r.text
    go.set()
    t.join(20)
    assert out[0].json()['status'] == 'done'
    client.post(f'{URL}/{aid}/stop')
    n = len(inv.writes)
    with q.changing(aid):
        assert _run(client, aid).status_code == 409 and len(inv.writes) == n
    old = app.state.quick_action_store.load()[0]
    assert client.delete(f'{URL}/{aid}').status_code == 200
    code, res = q.press(old, press_id=None, who='x', ip='-')       # read before the delete, pressed after it
    assert code == 404 and len(inv.writes) == n


@needs_tc
def test_a_press_sent_again_after_a_restart_is_still_one_run(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    assert _run(client, aid, press='press-0001').json()['status'] == 'done'
    app.state.lease_manager.stop()
    n = len(inv.writes)
    _inv, app, client = _plant(tmp_path, inv=inv)
    r = _run(client, aid, press='press-0001')
    assert r.json()['repeated'] is True and r.json()['status'] == 'done' and len(inv.writes) == n


@needs_tc
def test_a_press_cut_short_by_a_restart_is_not_sent_again(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid, q, kept = _make(client), app.state.quick_actions, tmp_path / 'quick_presses.json'
    real, seen = q.d.submit, []
    q.d = q.d._replace(submit=lambda *a, **k: (seen.append(kept.read_text()), real(*a, **k))[1])
    assert _run(client, aid, press='press-0001').json()['status'] == 'done'
    app.state.lease_manager.stop()
    kept.write_text(seen[0])                                       # what a crash while sending leaves
    n = len(inv.writes)
    _inv, app, client = _plant(tmp_path, inv=inv)
    r = _run(client, aid, press='press-0001')
    assert r.status_code == 409 and r.json()['code'] == 'unsure' and 'restarted' in r.json()['reason'] and len(inv.writes) == n


@needs_tc
@pytest.mark.parametrize('step', [86400, -86400])
def test_a_step_of_the_clock_moves_the_pause_with_the_lease(tmp_path, step):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    wall = {'t': ck.t}
    rt._clock = lambda: wall['t']                                  # the lease counts on the other clock
    app.state.quick_actions._clock = rt._clock
    rt.tick()
    wall['t'] += step
    ck.t += 1
    rt.tick()
    time.sleep(0.3)
    rt.tick()
    assert _one(client, aid)['state'] == 'active' and rt.owner_of('vfd1', 'run_at') is None and _freqs(drive)[-1] == 20
    left = rt.states[('comfort', 'vfd1')].paused_until - wall['t']
    assert 590 < left <= 660
    _expire(app)
    assert _one(client, aid)['state'] == 'idle' and _one(client, aid)['last']['status'] == 'done'


@needs_tc
def test_a_raw_write_over_an_active_action_is_seen(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    _run(client, aid)
    r = client.post('/api/devices/pv-u1/write', json={'address': RAW, 'value': 5000, 'data_type': 'uint16', 'force': True})
    assert r.status_code != 200 or _one(client, aid)['state'] != 'active', r.text


@needs_tc
def test_the_mirror_of_a_rule_names_a_run_only_while_it_has_one(tmp_path):
    app, client, rt, drive, ck, aid = _paused(tmp_path)
    st = next(s for s in rt.states.values() if s.paused_by)
    sent = json.loads(json.dumps(st.export_mirror(100.0)))
    b = type(st)(st.rule)
    b.import_mirror(sent, 5.0)
    assert b.paused_by == f'quick:{aid}' and (b.paused_until, b.paused_before) == (st.paused_until, st.paused_before)
    client.post(f'{URL}/{aid}/stop')
    b.import_mirror(st.export_mirror(100.0), 5.0)
    assert b.paused_by is None and b.paused_until is None and 'paused_by' not in st.export_mirror(100.0)
