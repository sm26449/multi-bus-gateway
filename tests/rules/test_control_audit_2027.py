# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The rule engine's findings of the outside audit of 2027-01-01 (FINDINGS, 3.120.1)."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from multibus.control.rules import RuleState, _schedule_entries, current_entry
from tests.rules.test_rules import _rule
from tests.rules.test_rules_api import OV, _feed, _Inverter, _Mqtt, _rule_app, needs_tc
from tests.rules.test_rules_arbiter import _drive_app
from tests.rules.test_rules_arbiter import _rule as _named
from tests.rules.test_rules_outcome_numbers import _post, _tick, plant  # noqa: F401 — a fixture
from tests.rules.test_rules_recheck import _busy, _drain, _fast  # noqa: F401 — a fixture
from tests.rules.test_rules_timers import _rule as _pump
from tests.rules.test_rules_trim import _rule as _trim

pytestmark = needs_tc


# ── a force ──

def _words(d):
    return [w for a, w in d.writes if a == 8192]


def test_a_forced_start_that_waited_for_its_whole_time_does_not_start_after_it(tmp_path):
    app, client, rt, d, ck = _drive_app(tmp_path)
    # never on its own: an hour of the day would be true for an hour a day
    body = _named('pump', 'schedule', 'weekday() > 7', 25, 0,
                  timing={'every_s': 5, 'debounce': 3, 'min_off_s': 30, 'min_interval_s': 0, 'reassert_s': 0})
    assert client.post('/api/rules', json=body).status_code == 200
    for t in range(1000, 1061, 5):
        ck.t = t
        _feed(app, ck, 'vfd1', {'frequency_command': d.mem[8450] / 100, 'command_word': d.mem[8192]})
        if t == 1020:
            assert client.post('/api/rules/pump/force', json={'value': 35, 'seconds': 15}).status_code == 200
        rt.tick(ck())
    assert d.mem[8193] != 3500 and [6] not in _words(d) and 6 not in _words(d)


def test_a_force_keeps_to_the_longest_run():
    s = RuleState(_pump({'max_on_s': 20, 'min_off_s': 10}))
    s.force({'value': 25}, until=500)
    runs = [(t, d.want['value']) for t in range(100, 190, 5)
            for d in [s.evaluate(t, True, .1, actual=25 if t > 100 else 0, actual_age_s=.1, actual_stale_s=60)] if d.action == 'run']
    assert runs[:2] == [(100, 25), (120, 0)]


def test_the_longest_run_does_not_wait_for_a_good_reading():
    s = RuleState(_pump({'max_on_s': 20, 'min_off_s': 10}, stale_after_s=60))
    assert s.evaluate(100, True, .1, actual=0, actual_age_s=.1, actual_stale_s=60).action == 'run'
    got = [(t, s.evaluate(t, None, None, actual=25, actual_age_s=.1, actual_stale_s=60)) for t in range(105, 131, 5)]
    assert next(t for t, d in got if d.action == 'run' and d.want['value'] == 0) == 120


# ── what counts as a reading ──

def test_rejected_jumps_do_not_keep_the_last_reading_fresh():
    s = RuleState(_rule(mode='armed', on_stale=0, signal_valid={'max_step': 5}))
    for i in range(100):
        d = s.evaluate(100 + 2 * i, 230 if i < 3 else [255, 265][i % 2], .1)
    assert s.state == 'stale' and d.want['value'] == 0
    for i in range(3):                                       # a pair that agrees: believed again
        d = s.evaluate(400 + 2 * i, 231, .1)
    assert s.state != 'stale'


def test_one_phase_that_jumps_is_guarded_though_the_oldest_reading_is_anothers(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    body = dict(OV, mode='armed', layer='safety', signal_valid={'min': 100, 'max': 350, 'max_step': 5},
                timing={**OV['timing'], 'debounce': 1})
    assert client.post('/api/rules', json=body).status_code == 200
    _feed(app, ck, 'pv-u1', {'voltage_l1_n': 230, 'voltage_l2_n': 230, 'voltage_l3_n': 230, 'power_limit_pct': 100, 'power_limit_enabled': 0})
    rt.tick(ck())
    ck.t += 2
    _feed(app, ck, 'pv-u1', {'voltage_l1_n': 260})           # the two others are not read again
    for _ in range(3):                                       # the same reading, however often it is looked at
        assert rt.tick(ck())[0]['action'] == 'ignored' and not inv.writes
        ck.t += 0.5
    _feed(app, ck, 'pv-u1', {'voltage_l1_n': 260})           # read again: real
    rt.tick(ck())
    assert inv.mem[40232] == 5000


def test_a_value_without_a_time_changes_nothing(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 100}, when='pv-u1.voltage_l1_n > 250', **{'else': {'params': {'value': 0}}}, on_stale=0)
    _tick(app, ck, rt, 100)
    was = list(inv.writes)
    _feed(app, ck, 'pv-u1', {'voltage_l1_n': 260, 'power_limit_pct': 0})
    del app.state.registry.ensure_store('pv-u1')[40080]['mono']
    assert rt.tick(ck())[0]['action'] == 'ignored' and inv.writes == was


