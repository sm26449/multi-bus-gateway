# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The operator's ceiling on a rule: once accepted, the next evaluation keeps
to it, whether the value above it was held, waiting or refused (CLAMP-1), and a
command already queued above it is not written (CLAMP-2)."""
import random

import pytest

from multibus import rules as engine
from multibus.rules import STALE, RuleState, Unlike
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_ov_tuning_identity import SHAPES, WALL0, _bound, _signal
from tests.rules.test_rules_api import _feed
from tests.rules.test_rules_listed_values import TRIM, listed  # noqa: F401 — a fixture
from tests.rules.test_rules_recheck import (EMERG, WARN, _busy, _cap, _decide, _drain, _fast, _last,  # noqa: F401
                                            _limits, _plant)
from tests.rules.test_rules_trim import _Clock, _rule as _trim


def _state(raw):
    return RuleState(_bound(engine, raw))


class _Run:
    """One sample every 5 s, the read-back following what was sent."""

    def __init__(self, st, actual=None):
        self.st, self.t, self.actual = st, 0.0, actual

    def feed(self, *samples):
        out = []
        for v in samples:
            d = self.st.evaluate(self.t, v, None if v is None else 0.5, actual=self.actual, actual_age_s=0.1,
                                 actual_stale_s=60)
            if d.action in ('run', 'reassert'):
                self.actual = d.want['value']
            out.append(d)
            self.t += 5.0
        return out


def _wants(ds):
    return [d.want['value'] for d in ds if d.action in ('run', 'reassert')]


# ── CLAMP-1: a trim ──────────────────────────────────────────────────────────

def _only_the_trim(listed, **over):  # noqa: F811
    inv, app, client, clock, rt = listed
    assert client.delete('/api/rules/ov-inv1').status_code == 200
    rt.wait_released(10)
    r = client.post('/api/rules', json={**TRIM, 'mode': 'armed', **over})
    assert r.status_code == 200, r.text
    inv.writes.clear()
    held = [100]

    def tick(n=1, volts=231):
        for _ in range(n):
            clock.t += 2
            _feed(app, clock, 'pv-u1', {'voltage_l1_n': volts, 'voltage_l2_n': 230, 'voltage_l3_n': 231,
                                        'power_limit_pct': held[0]}, age=0.1)
            rt.tick(clock())
            rt._writer('pv-u1').submit(lambda: None).result(10)
            rt._settle()
            if inv.writes:
                held[0] = inv.writes[-1][1][0] / 100
    return inv, client, rt, tick, held


@needs_tc
@pytest.mark.parametrize('top', [50, 80])
def test_a_ceiling_gets_past_a_refused_adjustment(listed, top):  # noqa: F811
    """100 % is held, 75 is asked and refused (not in the list): the ceiling is
    sent all the same, also one above the refused value."""
    inv, client, rt, tick, held = _only_the_trim(listed)
    tick(3)
    st = rt.states[('trim-u1', 'pv-u1')]
    assert inv.writes == [] and st.pending and st.want['value'] == 75
    assert client.post('/api/rules/trim-u1/clamp', json={'max': top}).status_code == 200
    tick(3)
    assert _limits(inv)[0] == top * 100 and max(_limits(inv)) == top * 100
    n = len(inv.writes)
    tick(6)                                                # the next step is refused again: no writing back and forth
    assert len(inv.writes) == n
    held[0] = 100                                          # the device went back by itself, over the ceiling
    inv.writes.clear()
    tick(3)
    assert _limits(inv)[:1] == [top * 100]


def test_a_ceiling_cuts_what_a_trim_holds_in_the_dead_band():
    c = _Clock(RuleState(_trim(max=100, start=None, step=10)), actual=70)
    assert [d.want['value'] for d in c.feed(800, 800, 300, 300, 300) if d.action == 'run'] == [80]
    c.st.set_clamp(50, None)
    d = c.feed(300)[0]
    assert d.action == 'run' and d.want['value'] == 50 and d.changed
    assert all(x.action in ('idle', 'sweep') for x in c.feed(300, 300, 300)) and c.actual == 50
    assert max(x.want['value'] for x in c.feed(*[800] * 8)) == 50
    c.st.clear_clamp()                                     # and without it the signal raises it again
    assert [x.want['value'] for x in c.feed(*[800] * 6) if x.action == 'run'][:2] == [60, 70]


def test_a_trim_that_has_sent_nothing_yet_keeps_to_the_ceiling_too():
    """After a restart: 80 is what the device holds from before, in the dead band."""
    c = _Clock(RuleState(_trim(max=100)), actual=80)
    c.feed(300)
    assert c.st.want is None
    c.st.set_clamp(50, None)
    assert [d.want['value'] for d in c.feed(300, 300) if d.action == 'run'] == [50]
    # one that ran out meanwhile (kept in rules_state.json) cuts nothing
    c = _Clock(RuleState(_trim(max=100)), actual=80)
    c.st.set_clamp(50, -1.0)
    assert not [d for d in c.feed(300, 300) if d.action == 'run'] and c.actual == 80


def test_the_cut_waits_for_the_rate_limit_like_any_adjustment():
    c = _Clock(RuleState(_trim(max=100, step=10)), actual=70)
    c.feed(800, 800)                                       # 80 sent at t = 5; the next one from t = 15
    c.st.set_clamp(50, None)
    d = c.feed(300, 300)
    assert d[0].action == 'hold' and 'rate limit' in d[0].reason and d[0].want['value'] == 50
    assert d[1].action == 'run' and d[1].want['value'] == 50


def test_a_ceiling_taken_back_before_it_was_sent_leaves_no_trace():
    c = _Clock(RuleState(_trim(max=100, step=10)), actual=70)
    c.feed(800, 800)                                       # 80 sent
    c.st.set_clamp(50, None)
    c.feed(300)                                            # waits
    c.st.set_clamp(60, None)
    c.feed()
    c.st.clear_clamp()
    assert not [d for d in c.feed(300, 300, 300, 300) if d.action == 'run'] and c.actual == 80
    assert c.st.want['value'] == 80


def test_a_ceiling_that_ends_lets_a_trim_rise_again():
    c = _Clock(RuleState(_trim(max=100, step=10)), actual=80)
    c.st.set_clamp(50, 20.0)
    assert [d.want['value'] for d in c.feed(*[800] * 9) if d.action == 'run'][:3] == [50, 60, 70]
    assert c.st.clamp is None


def test_a_group_keeps_to_it_together():
    rule = _trim(max=100, step=10)
    lead, other = RuleState(rule), RuleState(rule)
    other.leader = lead
    for t in (0.0, 5.0, 10.0):
        for st in (lead, other):
            st.evaluate(t, 800, 0.5, actual=70, actual_age_s=1, actual_stale_s=60)
    for st in (lead, other):
        st.set_clamp(50, None)
    for t in (15.0, 20.0):
        ds = [st.evaluate(t, 300, 0.5, actual=80, actual_age_s=0.1, actual_stale_s=60) for st in (lead, other)]
        assert [d.want['value'] for d in ds] == [50, 50]


def test_a_ceiling_that_stops_a_trim_is_not_kept_on():
    """keep_on_while holds the rule's own stops, never the one a person set."""
    c = _Clock(RuleState(_trim(keep_on_while='hp.defrost', off_value=0)), actual=30)
    c.st.keep = True
    c.feed(300)
    c.st.set_clamp(0, None)
    assert [d.want['value'] for d in c.feed(300) if d.action == 'run'] == [0]


