# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0082 D: a switch can pause the rules on its setting for a known time. It has no lease, so the
pause ends at its own time, and nothing that goes wrong leaves a rule paused."""
import json
import threading
import time

import pytest

from multibus.control.quick_actions import validate_quick_action
from multibus.control.quick_mqtt import QuickMqtt
from tests.commands.test_commands_api import needs_tc
from tests.commands.test_quick_actions import RUN_AT, URL, _make, _one
from tests.commands.test_quick_actions_review import _again, _run
from tests.commands.test_quick_switch_mqtt import Broker
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _freqs, _rule

SW = {'label': 'Pump', 'type': 'switch', 'duration_s': 0, 'target': RUN_AT, 'off': {'params': {'value': 0}},
      'state': {'field': 'output_frequency', 'on': 20}}
KEY = ('comfort', 'vfd1')


def _switch(tmp_path, pause=3600, press=True, layer='schedule', **over):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.quick_actions._clock = rt._clock
    assert client.post('/api/rules', json=_rule('comfort', layer, ALWAYS, 30)).status_code == 200
    rt.tick()
    aid = _make(client, **{**SW, 'pause_s': pause, **over})
    ck.t += 600
    if press:
        r = _run(client, aid, do='on')
        assert r.json()['status'] == 'done', r.text
    return app, client, rt, drive, ck, aid


@pytest.mark.parametrize('over, word', [({'pause_s': 30}, 'pause_s: 60..86400'), ({'pause_s': True}, 'pause_s'), ({'pause_s': 1.5}, 'pause_s'),
                                        ({'pause_s': 90000}, 'pause_s'), ({'pause_s': 60, 'type': 'button', 'off': None, 'state': None}, 'only a switch')])
def test_the_time_of_the_pause_is_checked_in_words(over, word):
    raw = {k: v for k, v in {'id': 'a', **SW, **over}.items() if v is not None}
    assert any(word in e for e in validate_quick_action(raw)), validate_quick_action(raw)
    assert validate_quick_action({'id': 'a', **SW, 'pause_s': 60}) == [] == validate_quick_action({'id': 'a', **SW, 'pause_s': 0})


@needs_tc
def test_without_a_pause_the_rule_refuses_and_with_one_the_switch_is_obeyed(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, 0, press=False)
    r = _run(client, aid, do='on')
    assert r.status_code == 409 and r.json()['code'] == 'owned'
    assert client.put(f'{URL}/{aid}', json={**SW, 'pause_s': 3600}).status_code == 200
    assert _run(client, aid, do='on').json()['status'] == 'done' and _freqs(drive)[-1] == 20
    a = _one(client, aid)
    assert a['holding']['rules'] == ['comfort'] and a['holding']['remaining_s'] == 3600 and a['plan']['pause_s'] == 3600
    assert rt.owner_of('vfd1', 'run_at') is None


@needs_tc
def test_the_rule_decides_again_when_the_time_is_over_and_writes_what_it_wants(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    ck.t += 3590
    rt.tick()
    assert _freqs(drive)[-1] == 20 and rt.owner_of('vfd1', 'run_at') is None
    for _ in range(4):
        ck.t += 20
        rt.tick()
        time.sleep(0.2)                                       # the drive answers in its own lane
    assert rt.owner_of('vfd1', 'run_at') == 'comfort' and _freqs(drive)[-1] == 30 and _one(client, aid)['holding'] is None


@needs_tc
def test_the_other_way_starts_the_time_again(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    ck.t += 3000
    assert _run(client, aid, do='off').json()['status'] == 'done'
    assert _freqs(drive)[-1] == 0 and _one(client, aid)['holding']['remaining_s'] == 3600


@needs_tc
def test_stop_gives_the_rules_back_and_writes_nothing(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    n = len(drive.writes)
    r = client.post(f'{URL}/{aid}/stop')
    assert r.status_code == 200 and r.json()['status'] == 'resumed' and len(drive.writes) == n
    assert rt.states[KEY].after_hold                                                  # the rule asks for its own at its next turn
    assert rt.owner_of('vfd1', 'run_at') == 'comfort' and _one(client, aid)['holding'] is None
    assert client.post(f'{URL}/{aid}/stop').status_code == 409                      # nothing is held any more


@needs_tc
def test_a_press_that_was_not_done_changes_no_pause(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    real, drive.write = drive.write, lambda *a, **k: (False, 'timeout')
    assert _run(client, aid, do='on').json()['status'] == 'failed'
    assert rt.owner_of('vfd1', 'run_at') == 'comfort'                               # none that was not there
    drive.write = real
    assert _run(client, aid, do='on').json()['status'] == 'done'
    until, ck.t = rt.states[KEY].paused_until, ck.t + 60
    drive.write = lambda *a, **k: (False, 'timeout')
    assert _run(client, aid, do='off').json()['status'] == 'failed'
    assert rt.states[KEY].paused_until == until                                     # and the one before goes on
    drive.write = real
    app.state.ctx.config.get_device('vfd1').write_locked = True
    assert _run(client, aid, do='off').json()['status'] == 'failed'
    assert rt.states[KEY].paused_until == until

@needs_tc
@pytest.mark.parametrize('how', ['delete', 'change', 'rename', 'restore', 'import'])
def test_a_switch_that_is_gone_or_changed_holds_no_rule(tmp_path, how):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    if how == 'delete':
        assert client.delete(f'{URL}/{aid}').status_code == 200
    elif how == 'import':
        with app.state.quick_actions.replacing('import'):
            pass
    elif how == 'restore':
        (tmp_path / 'quick_actions.yaml').write_text('quick_actions: []')
        app.state.quick_actions.tidy()
    else:
        over = {'pause_s': 600} if how == 'change' else {'label': 'Pump 2', 'pause_s': 3600}
        assert client.put(f'{URL}/{aid}', json={**SW, **over}).status_code == 200
    assert rt.owner_of('vfd1', 'run_at') == (None if how == 'rename' else 'comfort')


@needs_tc
def test_a_restart_keeps_the_pause_to_its_end_and_its_file_says_what_was_there_without_it(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    until = rt.states[KEY].paused_until
    app.state.lease_manager.stop()
    rec = next(v for k, v in json.loads((tmp_path / 'rules_state.json').read_text()).items() if k.startswith('comfort'))
    assert rec['paused_until'] is None and rec['action_pause'][1] == f'quickhold:{aid}'
    app2, c2 = _again(app, drive, rt)
    app2.state.quick_actions._clock = rt._clock
    app2.state.quick_actions.tidy()
    rt2 = app2.state.rules_runtime
    assert rt2.states[KEY].paused_until == until and rt2.owner_of('vfd1', 'run_at') is None and _one(c2, aid)['holding']['rules'] == ['comfort']


@needs_tc
def test_a_pause_a_person_sets_meanwhile_is_theirs(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    assert rt.override('comfort', 7200) == []
    assert client.post(f'{URL}/{aid}/stop').status_code == 409
    assert rt.owner_of('vfd1', 'run_at') is None


@needs_tc
def test_a_safety_rule_is_never_paused_by_a_switch(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False, layer='safety')
    n = len(drive.writes)
    r = _run(client, aid, do='on')
    assert r.status_code == 409 and r.json()['code'] == 'safety' and len(drive.writes) == n and rt.states[KEY].paused_until is None


@needs_tc
def test_over_mqtt_the_pause_is_told_once_and_stop_ends_it(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False, mqtt=True)
    b = Broker()
    m = QuickMqtt(app.state.quick_actions, app.state.quick_action_store.load, lambda: b, lambda: None)
    m.sync()
    m.take(aid, 'ON')
    m.tick()
    topic = f'mbg/actions/{aid}/state'
    said = json.loads(b.kept[topic])
    assert said['rules_paused'] == ['comfort'] and said['rules_paused_until'] == round(ck.t + 3600)
    n = len([1 for t, _p, _r in b.out if t == topic])
    ck.t += 5
    m.tick()
    assert len([1 for t, _p, _r in b.out if t == topic]) == n                       # time that passes is no news
    m.take(aid, 'STOP')
    m.tick()
    assert b.results()[-1]['status'] == 'resumed' and 'rules_paused' not in json.loads(b.kept[topic])


@needs_tc
def test_the_check_names_the_rules_it_could_pause(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    assert client.post(f'{URL}/check', json=SW).json()['rules'] == ['comfort']


TIMES = {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 1800, 'min_on_s': 1200, 'min_off_s': 900, 'max_on_s': 3600}


def _pump(tmp_path, pause):
    """A rule with the on/off times of a heat pump, that wants it on."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    app.state.quick_actions._clock = rt._clock
    r = client.post('/api/rules', json=_rule('comfort', 'optimize', ALWAYS, 30, timing=TIMES, on_disable='hold', off_value=0))
    assert r.status_code == 200, r.text
    rt.tick()
    time.sleep(0.2)
    rt.tick()
    return app, client, rt, drive, ck, _make(client, **{**SW, 'pause_s': pause})