def test_a_read_back_without_a_time_does_not_stand_for_the_first_write(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 0}, layer='safety')
    _feed(app, ck, 'pv-u1', {'power_limit_pct': 0, 'power_limit_enabled': 1})
    del app.state.registry.ensure_store('pv-u1')[40232]['mono']
    rt.tick(ck())
    assert inv.writes


def test_a_trim_waits_its_whole_time_again_after_a_stale_spell():
    r = _trim(timing={'every_s': 2, 'debounce': 2, 'for_s': 30, 'min_interval_s': 0}, stale_after_s=60, on_stale='safe')
    s = RuleState(r)
    kw = {'actual': 0, 'actual_age_s': .1, 'actual_stale_s': 60}
    s.evaluate(100, 800, .1, **kw)
    assert s.evaluate(170, None, None, **kw).state == 'stale'
    assert s.evaluate(180, 800, .1, **kw).action == 'hold'


# ── what is proof that the device holds it ──

def test_a_limit_is_not_confirmed_by_its_percentage_alone(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 0}, layer='safety')
    for t in range(20):
        _feed(app, ck, 'pv-u1', {'power_limit_pct': 0})
        d = rt.tick(ck())[0]
        ck.t += 2
        if t == 0:
            assert d['action'] == 'sweep' and not inv.writes
    assert inv.mem[40236] == 1                               # written after the wait


def test_the_tolerance_is_of_the_register_that_is_compared(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 25, 'revert_s': 0}, params={}, layer='safety',
          target={'device': 'pv-u1', 'command': 'power_limit', 'param': 'revert_s'})
    _feed(app, ck, 'pv-u1', {'power_limit_pct': 100, 'power_limit_enabled': 0, 'power_limit_revert_s': 1})
    rt.tick(ck())
    assert inv.mem[40232] == 2500 and inv.mem[40236] == 1


# ── who writes ──

def test_seconds_do_not_win_over_percent_on_a_lowest_wins_channel(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 25}, layer='safety')
    _tick(app, ck, rt, 100)
    low = dict(rt.raw['slot'], id='low', layer='optimize', then={'params': {'value': 100, 'revert_s': 0}},
               target={'device': 'pv-u1', 'command': 'power_limit', 'param': 'revert_s'})
    assert client.post('/api/rules', json=low).status_code == 200
    _tick(app, ck, rt, 25, 4)
    assert inv.mem[40232] == 2500 and rt.states[('low', 'pv-u1')].yielding_to == 'slot'


def test_a_write_the_rule_no_longer_asks_for_is_not_sent(plant):  # noqa: F811
    app, client, ck, rt, inv = plant
    _post(client, {'value': 100}, when='pv-u1.voltage_l1_n < 250', **{'else': {'params': {'value': 0}}}, layer='safety')
    hold = _busy(rt)
    try:
        for v in (230, 260):
            _feed(app, ck, 'pv-u1', {'voltage_l1_n': v, 'power_limit_pct': 50, 'power_limit_enabled': 1})
            rt.tick(ck())
            ck.t += 2
    finally:
        hold.set()
    _drain(rt)
    assert not inv.writes and rt.decisions['slot'][0].get('dropped') in (None, 'superseded')
    rt.tick(ck())
    _drain(rt)
    assert inv.mem[40232] == 0 and inv.mem[40236] == 1