# ── CLAMP-1: the other kinds ─────────────────────────────────────────────────

def test_a_steps_rule_cuts_at_the_next_evaluation():
    """Not after the debounce: the signal asks for nothing new."""
    c = _Run(_state(SHAPES['ov']), actual=100)
    assert _wants(c.feed(*[250.4] * 4)) == [80]
    c.t += 60
    c.st.set_clamp(50, None)
    d = c.feed(249.7)[0]                                   # over the release, under the step: it holds
    assert d.action == 'run' and d.want['value'] == 50 and d.state == 'Warning'
    c.t += 60
    c.st.clear_clamp()
    assert _wants(c.feed(*[249.7] * 4)) == [80]


def test_a_fast_step_under_a_ceiling_still_does_not_wait():
    c = _Run(_state(SHAPES['ov']), actual=100)
    assert _wants(c.feed(253.6)) == [50]
    c.st.set_clamp(40, None)
    d = c.feed(253.6)[0]                                   # 5 s later, inside the 30 s of the rate limit
    assert d.action == 'run' and d.want['value'] == 40


def test_a_condition_rule_cuts_at_the_next_evaluation():
    raw = {'id': 'c', 'mode': 'armed', 'kind': 'condition', 'target': {'device': 'd', 'command': 'c'},
           'when': 'a.b > 1', 'release': 'a.b < 0', 'then': {'params': {'value': 80}}, 'else': {'params': {'value': 0}},
           'timing': {'debounce': 1, 'for_s': 600, 'min_interval_s': 0}}
    c = _Run(_state(raw), actual=0)
    c.st.rule.timing.for_s = 0
    assert _wants(c.feed((True, False))) == [80]
    c.st.rule.timing.for_s = 600
    c.st.set_clamp(50, None)
    d = c.feed((False, False))[0]                          # between the thresholds
    assert d.action == 'run' and d.want['value'] == 50
    c.st.clear_clamp()
    c.st.rule.timing.for_s = 0
    assert _wants(c.feed((False, False))) == [80]