def _go_on(rt, ck, drive, seconds, step=30):
    """(after, value) of every write while the time passes."""
    out, n, t0 = [], len(_freqs(drive)), ck.t
    while ck.t - t0 < seconds:
        ck.t += step
        rt.tick()
        time.sleep(0.02)
        out += [(ck.t - t0, v) for v in _freqs(drive)[n:]]
        n = len(_freqs(drive))
    return out


@needs_tc
def test_the_longest_run_is_counted_from_the_start_the_switch_gave(tmp_path):
    app, client, rt, drive, ck, aid = _pump(tmp_path, 60)
    _go_on(rt, ck, drive, 3000)
    assert _run(client, aid, do='off').json()['status'] == 'done'
    for _ in range(19):                                                             # held off past the rule's own hour
        ck.t += 50
        assert _run(client, aid, do='off').json()['status'] == 'done'
        rt.tick()
    assert _run(client, aid, do='on').json()['status'] == 'done'
    assert not [w for w in _go_on(rt, ck, drive, 1190, 10) if w[1] == 0]            # it was stopped after 60 s; min_on_s is 1200


@needs_tc
@pytest.mark.parametrize('restarted', [True, False])
def test_after_a_pause_the_longest_run_is_that_of_the_motor(tmp_path, restarted):
    """QS-22: a person pauses the rule and stops and starts the motor, or leaves it running."""
    app, client, rt, drive, ck, _aid = _pump(tmp_path, 60)
    _go_on(rt, ck, drive, 3000)
    assert rt.override('comfort', 1800, who='x') == []
    cmd = '/api/devices/vfd1/commands/run_at'
    if restarted:
        assert client.post(cmd, json={'value': 0, 'lease_s': 0}).status_code == 200
        _go_on(rt, ck, drive, 1000)
        assert rt.override('comfort', 1800, who='x') == []
        assert client.post(cmd, json={'value': 30, 'lease_s': 0}).status_code == 200
    assert not _go_on(rt, ck, drive, 1750)                                          # paused: nothing is written
    stops = [at for at, v in _go_on(rt, ck, drive, 3000) if v == 0]
    if restarted:                                                                   # an hour from the start it had
        assert stops and 3600 - 1750 - 60 <= stops[0] <= 3600 - 1750 + 120, stops
    else:                                                                           # past its hour already: at once
        assert stops and stops[0] <= 150, stops


