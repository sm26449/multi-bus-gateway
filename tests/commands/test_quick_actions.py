# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Quick actions (ADR-0080 B): one press is one run of an existing command or sequence, active is
what the lease says, and what cannot be kept true is refused at the save."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from multibus.control import quick_actions as qa
from multibus.control.commands import parse_command_def
from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _app, needs_tc
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _freqs, _rule
from tests.security.test_operator_role import _build_clients

URL = '/api/quick-actions'
LIMIT = {'device': 'pv-u1', 'command': 'power_limit', 'params': {'value': 0, 'revert_s': 0}}
NO_EXPORT = {'label': 'No export', 'icon': 'slash-circle', 'color': 'amber', 'target': LIMIT, 'duration_s': 60}
RAW = 40232                                            # WMaxLimPct, 10000 = 100 %


def _plant(tmp_path, **kw):
    inv = kw.pop('inv', None) or _Inverter(sf=-2)
    cfg, app, client = _app(tmp_path, {'pv-u1': inv, 'pv-u2': _Inverter(sf=-2)})
    return inv, app, client


def _make(client, **over):
    r = client.post(URL, json={**NO_EXPORT, **over})
    assert r.status_code == 200, r.text
    return r.json()['quick_action']['id']


def _one(client, aid):
    return client.get(f'{URL}/{aid}').json()


# ── the definition ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('over, word', [
    ({'label': ' '}, 'label'), ({'label': 'x' * 41}, 'label'), ({'color': '#ff0000'}, 'color'),
    ({'color': 'red;background:url(x)'}, 'color'), ({'icon': 'x" onclick="'}, 'icon'), ({'duration_s': 5}, 'duration_s'),
    ({'duration_s': 86401}, 'duration_s'), ({'duration_s': True}, 'duration_s'), ({'target': {'device': 'a'}}, 'target'),
    ({'target': {'device': 'a', 'command': 'b', 'sequence': 'c'}}, 'target'), ({'extra': 1}, 'extra'),
    ({'target': {'sequence': 's'}}, 'duration_s'), ({'pause_rules': True, 'duration_s': 0}, 'pause_rules'),
    ({'target': {**LIMIT, 'params': {'value': '1'}}}, 'target.params'), ({'id': 'order'}, 'id'), ({'confirm': 'no'}, 'confirm')])
def test_the_shape_is_checked_in_words(over, word):
    errs = qa.validate_quick_action({'id': 'a', **NO_EXPORT, **over})
    assert errs and any(e.startswith(word) for e in errs), errs
    assert qa.validate_quick_action({'id': 'a', **NO_EXPORT}) == []


def test_an_id_is_made_from_the_name():
    assert qa.id_for('Încarcă acum!', set()) == 'incarca-acum'
    assert qa.id_for('Charge', {'charge', 'charge-2'}) == 'charge-3'
    assert qa.id_for('Order', set()) == 'order-2' and qa.id_for('充電', set()) == 'action'