def test_a_rule_already_blind_keeps_to_a_new_ceiling():
    c = _Run(_state(SHAPES['ov-stale-60']), actual=100)
    c.feed(240)
    c.t += 300
    assert _wants(c.feed(None)) == [60] and c.st.state == STALE
    c.st.set_clamp(40, None)
    d = c.feed(None)[0]
    assert d.action == 'run' and d.want['value'] == 40 and c.st.state == STALE


@pytest.mark.parametrize('shape', sorted(SHAPES))
def test_nothing_is_ever_asked_over_the_ceiling(shape):
    """Random signals, read-backs, ceilings, forces and pauses."""
    raw = SHAPES[shape]
    for seed in range(40):
        rnd = random.Random(seed)
        st, t, held, sig = _state(raw), 0.0, rnd.choice([None, 100, 80, 40]), None
        for _ in range(250):
            t += rnd.choice([1.0, 2.0, 5.0, 30.0])
            if rnd.random() < 0.6:
                sig = _signal(rnd, raw)
            x = rnd.random()
            if x < 0.03:
                st.set_clamp(rnd.choice([10, 40, 60, 70]), None)
            elif x < 0.04:
                st.clear_clamp()
            elif x < 0.05:
                st.force({'value': rnd.choice([0, 50, 80])}, WALL0 + t + 20)
            elif x < 0.055:
                st.paused_until = WALL0 + t + 15
            d = st.evaluate(t, sig, None if sig is None else 0.5, actual=held if rnd.random() < 0.8 else None,
                            actual_age_s=0.1, actual_stale_s=60, wall=WALL0 + t)
            if d.want and st.clamp and d.want['value'] is not None:
                assert d.want['value'] <= st.clamp['max'], (seed, t, d)
            if d.action in ('run', 'reassert') and rnd.random() < 0.9:
                held = d.want['value']


# ── CLAMP-2: the command that waits ──────────────────────────────────────────

