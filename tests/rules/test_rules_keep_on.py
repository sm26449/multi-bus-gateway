# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""`keep_on_while` (ADR-0086): a stop waits while a condition holds, never for ever; state_is() reads the
word of a register decoded to text."""
import time

import pytest

from multibus import expressions
from multibus.control.arbiter import ChannelState
from multibus.control.rules import RuleState, parse_rule_def, validate_rule_def
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules import OV
from tests.rules.test_rules_api import _feed, _rule_app
from tests.rules.test_rules_timers import PUMP, _rule, _Run, _sent

KEEP = 'hp.frost > 0'


def _run(timing=None, **over):
    return _Run(RuleState(_rule({'keep_on_max_s': 120, **(timing or {})}, keep_on_while=KEEP, **over)))


def _feed_kept(run, keep, *truths):
    run.st.keep = keep
    return run.feed(*truths)


def test_a_stop_waits_while_it_holds_and_goes_when_it_is_over():
    run = _run()
    assert _sent(_feed_kept(run, False, True)) == [25]
    held = _feed_kept(run, True, *[False] * 10)
    assert _sent(held) == [] and 'kept on' in held[-1].reason and run.st.kept_on
    over = _feed_kept(run, False, *[False] * 8)
    assert _sent(over[:6]) == [], 'a gap of 30 s between two fields is not the end'
    assert _sent(over) == [0] and not run.st.kept_on


def test_it_ends_by_itself_and_a_new_run_may_be_held_again():
    run = _run()
    _feed_kept(run, True, True)
    held = _feed_kept(run, True, *[False] * 24)                  # 0 … 115 s
    assert _sent(held) == []
    assert _sent(_feed_kept(run, True, False, False)) == [0]
    _feed_kept(run, True, True)
    assert _sent(_feed_kept(run, True, *[False] * 20)) == []


def test_the_longest_run_waits_too_then_rests():
    run = _run({'max_on_s': 60, 'min_off_s': 300})
    ds = _feed_kept(run, True, *[True] * 30)                     # on at 0, 60 s passed, kept to 145 s
    assert _sent(ds) == [25] and run.st.kept_on
    ds = _feed_kept(run, True, *[True] * 10)
    assert _sent(ds) == [0] and run.st.state == 'resting'
    assert _sent(_feed_kept(run, True, *[True] * 20)) == [], 'it holds a stop, it never ends a rest'


def test_it_starts_nothing():
    run = _run()
    assert _sent(_feed_kept(run, True, *[False] * 20)) == [0] or not _sent(_feed_kept(run, True, False))
    assert 25 not in _sent(_feed_kept(run, True, *[False] * 20))


def test_what_is_never_held():
    run = _run(on_stale='safe')                                  # a lost signal asking for the safe values
    _feed_kept(run, True, True)
    assert _sent(_feed_kept(run, True, *[None] * 15)) == [0]
    run = _run()                                                 # what a person forces
    _feed_kept(run, True, True)
    run.st.force({'value': 0}, run.t + 600)
    assert _sent(_feed_kept(run, True, True)) == [0]


def test_not_known_is_not_held():
    run = _run()
    _feed_kept(run, None, True)
    assert _sent(_feed_kept(run, None, False)) == [0]


def test_a_partner_goes_on_with_the_same_limit():
    run = _run()
    _feed_kept(run, True, True)
    _feed_kept(run, True, *[False] * 20)
    other = RuleState(run.st.rule)
    other.import_mirror(run.st.export_mirror(run.t), 5000.0)
    assert other._keep_on(5000.0) and other._keep_on(5030.0) is None


# ── what the independent review found ────────────────────────────────────────

def test_it_holds_after_a_restart_and_for_a_run_another_began():
    run = _run()                                                 # nothing sent since the start; the pump runs
    run.actual = 25
    assert _sent(_feed_kept(run, True, *[False] * 5)) == []
    assert _sent(_feed_kept(run, False, *[False] * 7)) == [0]
    run = _run()                                                 # this rule left it off, another one started it
    _feed_kept(run, False, True, False)
    c = ChannelState()
    c.on = True
    run.st.channel, run.st.pending, run.actual = (lambda: c), True, 25
    assert _sent(_feed_kept(run, True, *[False] * 5)) == []
    c.on = False
    run.st.pending = True
    assert _sent(_feed_kept(run, True, False)) == [0], 'what does not run is not held'


def test_a_drift_back_to_off_waits_too():
    run = _run({'reassert_s': 10})
    _feed_kept(run, False, True, False)
    run.actual = 25                                              # started at the pump itself
    c = ChannelState()
    c.on = True
    run.st.channel = lambda: c
    ds = _feed_kept(run, True, *[False] * 6)
    assert _sent(ds) == [] and 'kept on' in ds[-1].reason


def test_a_safe_value_asked_again_after_a_switch_is_not_held():
    run = _run(on_stale='safe')
    _feed_kept(run, True, True)
    _feed_kept(run, True, *[None] * 15)
    run.st._ask_again, run.actual = True, 25
    c = ChannelState()
    c.on = True
    run.st.channel = lambda: c
    assert _sent(_feed_kept(run, True, None)) == [0]


def test_a_clamp_that_means_off_is_not_held():
    run = _run()
    _feed_kept(run, True, True)
    run.st.set_clamp(0, None)
    assert _sent(_feed_kept(run, True, True)) == [0]


def test_a_condition_that_comes_and_goes_does_not_renew_the_limit():
    run = _run({'min_interval_s': 300})
    _feed_kept(run, True, True)
    _feed_kept(run, True, *[False] * 10)
    _feed_kept(run, False, *[False] * 10)                        # over; the rate limit still holds the stop
    ds = _feed_kept(run, True, *[False] * 45)
    assert _sent(ds) == [0] and run.t <= 330


def test_one_missed_reading_is_not_the_end_for_a_slow_rule():
    run = _run({'keep_on_max_s': 1200})
    run.dt = 60.0
    _feed_kept(run, True, True, False)
    assert _sent(_feed_kept(run, False, False)) == []
    assert _sent(_feed_kept(run, True, False)) == []
    assert _sent(_feed_kept(run, False, False, False)) == [0]


def test_a_trim_whose_demand_comes_back_takes_its_stop_back():
    raw = dict(PUMP, kind='trim', signal='pv.surplus', above=500, below=100, step=5, min=15, max=50, off_value=0,
               start=15, keep_on_while=KEEP, timing=dict(PUMP['timing'], min_off_s=600))
    for k in ('when', 'then', 'else'):
        raw.pop(k)
    assert validate_rule_def(raw) == []
    r = parse_rule_def(raw)
    r.safe_params, r.tolerance = {'value': 0}, 0.05
    run = _Run(RuleState(r))
    started = _sent(_feed_kept(run, True, 900))
    assert started and started[-1] > 0
    down = _feed_kept(run, True, *[0] * 6)
    assert 0 not in _sent(down) and 'kept on' in down[-1].reason
    back = _sent(_feed_kept(run, False, *[900] * 20))
    assert 0 not in back and back[-1] > 15, back


def test_a_trim_whose_demand_comes_back_within_the_minimum_run_time_goes_on():
    """KEEP-4, the rest of it: the same with `min_on_s` alone."""
    raw = dict(PUMP, kind='trim', signal='pv.surplus', above=500, below=100, step=5, min=15, max=50, off_value=0,
               start=15, timing=dict(PUMP['timing'], min_on_s=300, min_off_s=600))
    for k in ('when', 'then', 'else'):
        raw.pop(k)
    assert validate_rule_def(raw) == []

    def run_():
        r = parse_rule_def(raw)
        r.safe_params, r.tolerance = {'value': 0}, 0.05
        run = _Run(RuleState(r))
        assert _sent(run.feed(900))[-1] > 0
        down = run.feed(*[0] * 6)
        assert 0 not in _sent(down) and 'minimum run time' in down[-1].reason
        return run
    back = _sent(run_().feed(*[900] * 80))
    assert 0 not in back and back[-1] > 15, back
    assert 0 in _sent(run_().feed(*[0] * 80)), 'a demand that stays away stops it once the time is over'


def test_a_rule_without_it_is_as_before():
    r = _rule()
    assert 'keep_on_while' not in r.to_dict() and 'keep_on_max_s' not in r.to_dict()['timing']
    assert 'keep' not in RuleState(r).export_mirror(0.0)
    run = _Run(RuleState(r))
    assert _sent(_feed_kept(run, True, True, False)) == [25, 0]


def test_what_is_refused_and_kept():
    def errs(**over):
        return ' '.join(validate_rule_def(dict(PUMP, keep_on_while=KEEP, **over)))
    t = PUMP['timing']
    assert errs() == ''
    assert 'means off' in errs(**{'else': None})
    for bad in (0, 59, 7201, 'soon', True):
        assert 'keep_on_max_s' in errs(timing=dict(t, keep_on_max_s=bad)), bad
    r = parse_rule_def(dict(PUMP, keep_on_while=KEEP))
    assert r.timing.keep_on_max_s == 1200 and r.to_dict()['keep_on_while'] == KEEP


# ── state_is ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('expr,store,want', [
    ('state_is(hp.op, "De-ice")', {'hp.op': 'De-ice'}, 1),
    ('state_is(hp.op, "De-ice", "Stop")', {'hp.op': 'Stop'}, 1),
    ('state_is(hp.op, "De-ice")', {'hp.op': 'Normal'}, 0),
    ('state_is(hp.flags, "ice")', {'hp.flags': 'high pressure, ice'}, 1),
    ('state_is(hp.op, "Dezgheț 20 °C")', {'hp.op': 'Dezgheț 20 °C'}, 1),
    ('state_is(hp.op, "a-b.c") or hp.t < -22', {'hp.op': 'x', 'hp.t': -25}, True),
])
def test_a_state_is_asked_for_by_its_word(expr, store, want):
    ok, err, refs = expressions.validate_expression(expr)
    assert ok, err
    assert set(refs) == set(store) and expressions.evaluate(expr, store.get) == want


def test_a_state_that_is_a_number_or_missing_has_no_answer():
    with pytest.raises(expressions.MissingValue):
        expressions.evaluate('state_is(hp.op, "x")', lambda n: None)
    with pytest.raises(expressions.ExpressionError):
        expressions.evaluate('state_is(hp.op, "x")', lambda n: 3)


@pytest.mark.parametrize('expr', ['state_is(hp.op)', 'state_is("x", "y")', 'state_is(hp.op, 3)', 'state_is(hp.op, "")',
                                  'state_is(hp.op + 1, "x")', 'state_is(hp.op, x)', 'max("De-ice", 2)'])
def test_a_wrong_question_is_refused(expr):
    assert not expressions.validate_expression(expr)[0]


def test_words_with_a_hyphen_and_a_dot_are_not_a_device():
    assert expressions.state_reads('state_is(heat-pump.op, "a-b.c")') == [('heat-pump.op', ['a-b.c'])]
    assert expressions.value_refs('state_is(hp.op, "x") and hp.t > 1') == ['hp.t']


# ── the runtime ──────────────────────────────────────────────────────────────

@needs_tc
def test_the_runtime_asks_it_and_the_save_checks_the_word(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    cfg.save_calculated('pv-u1', [{'name': 'run_state', 'expr': '1 + 1', 'enum': {'2': 'Running', '3': 'De-ice'}},
                                  {'name': 'twice', 'expr': '2 * 2'}])
    rule = dict(OV, id='kept', off_value=100, keep_on_while='state_is(pv-u1.run_state, "Defrost")')
    r = client.post('/api/rules', json=rule)
    assert r.status_code == 422 and 'never says' in r.text and 'De-ice' in r.text, r.text
    r = client.post('/api/rules', json=dict(rule, keep_on_while='state_is(pv-u1.twice, "On")'))
    assert r.status_code == 422 and 'is a number' in r.text, r.text
    r = client.post('/api/rules/validate', json=dict(rule, keep_on_while='state_is(pv-u1.run_state, "unknown (7)")'))
    assert r.status_code == 200, r.text
    r = client.post('/api/rules', json=dict(rule, keep_on_while='pv-u1.voltage_l1_n > 240'))
    assert r.status_code == 200, r.text
    _feed(app, clock, 'pv-u1', {'voltage_l1_n': 251.0, 'power_limit_pct': 100})
    assert rt._keep(rt.rules['kept']) is True
    _feed(app, clock, 'pv-u1', {'voltage_l1_n': 230.0, 'power_limit_pct': 100})
    assert rt._keep(rt.rules['kept']) is False
    rt._mono = lambda: time.monotonic() + 100000
    assert rt._keep(rt.rules['kept']) is None, 'an old value holds nothing'
    assert 'pv-u1' in rt.get('kept')['reads']