def test_a_write_of_a_rule_that_let_go_meanwhile_is_not_sent(plant):  # noqa: F811
    """QUEUE-2: asked for 100 %, then for nothing (``else: null``), before its turn on the bus."""
    app, client, ck, rt, inv = plant
    _post(client, {'value': 100}, when='pv-u1.voltage_l1_n < 250', **{'else': None}, layer='safety')
    hold = _busy(rt)
    try:
        for v in (230, 260):
            _feed(app, ck, 'pv-u1', {'voltage_l1_n': v, 'power_limit_pct': 50, 'power_limit_enabled': 1})
            rt.tick(ck())
            ck.t += 2
    finally:
        hold.set()
    _drain(rt)
    assert rt.states[('slot', 'pv-u1')].want is None and not inv.writes
    _tick(app, ck, rt, 50, 2)                                  # it asks again: sent as ever
    assert inv.mem[40232] == 10000


def test_the_broker_neither_pauses_nor_forces_a_safety_rule(tmp_path):
    mq, inv = _Mqtt(), _Inverter()
    cfg, app, client, ck, rt = _rule_app(tmp_path, {'pv-u1': inv}, mqtt=mq, mode='armed')
    assert client.put('/api/rules/ov-inv1', json=dict(OV, mode='armed', layer='safety')).status_code == 200
    say = mq.topics['mbg/rules/ov-inv1/set']
    st = rt.states.setdefault(('ov-inv1', 'pv-u1'), RuleState(rt.rules['ov-inv1']))
    say(json.dumps({'override_s': 600}))
    say(json.dumps({'force': {'value': 100, 'seconds': 600}}))
    assert st.paused_until is None and st.forced is None
    say(json.dumps({'clamp': {'max': 60}}))                  # stricter: as before
    assert st.clamp['max'] == 60


def test_the_retained_state_is_right_again_after_the_broker_was_away(tmp_path):
    mq = _Mqtt()
    cfg, app, client, ck, rt = _rule_app(tmp_path, {'pv-u1': _Inverter()}, mqtt=mq, mode='armed')

    def step(v, n):
        for _ in range(n):
            _feed(app, ck, 'pv-u1', {'voltage_l1_n': v, 'voltage_l2_n': 230, 'voltage_l3_n': 230,
                                     'power_limit_pct': 50 if v > 250 else 100, 'power_limit_enabled': int(v > 250)})
            rt.tick(ck())
            ck.t += 2

    def last():
        return [json.loads(p)['state'] for t, p, _ in mq.sent if t == 'mbg/rules/ov-inv1/state'][-1]
    step(230, 5)
    assert last() == 'normal'
    mq.connected = False
    step(260, 5)
    mq.connected = True
    step(260, 2)
    assert last() == rt.live('ov-inv1')['state'] != 'normal'


# ── the clock ──

@pytest.mark.parametrize('utc, value', [
    ('2026-10-25T00:29', 20), ('2026-10-25T00:30', 0), ('2026-10-25T01:00', 0), ('2026-10-25T01:30', 0),      # the hour that comes twice
    ('2027-03-28T00:59', 20), ('2027-03-28T01:00', 0),                                                       # the hour that does not come
])
def test_a_schedule_over_the_change_of_the_clock(utc, value):
    days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
    entries = _schedule_entries([{'days': days, 'at': '02:00', 'value': 20}, {'days': days, 'at': '03:30', 'value': 0}])
    now = datetime.fromisoformat(utc + '+00:00').astimezone(ZoneInfo('Europe/Bucharest'))
    assert current_entry(entries, now)['value'] == value




def test_a_value_the_device_holds_is_not_sent_again_while_a_step_is_being_confirmed():
    """On the ticks that wait (debounce, for_s) the age of the read-back is not handed on: it was taken for an unknown
    one, and what the device held already went out once more after a restart."""
    s = RuleState(_rule(mode='armed'))
    s.paused_until = 120
    kw = dict(actual_stale_s=60)
    assert s.evaluate(100, 253.3, .5, wall=100, **kw).action == 'hold'                     # the fast step, paused
    d = s.evaluate(120, 251.9, .5, wall=120, actual=50.0, actual_age_s=3, **kw)
    assert d.want['value'] == 50 and 'debounce 1/3' in d.reason
    assert d.action != 'run' and 'already matches' in d.reason
    s = RuleState(_rule(mode='armed'))
    s.paused_until = 120
    s.evaluate(100, 253.3, .5, wall=100, **kw)
    assert s.evaluate(120, 251.9, .5, wall=120, actual=50.0, actual_age_s=None, **kw).action == 'run'     # of no age: it says nothing