@needs_tc
@pytest.mark.parametrize('values, asked, top', [(WARN, 70, 50), (EMERG, 50, 40)], ids=['normal', 'urgent'])
def test_a_ceiling_set_while_the_job_waits_drops_it(tmp_path, monkeypatch, values, asked, top):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0)
    gate = _busy(rt)
    _decide(app, ck, rt, values)
    assert _last(rt)['want']['value'] == asked and _last(rt)['result'] == 'sent'
    before = rt.states[('ov-inv1', 'pv-u1')].send_no
    assert client.post('/api/rules/ov-inv1/clamp', json={'max': top}).status_code == 200
    gate.set()
    _drain(rt)
    assert invs['pv-u1'].writes == []
    d = _last(rt)
    assert d['result'] == 'cancelled' and d['dropped'] == 'capped'
    st = rt.states[('ov-inv1', 'pv-u1')]
    assert st.failures == 0 and st.pending and st.last_cmd_ts is None and st.send_no == before   # as if never sent
    _decide(app, ck, rt, values)                           # the very next evaluation, not a rate limit later
    _drain(rt)
    assert _limits(invs['pv-u1']) == [top * 100]


@needs_tc
def test_a_job_under_the_ceiling_is_written(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0)
    gate = _busy(rt)
    _decide(app, ck, rt)
    assert client.post('/api/rules/ov-inv1/clamp', json={'max': 70}).status_code == 200
    gate.set()
    _drain(rt)
    assert _limits(invs['pv-u1']) == [7000] and _last(rt)['result'] == 'success'


@needs_tc
def test_a_forced_value_that_waits_is_dropped_too(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0, rule=False)
    _cap(client)
    assert client.post('/api/rules/cap/force', json={'value': 90, 'seconds': 600}).status_code == 200
    gate = _busy(rt)
    _decide(app, ck, rt)
    assert client.post('/api/rules/cap/clamp', json={'max': 40}).status_code == 200
    gate.set()
    _drain(rt)
    assert _last(rt, 'cap')['dropped'] == 'capped'
    _decide(app, ck, rt)
    _drain(rt)
    assert _limits(invs['pv-u1']) == [4000]


# ── CLAMP-3: a ceiling set during the reads before the first frame ───────────

def _when(inv, name, do):
    """Run `do` once, inside the device's next `name` (a read or a write)."""
    real, left = getattr(inv, name), [do]

    def call(*a, **kw):
        if left:
            left.pop()()
        return real(*a, **kw)
    setattr(inv, name, call)


@needs_tc
@pytest.mark.parametrize('values, asked, top', [(WARN, 70, 50), (EMERG, 50, 40)], ids=['normal', 'urgent'])
def test_a_ceiling_set_while_the_command_reads_drops_it(tmp_path, monkeypatch, values, asked, top):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0)
    inv, codes = invs['pv-u1'], []
    _when(inv, 'read_registers', lambda: codes.append(
        client.post('/api/rules/ov-inv1/clamp', json={'max': top}).status_code))
    _decide(app, ck, rt, values)
    _drain(rt)
    assert codes == [200] and inv.writes == []
    assert _last(rt)['want']['value'] == asked and _last(rt)['dropped'] == 'capped'
    st = rt.states[('ov-inv1', 'pv-u1')]
    assert st.failures == 0 and st.pending and st.last_cmd_ts is None and st.commanded is None   # as if never sent
    _decide(app, ck, rt, values)
    _drain(rt)
    assert _limits(inv) == [top * 100]


@needs_tc
def test_a_command_already_going_out_is_not_cut_in_two(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0)
    inv = invs['pv-u1']
    _when(inv, 'write', lambda: client.post('/api/rules/ov-inv1/clamp', json={'max': 50}))
    _decide(app, ck, rt)
    _drain(rt)
    assert _last(rt)['result'] == 'success' and inv.mem[40232] == 7000 and inv.mem[40236] == 1


# ── CLAMP-4: what stands in for a refused adjustment ─────────────────────────