@needs_tc
def test_a_stop_as_long_as_the_pause_is_not_waited_for_again(tmp_path):
    app, client, rt, drive, ck, aid = _pump(tmp_path, 3600)
    _go_on(rt, ck, drive, 1500)
    assert _run(client, aid, do='off').json()['status'] == 'done'
    assert [w for w in _go_on(rt, ck, drive, 3720)] == [(3600, 30.0)]


@needs_tc
@pytest.mark.parametrize('how', ['stop', 'time'])
def test_the_shortest_stop_is_kept_when_the_rule_comes_back(tmp_path, how):
    app, client, rt, drive, ck, aid = _pump(tmp_path, 60)
    _go_on(rt, ck, drive, 1500)
    assert _run(client, aid, do='off').json()['status'] == 'done'
    if how == 'stop':
        assert client.post(f'{URL}/{aid}/stop').json()['status'] == 'resumed'
    assert _go_on(rt, ck, drive, 990) == [(900, 30.0)]


@needs_tc
def test_two_switches_on_one_setting_have_each_their_own_time(tmp_path):
    app, client, rt, drive, ck, a = _switch(tmp_path)
    b = _make(client, **{**SW, 'label': 'Short', 'pause_s': 60})
    assert _run(client, b, do='on').json()['status'] == 'done'
    assert _one(client, a)['holding']['remaining_s'] == 3600 and _one(client, b)['holding']['remaining_s'] == 60
    assert client.post(f'{URL}/{a}/stop').json()['status'] == 'resumed'
    assert rt.owner_of('vfd1', 'run_at') is None
    ck.t += 61
    assert rt.owner_of('vfd1', 'run_at') == 'comfort'