@needs_tc
def test_saving_writes_nothing_to_a_device(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    assert aid == 'no-export' and inv.writes == [] and app.state.lease_manager.snapshot() == []
    assert yaml.safe_load((tmp_path / 'quick_actions.yaml').read_text())['quick_actions'][0]['target'] == LIMIT
    assert client.post(URL, json={**NO_EXPORT, 'id': aid}).status_code == 422


@needs_tc
def test_it_is_on_the_dashboard_only_when_asked(tmp_path):
    inv, app, client = _plant(tmp_path)
    assert _one(client, _make(client))['dashboard'] is False
    assert _one(client, _make(client, label='Limit', dashboard=True))['dashboard'] is True


# ── what cannot be kept true is refused ──────────────────────────────────────

@needs_tc
@pytest.mark.parametrize('params, dur, word', [
    ({'value': 40, 'revert_s': 600}, 1800, 'drops the value by itself after 600 s'),
    ({'value': 40, 'revert_timeout': 600}, 1800, 'drops the value by itself after 600 s'),
    ({'value': 40, 'revert_s': 60}, 120, 'drops the value by itself after 60 s'),
    ({'value': 100, 'revert_s': 0}, 60, 'safe values'),
    ({'value': 101}, 0, 'above the maximum'), ({'valu': 1}, 0, 'unknown parameter')])
def test_a_time_that_would_not_be_true_is_refused_at_the_save(tmp_path, params, dur, word):
    inv, app, client = _plant(tmp_path)
    r = client.post(URL, json={**NO_EXPORT, 'target': {**LIMIT, 'params': params}, 'duration_s': dur})
    assert r.status_code == 422 and word in r.text, r.text


@needs_tc
def test_a_time_on_a_command_without_a_safe_value_is_refused(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    t = {'device': 'vfd1', 'command': 'set_frequency', 'params': {'value': 20}}
    client.put('/api/devices/vfd1/commands/set_frequency', json={'enabled': True})
    has = app.state.quick_actions.units(t)[0].real['def'].safe
    r = client.post(URL, json={'label': 'Slow', 'target': t, 'duration_s': 60})
    if not has:
        assert r.status_code == 422 and 'no safe value' in r.text
    assert client.put('/api/devices/vfd1/commands/set_frequency', json={'safe': {'value': 40}}).status_code == 200
    assert client.post(URL, json={'label': 'Slow', 'target': t, 'duration_s': 60, 'id': 'slow-2'}).status_code == 200


@needs_tc
@pytest.mark.parametrize('dur, own', [(1800, 1860), (86400, 0)])
def test_the_devices_own_timer_follows_the_duration(tmp_path, dur, own):
    """One time is given: the inverter's own return comes a minute after the lease, for a gateway
    that is down then; past what it can count (65535 s) the lease alone ends it."""
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target={**LIMIT, 'params': {'value': 0}}, duration_s=dur)
    assert _one(client, aid)['target']['params'] == {'value': 0}
    assert client.post(f'{URL}/{aid}/run', json={}).json()['status'] == 'done'
    assert (inv.mem[RAW], inv.mem[RAW + 2]) == (0, own)            # WMaxLimPct, WMaxLimPct_RvrtTms
    client.post(f'{URL}/{aid}/stop')
    assert (inv.mem[RAW], inv.mem[RAW + 2]) == (10000, 0)


# ── its end: the gateway restarts, the device is away, somebody else presses ──

@needs_tc
def test_a_clean_restart_writes_the_safe_value_and_nothing_goes_on(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    client.post(f'{URL}/{aid}/run', json={})
    app.state.lease_manager.stop()                                 # the shutdown's own call
    assert inv.mem[RAW] == 10000
    _inv, app, client = _plant(tmp_path, inv=inv)
    row = _one(client, aid)
    assert (row['state'], row['last'], inv.mem[RAW]) == ('idle', None, 10000)


@needs_tc
def test_after_a_crash_the_safe_value_is_written_at_the_start(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, duration_s=3600)
    client.post(f'{URL}/{aid}/run', json={})
    app.state.lease_manager.stop(revert_now=False)                 # the process is gone: nothing is returned
    assert inv.mem[RAW] == 0
    _inv, app, client = _plant(tmp_path, inv=inv)
    end = time.monotonic() + 15
    while (inv.mem[RAW] != 10000 or _one(client, aid)['state'] != 'idle') and time.monotonic() < end:
        time.sleep(0.05)
    assert inv.mem[RAW] == 10000 and _one(client, aid)['state'] == 'idle'


@needs_tc
def test_a_device_that_is_away_at_the_end_is_not_shown_ended_and_gets_its_safe_value_later(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    client.post(f'{URL}/{aid}/run', json={})
    lm = app.state.lease_manager
    inv.write_ok = False
    lease, = lm._leases.values()
    lease['expiry'] = 0
    lm._sweep()
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['returning'] is True and inv.mem[RAW] == 0
    inv.write_ok = True                                            # it is back; nobody presses anything
    end = time.monotonic() + 15
    while inv.mem[RAW] != 10000 and time.monotonic() < end:
        time.sleep(0.05)
    assert inv.mem[RAW] == 10000
    while _one(client, aid)['state'] != 'idle' and time.monotonic() < end:
        time.sleep(0.05)
    assert _one(client, aid)['state'] == 'idle' and lm.snapshot() == []


@needs_tc
def test_two_people_at_once_are_one_run_and_a_later_press_starts_the_time_again(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    q, raw = app.state.quick_actions, app.state.quick_action_store.load()[0]
    ready, out = threading.Barrier(2), []
    real = q.d.submit
    q.d = q.d._replace(submit=lambda *a, **k: (time.sleep(0.3), real(*a, **k))[1])

    def person(who):
        ready.wait(5)
        out.append(q.press(raw, press_id=f'press-of-{who}', who=who, ip='-'))
    both = [threading.Thread(target=person, args=(w,)) for w in ('ana', 'dan')]
    [t.start() for t in both]
    [t.join(10) for t in both]
    assert sorted((c, r['status']) for c, r in out) == [(200, 'done'), (409, 'sending')]
    assert len(app.state.lease_manager.snapshot()) == 1
    lease, = app.state.lease_manager._leases.values()
    lease['expiry'] -= 40                                          # 20 s left when somebody presses again
    assert client.post(f'{URL}/{aid}/run', json={'press': 'press-later'}).status_code == 200
    assert len(app.state.lease_manager.snapshot()) == 1 and _one(client, aid)['active']['remaining_s'] > 55


# ── a press ──────────────────────────────────────────────────────────────────

@needs_tc
def test_a_press_takes_the_lease_and_its_end_brings_the_safe_value_back(tmp_path):
    """The binding has no lease and the command no other time: the action's is the lease."""
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    r = client.post(f'{URL}/{aid}/run', json={'press': 'press-0001'})
    assert r.status_code == 200 and r.json()['status'] == 'done', r.text
    row = _one(client, aid)
    assert row['state'] == 'active' and 55 < row['active']['remaining_s'] <= 60 and inv.mem[RAW] == 0
    lease, = app.state.lease_manager._leases.values()
    lease['expiry'] = 0
    app.state.lease_manager._sweep()
    assert inv.mem[RAW] == 10000
    row = _one(client, aid)
    assert row['state'] == 'idle' and row['active'] is None


@needs_tc
def test_stop_writes_the_safe_value_now(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    assert client.post(f'{URL}/{aid}/stop').status_code == 409
    client.post(f'{URL}/{aid}/run', json={})
    app.state.ctx.config.security.allow_writes = False      # as at the end of a lease, it is not held back
    r = client.post(f'{URL}/{aid}/stop')
    assert r.status_code == 200 and r.json()['status'] == 'stopped' and inv.mem[RAW] == 10000
    assert {'quick action created', 'quick action stopped'} <= {x['action'] for x in app.state.audit_log.recent(50)}
    row = _one(client, aid)
    assert row['state'] == 'idle' and row['last']['status'] == 'stopped' and app.state.lease_manager.snapshot() == []


@needs_tc
def test_a_stop_the_device_does_not_confirm_is_not_called_stopped(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    client.post(f'{URL}/{aid}/run', json={})
    inv.write_ok = False
    r = client.post(f'{URL}/{aid}/stop')
    assert r.status_code == 502 and 'keeps trying' in r.json()['reason']
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['returning'] is True


@needs_tc
def test_the_same_press_twice_is_one_run_and_another_while_sending_is_refused(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    q = app.state.quick_actions
    go, sent, real = threading.Event(), [], q.d.submit

    def slow(*a, **k):
        sent.append(1)
        go.wait(10)
        return real(*a, **k)
    q.d = q.d._replace(submit=slow)
    out = {}
    t = threading.Thread(target=lambda: out.update(r=q.press(app.state.quick_action_store.load()[0], press_id='press-0001',
                                                             who='a', ip='-')))
    t.start()
    while not sent:
        time.sleep(0.01)
    assert _one(client, aid)['state'] == 'sending'
    for press in ('press-0001', 'press-0002'):
        r = client.post(f'{URL}/{aid}/run', json={'press': press})
        assert r.status_code == 409 and r.json()['status'] == 'sending'
    go.set()
    t.join(10)
    n = len(inv.writes)
    r = client.post(f'{URL}/{aid}/run', json={'press': 'press-0001'})
    assert r.status_code == 200 and r.json()['repeated'] is True and (len(sent), len(inv.writes)) == (1, n)
    assert client.post(f'{URL}/{aid}/run', json={'press': 'x'}).status_code == 422


@needs_tc
def test_a_failure_is_said_with_its_reason(tmp_path):
    inv, app, client = _plant(tmp_path, inv=_Inverter(sf=-2, model_id=7))
    aid = _make(client)
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.status_code >= 400 and r.json()['reason'] and r.json()['code'] == 'guard' and inv.writes == []
    row = _one(client, aid)
    assert row['state'] == 'failed' and row['last']['reason'] == r.json()['reason']
    app.state.quick_actions._clock = lambda: time.time() + qa.FAILED_SHOWN_S + 1
    assert _one(client, aid)['state'] == 'idle'


@needs_tc
def test_another_writer_ends_it_and_it_is_not_shown_active(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    client.post(f'{URL}/{aid}/run', json={})
    # an EMS renews the same command: the lease is its own now
    r = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 50, 'revert_s': 0, 'lease_s': 90})
    assert r.json()['lease_armed'] is True
    row = _one(client, aid)
    assert row['state'] == 'idle' and row['last']['status'] == 'taken_over'
    assert client.post(f'{URL}/{aid}/stop').status_code == 409 and inv.mem[RAW] == 5000


@needs_tc
def test_writes_off_and_a_dry_run(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    r = client.post(f'{URL}/{aid}/dry-run')
    assert r.status_code == 200 and r.json()['units'][0]['status'] == 'dry_run' and inv.writes == []
    assert _one(client, aid)['last'] is None
    app.state.ctx.config.security.allow_writes = False
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.status_code == 403 and 'Writes are disabled' in r.text and inv.writes == []


@needs_tc
def test_a_group_is_written_unit_by_unit_and_a_part_that_failed_is_named(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target={'endpoint': 'pv', 'group': 'inverters', 'command': 'power_limit',
                                'params': {'value': 0, 'revert_s': 0}})
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.json()['status'] == 'done' and sorted(_one(client, aid)['active']['units']) == ['pv-u1', 'pv-u2']
    assert client.post(f'{URL}/{aid}/stop').status_code == 200 and inv.mem[RAW] == 10000
    inv.mem[40227] = 7                                       # another model: its guard refuses
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.status_code == 200 and r.json()['status'] == 'failed' and r.json()['reason'].startswith('1 of 2 units: ')
    assert r.json()['reason'].endswith('(pv-u1)')
    row = _one(client, aid)
    assert row['state'] == 'active' and row['active']['units'] == ['pv-u2'] and row['last']['status'] == 'failed'


# ── rules on the same channel ────────────────────────────────────────────────

RUN_AT = {'device': 'vfd1', 'command': 'run_at', 'params': {'value': 20}}


@needs_tc
def test_an_armed_rule_is_named_and_paused_only_when_the_action_says_so(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    q = app.state.quick_actions
    q._clock = rt._clock
    assert client.post('/api/rules', json=_rule('comfort', 'schedule', ALWAYS, 30)).status_code == 200
    rt.tick()
    plain = _make(client, label='Slow', target=RUN_AT, duration_s=600)
    unit, = _one(client, plain)['plan']['units']
    assert [r['rule'] for r in unit['rules']] == ['comfort'] and unit['owner'] == 'comfort' and unit['lease_s'] == 600
    r = client.post(f'{URL}/{plain}/run', json={})
    assert r.status_code == 409 and "owned by rule 'comfort'" in r.json()['reason'] and r.json()['code'] == 'owned'
    pausing = _make(client, label='Slow, rule paused', target=RUN_AT, duration_s=600, pause_rules=True)
    ck.t += 600                                              # the channel's own protection is over
    r = client.post(f'{URL}/{pausing}/run', json={})
    assert r.json()['status'] == 'done', r.text
    assert _freqs(drive)[-1] == 20 and rt.owner_of('vfd1', 'run_at') is None
    ck.t += 30
    assert client.post(f'{URL}/{pausing}/stop').status_code == 200
    assert _freqs(drive)[-1] == 0 and rt.owner_of('vfd1', 'run_at') == 'comfort'      # its pause ended with it


@needs_tc
def test_a_press_that_failed_leaves_no_rule_paused(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.quick_actions._clock = rt._clock
    client.post('/api/rules', json=_rule('comfort', 'schedule', ALWAYS, 30))
    aid = _make(client, label='Slow', target=RUN_AT, duration_s=600, pause_rules=True)
    drive.write = lambda *a, **k: (False, 'timeout')
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.json()['status'] == 'failed' and rt.owner_of('vfd1', 'run_at') == 'comfort'


@needs_tc
def test_a_pause_set_by_somebody_else_meanwhile_stays(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.quick_actions._clock = rt._clock
    client.post('/api/rules', json=_rule('comfort', 'schedule', ALWAYS, 30))
    aid = _make(client, label='Slow', target=RUN_AT, duration_s=600, pause_rules=True)
    assert client.post(f'{URL}/{aid}/run', json={}).json()['status'] == 'done'
    assert rt.override('comfort', 3600) == []
    client.post(f'{URL}/{aid}/stop')
    assert rt.owner_of('vfd1', 'run_at') is None


@needs_tc
def test_a_safety_rule_refuses_the_press(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    aid = _make(client, label='Slow', target=RUN_AT, duration_s=600, pause_rules=True)
    client.post('/api/rules', json=_rule('hot', 'safety', ALWAYS, 0))
    rt.tick()
    n = len(drive.writes)
    r = client.post(f'{URL}/{aid}/run', json={})
    assert r.json()['code'] == 'safety'
    assert r.status_code == 409 and "safety rule 'hot'" in r.json()['reason'] and len(drive.writes) == n


@needs_tc
@pytest.mark.parametrize('break_it, code', [
    (lambda inv, app: setattr(inv, 'read_registers', lambda *a, **k: None), 'no_answer'),
    (lambda inv, app: setattr(inv, 'write_ok', False), 'write_failed'),
    (lambda inv, app: setattr(app.state.registry.find('pv-u1')[1], 'write_locked', True), 'locked'),
    (lambda inv, app: setattr(inv, 'write', lambda *a, **k: (True, None)), 'mismatch')])
def test_a_reason_has_a_code_the_page_says_in_its_language(tmp_path, break_it, code):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    break_it(inv, app)
    r = client.post(f'{URL}/{aid}/run', json={}).json()
    assert (r['status'], r['code']) == ('failed', code), r
    assert _one(client, aid)['last']['code'] == code


# ── what is gone, the list, a sequence ───────────────────────────────────────

@needs_tc
def test_an_action_whose_command_is_gone_stays_says_why_and_can_be_renamed(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    app.state.registry.find('pv-u1')[1].commands = []
    row = client.get(URL).json()['quick_actions'][0]
    assert row['problem']['code'] == 'command_off' and row['state'] == 'idle'
    assert client.post(f'{URL}/{aid}/run', json={}).status_code == 409 and inv.writes == []
    assert client.put(f'{URL}/{aid}', json={**NO_EXPORT, 'label': 'Renamed'}).status_code == 200
    r = client.put(f'{URL}/{aid}', json={**NO_EXPORT, 'duration_s': 90})
    assert r.status_code == 422 and 'not enabled' in r.text


@needs_tc
def test_the_order_is_the_whole_list_and_an_active_one_is_not_deleted(tmp_path):
    inv, app, client = _plant(tmp_path)
    a, b = _make(client, label='A'), _make(client, label='B')
    assert client.put(f'{URL}/order', json={'ids': [b]}).status_code == 422
    assert client.put(f'{URL}/order', json={'ids': [b, a]}).status_code == 200
    assert [x['id'] for x in client.get(URL).json()['quick_actions']] == [b, a]
    client.post(f'{URL}/{a}/run', json={})
    assert client.delete(f'{URL}/{a}').status_code == 409
    assert client.put(f'{URL}/{a}', json={**NO_EXPORT, 'label': 'A', 'duration_s': 90}).status_code == 409
    client.post(f'{URL}/{a}/stop')
    assert client.delete(f'{URL}/{a}').status_code == 200 and client.get(f'{URL}/{a}').status_code == 404


@needs_tc
def test_a_file_that_cannot_be_read_is_not_written_over(tmp_path):
    inv, app, client = _plant(tmp_path)
    (tmp_path / 'quick_actions.yaml').write_text('quick_actions: [')
    assert client.get(URL).json()['error']
    assert client.post(URL, json=NO_EXPORT).status_code == 409
    assert (tmp_path / 'quick_actions.yaml').read_text() == 'quick_actions: ['


@needs_tc
def test_a_sequence_is_active_while_it_runs_and_stop_cancels_it(tmp_path):
    inv, app, client = _plant(tmp_path)
    client.post('/api/sequences', json={'id': 'wait', 'label': 'Wait', 'steps': [{'wait_s': 30}]})
    aid = _make(client, label='Wait', target={'sequence': 'wait'}, duration_s=0)
    assert _one(client, aid)['plan']['steps'] == 1
    assert client.post(f'{URL}/{aid}/run', json={}).json()['status'] == 'started'
    row = _one(client, aid)
    assert row['state'] == 'active' and (row['active']['step'], row['active']['steps']) == (1, 1)
    assert client.post(f'{URL}/{aid}/stop').status_code == 200
    end = time.monotonic() + 8
    while _one(client, aid)['state'] != 'idle' and time.monotonic() < end:
        time.sleep(0.05)
    assert _one(client, aid)['last']['status'] == 'stopped'
    client.delete('/api/sequences/wait')
    assert _one(client, aid)['problem']['code'] == 'no_sequence'


@needs_tc
def test_the_targets_are_only_what_is_enabled(tmp_path):
    inv, app, client = _plant(tmp_path)
    t = client.get(f'{URL}/targets').json()
    assert [d['device'] for d in t['devices']] == ['pv-u1', 'pv-u2'] and t['groups'][0]['units'] == 2
    pl = next(c for c in t['devices'][0]['commands'] if c['name'] == 'power_limit')
    assert pl['params']['value']['max'] == 100 and pl['safe']['value'] == 100
    app.state.registry.find('pv-u1')[1].commands = []


@needs_tc
def test_an_administrator_defines_an_operator_presses_a_viewer_looks(tmp_path):
    c = _build_clients(tmp_path)
    for who in (c.op, c.viewer):
        assert who.post(URL, json=NO_EXPORT).status_code == 403
        assert who.put(f'{URL}/order', json={'ids': []}).status_code == 403
        assert who.delete(f'{URL}/x').status_code == 403 and who.put(f'{URL}/x', json={}).status_code == 403
        assert who.get(URL).status_code == 200
    for what in ('run', 'stop', 'dry-run'):
        assert c.viewer.post(f'{URL}/x/{what}', json={}).status_code == 403
    assert c.op.post(f'{URL}/x/stop').status_code == 404       # past the role: there is no such action
    assert c.op.post(f'{URL}/x/dry-run').status_code == 404


# ── what it came to: what the device has, never what was sent ────────────────

def _reads(app, value, age):
    """The next reading of the limit, ``age`` seconds old."""
    for at, name, v in ((RAW, 'power_limit_pct', value), (RAW + 4, 'power_limit_enabled', int(value < 100))):      # the command is checked by both
        app.state.registry.ensure_store('pv-u1')[at] = {'value': v, 'name': name, 'timestamp': 'x', 'ts': time.time() - age,
                                                        'mono': time.monotonic() - age, 'interval': 5}


def _later(app, s):
    """As if the last press, stop or end had been ``s`` seconds earlier."""
    a = app.state.quick_actions
    for x in a._last.values():
        x['at'] -= s
    for k in a._ended:
        a._ended[k] -= s


@needs_tc
def test_after_a_stop_it_says_when_and_what_the_device_was_read_to_have(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    assert _one(client, aid)['readback'] is None
    client.post(f'{URL}/{aid}/run', json={})
    _reads(app, 0, 1)
    _later(app, 20)
    rb = _one(client, aid)['readback']
    assert rb['what'] == 'active' and rb['units'][0]['ok'] is True and rb['units'][0]['params'][0]['value'] == 0
    client.post(f'{URL}/{aid}/stop')
    rb = _one(client, aid)['readback']                           # the last reading is from before the stop
    assert (rb['what'], rb['units'][0]['ok'], rb['units'][0]['why']) == ('stopped', None, 'wait')
    _later(app, 20)
    _reads(app, 100, 1)
    rb = _one(client, aid)['readback']
    assert rb['units'][0]['ok'] is True and rb['units'][0]['value'] == 100 and abs(rb['at'] - (time.time() - 20)) < 5
    _reads(app, 40, 1)
    rb = _one(client, aid)['readback']
    assert (rb['units'][0]['ok'], rb['units'][0]['value'], rb['units'][0]['plain']) == (False, 40, True)
    _later(app, 80)
    _reads(app, 100, 200)
    assert _one(client, aid)['readback']['units'][0]['why'] == 'silent'
    _later(app, 600)
    assert _one(client, aid)['readback'] is None


@needs_tc
def test_one_whose_time_is_over_says_so_and_a_new_press_starts_again(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client)
    client.post(f'{URL}/{aid}/run', json={})
    lease, = app.state.lease_manager._leases.values()
    lease['expiry'] = 0
    app.state.lease_manager._sweep()
    assert _one(client, aid)['readback']['what'] == 'ended'
    client.post(f'{URL}/{aid}/run', json={})
    assert _one(client, aid)['readback']['what'] == 'active'


@needs_tc
def test_one_without_an_end_says_when_it_was_sent(tmp_path):
    inv, app, client = _plant(tmp_path)
    aid = _make(client, target={**LIMIT, 'params': {'value': 100, 'revert_s': 0}}, duration_s=0)
    client.post(f'{URL}/{aid}/run', json={})
    rb = _one(client, aid)['readback']
    assert rb['what'] == 'sent' and rb['units'][0]['params'][0]['value'] == 100


@needs_tc
def test_what_was_confirmed_at_the_press_is_not_what_the_device_has(tmp_path):
    """Q01: once its readings are old, the press speaks with its own time and gives no value."""
    inv, app, client = _plant(tmp_path)
    aid = _make(client, duration_s=900)
    client.post(f'{URL}/{aid}/run', json={})
    u, = _one(client, aid)['readback']['units']
    assert (u['ok'], u['why'], u['value']) == (None, 'wait', None) and abs(u['confirmed_at'] - time.time()) < 5
    _later(app, 300)
    _reads(app, 40, 1)
    u, = _one(client, aid)['readback']['units']
    assert (u['ok'], u['value']) == (False, 40)
    _reads(app, 40, 200)
    u, = _one(client, aid)['readback']['units']
    assert (u['ok'], u['why'], u['value'], u['age_s']) == (None, 'silent', None, None) and abs(u['confirmed_at'] - (time.time() - 300)) < 5


@pytest.mark.parametrize('freq, word, ok, why, value', [
    ((34.96, 1), (6, 1), True, None, 34.96), ((34.96, 99), (6, 1), None, 'silent', None), ((35, 1), (None, None), None, 'silent', 35),
    ((35, 1), (1, 1), False, None, 1), ((42, 1), (6, 99), False, None, 42), ((35, 99), (6, 99), None, 'silent', None)])
def test_every_reading_of_the_check_counts(freq, word, ok, why, value):
    """Q01: the Delta's run_at is checked by two readings; one that is missing or old makes it not known,
    while a fresh one that does not agree is still said."""
    spec = json.loads((Path(qa.__file__).parents[1] / 'device_templates' / 'delta_vfd_el.json').read_text())['device_template']['commands']['run_at']
    cmd = parse_command_def('run_at', spec)
    got = {'frequency_command': freq, 'command_word': word}
    a = qa.QuickActions(SimpleNamespace(read=lambda _d, f: (*got[f], 30)))
    row = a._has(qa.Unit(SimpleNamespace(id='pump'), None, {'def': cmd}, {'def': cmd}, {'value': 35}, {}), {'value': 35}, 600)
    assert (row['ok'], row['why'], row['value']) == (ok, why, value)