def _refusing(st, takes, signals, actual, t=0.0):
    """The values sent to a device that takes only `takes`, as the runtime does it."""
    sent = []
    for v in signals:
        d = st.evaluate(t, v, 0.5, actual=actual, actual_age_s=0.1, actual_stale_s=60)
        if d.action == 'run':
            if d.want['value'] in takes:
                sent.append(d.want['value'])
            else:
                st.confirmed, st.pending = False, True
                st.refused(d.actual)
        t += 60.0
    return sent


TENS = range(0, 101, 10)


@pytest.mark.parametrize('vmax', [80, 100])
def test_an_unknown_output_is_never_raised_to_the_ceiling(vmax):
    st = RuleState(_trim(min=50, max=vmax, start=vmax, step=5, off_value=None))
    st.set_clamp(100, None)
    assert _refusing(st, TENS, [0] * 12, Unlike('limit 256')) == []


def test_a_known_output_is_not_brought_to_a_ceiling_outside_the_rule():
    st = RuleState(_trim(min=50, max=80, start=80, step=5, off_value=None))
    st.set_clamp(90, None)
    assert _refusing(st, TENS, [0] * 6, 100) == []


def test_the_ceiling_is_not_sent_again_while_nothing_new_was_read():
    st = RuleState(_trim(min=50, max=100, start=100, step=5, off_value=None))
    assert _refusing(st, TENS, [900] * 3, None) == [100]
    assert _refusing(st, TENS, [0] * 3, None, t=300.0) == []             # 95 is refused
    st.set_clamp(80, None)
    assert _refusing(st, TENS, [0] * 12, None, t=600.0) == [80]


def test_a_refused_adjustment_does_not_hold_the_trim_when_the_signal_turns():
    st = RuleState(_trim(min=50, max=80, start=70, step=15, off_value=None))
    assert _refusing(st, TENS, [900] * 2, 60) == [], '75 is refused'
    assert _refusing(st, TENS, [0] * 3, 60, t=300.0) == [50], 'the trim is at 60 again, and goes down from there'
    st = RuleState(_trim(min=50, max=80, start=70, step=15, off_value=None))
    st.set_clamp(80, None)
    assert _refusing(st, TENS, [0] * 2, 70) == [], '55 is refused'
    assert _refusing(st, TENS, [900] * 3, 70, t=300.0) == [80]


def test_a_force_that_ended_is_not_sent_with_a_reading_that_is_not_believed():
    raw = {**SHAPES['ov-guard'], 'timing': {**SHAPES['ov-guard']['timing'], 'min_interval_s': 30}}
    c = _Run(_state(raw), actual=100)
    c.feed(*[253.5] * 4)
    low = c.actual
    assert low < 80
    c.st.set_clamp(80, None)
    c.st.force({'value': 90}, 12.0)
    c.feed(253.5)
    if c.actual == low:                                    # it waits behind the rate limit
        c.t += 20
        assert _wants(c.feed(290, 310, 290, 310)) == [] and c.actual == low


# ── CLAMP-5: a ceiling whose time is up, under force ─────────────────────────

def test_a_forced_steps_rule_keeps_an_expired_ceiling_until_the_signal_is_down():
    c = _Run(_state(SHAPES['ov']), actual=100)
    c.st.set_clamp(50, 20.0)
    c.st.force({'value': 90}, 3600.0)
    c.feed(*[255] * 10)
    assert c.st.want['value'] == 50 and c.st.clamp
    c.feed(None, None)                                     # not known: not down
    assert c.st.want['value'] == 50
    c.t += 60
    assert _wants(c.feed(240)) == [90] and c.st.clamp is None


def test_a_doubtful_reading_does_not_end_it_under_force():
    c = _Run(_state(SHAPES['ov-guard']), actual=100)
    c.feed(250)
    c.st.set_clamp(50, 20.0)
    c.st.force({'value': 90}, 3600.0)
    c.feed(*[255] * 5)
    c.feed(150, 50)                                        # a jump of 100 V; outside the valid range
    assert c.st.want['value'] == 50 and c.st.clamp