@needs_tc
def test_a_rule_of_several_devices_waits_only_where_the_switch_writes(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    from multibus.control.rules import RuleState
    rt.states[('comfort', 'other')] = RuleState(rt.rules['comfort'])
    assert _run(client, aid, do='on').json()['status'] == 'done'
    assert rt.states[KEY].paused_until and rt.states[('comfort', 'other')].paused_until is None


@needs_tc
def test_a_problem_does_not_hide_the_pause(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path)
    assert client.put('/api/devices/vfd1/commands/run_at', json={'enabled': False}).status_code == 200
    a = _one(client, aid)
    assert a['problem'] and a['holding']['rules'] == ['comfort']
    assert client.post(f'{URL}/{aid}/stop').json()['status'] == 'resumed'


@needs_tc
def test_a_write_that_ends_after_its_wait_leaves_no_pause(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    q, go, real, asked = app.state.quick_actions, threading.Event(), rt.safety_holder, []

    def holder(*a):
        asked.append(1)
        if len(asked) > 1:
            go.wait(8)                                                              # somebody else has the bus
        return real(*a)
    rt.safety_holder = holder
    q.d = q.d._replace(wait=lambda job: (504, {'status': 'error', 'reason': 'still running'}))
    drive.write = lambda *a, **k: (False, 'timeout')
    q.press(app.state.quick_action_store.load()[0], press_id=None, who='x', ip='-', do='off')
    go.set()
    time.sleep(1)
    assert len(asked) > 1 and rt.states[KEY].paused_until is None


@needs_tc
def test_the_end_of_a_stopped_press_keeps_the_pause_of_the_next(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    q, raw = app.state.quick_actions, app.state.quick_action_store.load()[0]
    gate, hit, real, out, wait = threading.Event(), threading.Event(), drive.write, {}, q.d.wait

    def write(*a, **k):
        hit.set()
        gate.wait(8)
        return real(*a, **k)

    def slow(job):
        got = wait(job)
        if threading.current_thread().name == 'on':
            time.sleep(1)                                                           # the other unit of a group
        return got
    drive.write, q.d = write, q.d._replace(wait=slow)
    ts = {do: threading.Thread(target=lambda do=do: out.update({do: q.press(raw, press_id=None, who='x', ip='-', do=do)[1]}), name=do) for do in ('on', 'off')}
    ts['on'].start()
    assert hit.wait(5)
    q.stop(raw, who='x')
    ts['off'].start()
    time.sleep(0.2)
    gate.set()
    for t in ts.values():
        t.join(10)
    assert out['off']['status'] == 'done' and rt.states[KEY].paused_until


@needs_tc
def test_a_stop_over_mqtt_right_after_a_press_has_the_last_word(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, mqtt=True)
    q, b = app.state.quick_actions, Broker()
    m = QuickMqtt(q, app.state.quick_action_store.load, lambda: b, lambda: None)
    m.sync()
    real = q.press

    def slow(*a, **k):
        time.sleep(0.4)
        return real(*a, **k)
    q.press = slow
    m._heard(aid, 'OFF')
    m._heard(aid, 'STOP')
    end = time.monotonic() + 8
    while m._turns and time.monotonic() < end:
        time.sleep(0.05)
    assert rt.states[KEY].paused_until is None and b.results()[-1]['status'] in ('stopped', 'resumed')


def _alone(**over):
    from multibus.control.rules import RuleState, parse_rule_def
    r = parse_rule_def(_rule('c', 'optimize', 'a.b > 1', 1, 0, stale_after_s=60, off_value=0,
                             timing={'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 1800}, **over))
    r.tolerance = 0.4
    st = RuleState(r)
    st.evaluate(1000, True, 1, wall=1000)
    st.paused_until, st.paused_by = 5000, 'quickhold:x'
    st.evaluate(4990, True, 1, actual=1, actual_age_s=1, actual_stale_s=60, wall=4990)
    return st


def test_a_reading_from_before_the_switch_wrote_proves_nothing():
    st = _alone()
    assert st.evaluate(5001, True, 1, actual=1, actual_age_s=20, actual_stale_s=60, wall=5001).action == 'run'


def test_a_blind_rule_told_to_hold_does_not_write_the_moment_the_pause_ends():
    st = _alone(on_stale='hold')
    assert st.evaluate(5001, True, 4001, actual=0, actual_age_s=1, actual_stale_s=60, wall=5001).action != 'run'
    assert st.evaluate(6802, True, 5802, actual=0, actual_age_s=1, actual_stale_s=60, wall=6802).action != 'run'       # nor before the drift's own time
    assert st.evaluate(6810, True, 1, actual=0, actual_age_s=1, actual_stale_s=60, wall=6810).action == 'run'          # it sees again


def test_a_pause_of_a_person_over_the_switchs_ends_the_same_way():
    st = _alone()
    st.after_hold, st.paused_by, st.paused_until = True, None, 6000
    assert st.evaluate(5900, True, 1, actual=0, actual_age_s=1, actual_stale_s=60, wall=5900).action == 'hold'
    assert st.evaluate(6001, True, 1, actual=0, actual_age_s=1, actual_stale_s=60, wall=6001).action == 'run'


class _Channel:
    def __init__(self, on, on_since=None, off_since=None):
        self.on, self.on_since, self.off_since = on, on_since, off_since


def _timed(channel, wrote=None):
    from multibus.control.rules import RuleState, parse_rule_def
    r = parse_rule_def(_rule('c', 'optimize', 'a.b > 1', 1, 0, stale_after_s=60, off_value=0, timing={**TIMES, 'min_on_s': 0}))
    r.tolerance = 0.4
    st = RuleState(r)
    st.channel = lambda: channel
    st.evaluate(1000, True, 1, wall=1000)
    st.paused_until, st.paused_by = 2060, 'quickhold:x'
    if wrote is not None:
        st.note_switch({'value': wrote}, 2000)
    st.evaluate(2000, True, 1, actual=1, actual_age_s=1, actual_stale_s=60, wall=2000)
    return st


def _runs(st, start, end, held):
    out = []
    for t in range(start, end, 10):
        d = st.evaluate(t, True, 1, actual=held, actual_age_s=0, actual_stale_s=60, wall=t)
        if d.action == 'run' and d.want['value'] != held:
            held = d.want['value']
            out.append((t, held))
    return out


@pytest.mark.parametrize('channel, wrote, first', [(_Channel(True, 2000), 1, (5600, 0)), (_Channel(None), 1, (4600, 0)), (_Channel(None), 0, (2900, 1)), (_Channel(None), None, (4600, 0))],
                         ids=['the channel says on', 'by the value, on since the rule', 'by the value, off', 'not told'])
def test_the_times_go_on_also_when_the_command_does_not_say_what_is_on(channel, wrote, first):
    assert _runs(_timed(channel, wrote), 2070, 7000, 1 if wrote is None else wrote)[0] == first


def test_a_partner_that_takes_over_just_after_the_pause_knows_what_was_found():
    from multibus.control.rules import RuleState
    channel = _Channel(False, None, 2000)
    st = _timed(channel)
    assert st.evaluate(2070, True, 1, actual=0, actual_age_s=1, actual_stale_s=60, wall=2070).action == 'hold'
    b = RuleState(st.rule)
    b.channel = lambda: channel
    b.import_mirror(json.loads(json.dumps(st.export_mirror(2070))), 2070)
    assert _runs(b, 2080, 7000, 0) == [(2900, 1), (6500, 0)]
    assert 'switch' not in RuleState(st.rule).export_mirror(0)                       # nothing new for any other rule


@needs_tc
def test_a_second_stop_writes_nothing_either(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    assert client.put('/api/devices/vfd1/commands/run_at', json={'enabled': True, 'safe': {'value': 0}, 'lease_s': 600}).status_code == 200
    assert _run(client, aid, do='on').json()['status'] == 'done'
    n = len(drive.writes)
    assert client.post(f'{URL}/{aid}/stop').json()['status'] == 'resumed'
    assert client.post(f'{URL}/{aid}/stop').status_code == 409 and len(drive.writes) == n


@needs_tc
def test_a_stop_while_the_device_is_asked_what_it_holds_leaves_no_pause(tmp_path, monkeypatch):
    from multibus.control.command_transport import ModbusCommandTransport
    app, client, rt, drive, ck, aid = _switch(tmp_path, press=False)
    hit = []

    def held(self, ctx):
        if not hasattr(ctx.get('id'), 'stopped'):
            return None
        hit.append(app.state.quick_actions.stop({'id': aid, **SW, 'pause_s': 3600}, who='x'))
        return {'command': ctx['cmd'].name, 'params': dict(ctx['norm']), 'status': 'success', 'already_set': True, 'frames_sent': 0, 'before': {}, 'after': {}}
    monkeypatch.setattr(ModbusCommandTransport, 'already_set', held)
    _run(client, aid, do='on')
    time.sleep(0.3)
    assert hit and rt.states[KEY].paused_until is None


@needs_tc
def test_a_pause_that_ran_out_under_a_longer_one_is_not_forgotten(tmp_path):
    app, client, rt, drive, ck, aid = _switch(tmp_path, 60)
    rt.override('comfort', 600, via='sequence:s')
    ck.t += 300
    rt.tick()
    rt.lift_pauses('sequence:s')
    assert _go_on(rt, ck, drive, 60)[0][1] == 30