# ── CLAMP-6: a rest is never cut ─────────────────────────────────────────────

LOW_RUNS = {'id': 'c', 'mode': 'armed', 'kind': 'condition', 'target': {'device': 'd', 'command': 'c'}, 'when': 'a.b > 1',
            'then': {'params': {'value': 0}}, 'else': None, 'off_value': 1,
            'timing': {'debounce': 1, 'min_interval_s': 0, 'max_on_s': 40, 'min_off_s': 60}}


def test_a_rest_goes_out_as_it_is_and_stays():
    """0 runs, 1 stops; a ceiling of 0 was kept from an older version."""
    c = _Run(_state(LOW_RUNS), actual=1)
    c.st.set_clamp(0, None)
    assert _wants(c.feed(*[(True, False)] * 9)) == [0, 1]
    assert c.st.state == 'resting'
    c.feed(*[(True, False)] * 6)
    assert c.st.state == 'resting' and c.st.want['value'] == 1 and c.actual == 1


@needs_tc
def test_a_ceiling_under_the_off_value_is_refused(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0)
    _cap(client, off_value=100)
    r = client.post('/api/rules/cap/clamp', json={'max': 50})
    assert r.status_code == 422 and 'off value' in r.text
    assert client.post('/api/rules/cap/clamp', json={'max': 100}).status_code == 200
    # the `else` is what a rest asks for, when the rule has one
    _cap(client, rid='cap2', **{'else': {'params': {'value': 100}}})
    assert client.post('/api/rules/cap2/clamp', json={'max': 50}).status_code == 200
    _cap(client, rid='cap3', **{'else': {'params': {'value': 100}}, 'timing': {
        'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 0, 'max_on_s': 60, 'min_off_s': 60}})
    assert client.post('/api/rules/cap3/clamp', json={'max': 50}).status_code == 422
    # a limit whose normal is 100 takes it as before
    assert client.post('/api/rules/ov-inv1/clamp', json={'max': 50}).status_code == 200


@needs_tc
def test_a_rest_is_not_dropped_at_the_head_of_the_bus(tmp_path, monkeypatch):
    cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0, rule=False)
    _cap(client, off_value=100)
    _decide(app, ck, rt)
    st, dev = rt.states[('cap', 'pv-u1')], app.state.registry.find('pv-u1')[1]
    st.set_clamp(40, None)                                 # kept from an older version
    ask = rt._recheck_for(rt.rules['cap'], dev, {'value': 100}, True, None)
    assert ask()[0] == 'capped'
    st._rest_until = 1e12
    assert ask() is None


# ── CLAMP-7: a reading that is not believed ──────────────────────────────────

@pytest.mark.parametrize('bad', [(270, 290), (400, 400)], ids=['jump', 'out of range'])
def test_a_reading_that_is_not_believed_does_not_keep_a_cut_back(bad):
    c = _Run(_state(SHAPES['ov-guard']), actual=100)
    assert _wants(c.feed(*[250.4] * 4)) == [80]
    state = c.st.state
    c.st.set_clamp(50, None)                               # inside the rate limit: it waits first
    ds = c.feed(*bad * 5)
    assert _wants(ds) == [50] and c.st.state == state and c.actual == 50
    assert [d.changed for d in ds].count(True) == 1 and ds[-1].action == 'ignored'


def test_a_cut_said_with_an_ignored_reading_is_not_said_again():
    c = _Clock(RuleState(_trim(max=100, step=10, signal_valid={'min': 0, 'max': 1000})), actual=70)
    c.feed(800, 800)
    c.st.set_clamp(50, None)
    c.feed(300)
    c.st.clear_clamp()                                     # taken back before it was sent
    d = c.feed(5000)[0]
    assert d.action == 'ignored' and d.changed and d.want['value'] == 80
    assert not c.feed(300)[0].changed
