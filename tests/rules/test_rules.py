# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The rules engine — pure: samples in, decisions out. Every guarantee of
docs/rules-design.md §4 has a test here."""

from multibus.rules import RuleState, parse_rule_def, validate_rule_def

OV = {
    'id': 'ov-inv1', 'label': 'OV · inverter 1', 'mode': 'shadow',
    'target': {'device': 'pv-u1', 'command': 'power_limit'},
    'kind': 'steps',
    'signal': 'max(pv-u1.voltage_l1_n, pv-u1.voltage_l2_n, pv-u1.voltage_l3_n)',
    'signal_valid': {'min': 100, 'max': 350},
    'stale_after_s': 60,
    'steps': [{'at': 250.0, 'value': 80, 'label': 'Warning'},
              {'at': 251.0, 'value': 70, 'label': 'Moderate'},
              {'at': 252.5, 'value': 60, 'label': 'Severe'},
              {'at': 253.0, 'value': 50, 'label': 'Emergency', 'fast': True}],
    'release_below': 248.0,
    'normal': {'value': 100},
    'params': {'revert_s': 0, 'ramp_s': 10},
    'timing': {'every_s': 2, 'debounce': 3, 'min_interval_s': 30, 'reassert_s': 120},
    'on_stale': 'hold', 'on_disable': 'safe',
}


def _rule(**over):
    raw = dict(OV, **over)
    assert validate_rule_def(raw) == [], validate_rule_def(raw)
    r = parse_rule_def(raw)
    r.safe_params = {'value': 100, 'revert_s': 0}
    r.tolerance = 1.0
    return r


def _run(st, samples, t0=0.0, dt=2.0, actual=None, actual_age=1.0):
    """Feed samples every dt seconds; return the decisions."""
    out = []
    for i, v in enumerate(samples):
        out.append(st.evaluate(t0 + i * dt, v, 0.5, actual=actual, actual_age_s=actual_age, actual_stale_s=60))
    return out


# ── steps ─────────────────────────────────────────────────────────────────────

def test_a_step_needs_the_debounce_then_asks_once_in_shadow():
    st = RuleState(_rule())
    d = _run(st, [231, 231, 231])
    # even "normal" is a want, debounced like any other, and asked for once
    assert [x.action for x in d[:2]] == ['hold', 'hold'] and 'debounce 2/3 towards normal' in d[1].reason
    assert d[2].action == 'shadow' and d[2].want == {'value': 100, 'revert_s': 0, 'ramp_s': 10}
    d = [None, None, None] + _run(st, [250.4, 250.4, 250.4, 250.4], t0=40.0)   # past the rate limit
    assert d[3].action == 'hold' and 'debounce 1/3' in d[3].reason
    assert d[4].action == 'hold' and 'debounce 2/3' in d[4].reason
    assert d[5].action == 'shadow' and d[5].state == 'Warning' and d[5].changed
    assert d[5].want == {'value': 80, 'revert_s': 0, 'ramp_s': 10}   # fixed params travel with the want
    assert d[6].action in ('idle', 'sweep')                           # asked once, then watching
    assert st.commanded == d[5].want


def test_a_want_the_device_already_holds_is_not_sent():
    st = RuleState(_rule(mode='armed'))
    d = _run(st, [231] * 3, actual=100, actual_age=2)
    assert d[2].action == 'idle' and 'already matches' in d[2].reason and st.commanded['value'] == 100
    assert st.last_cmd_ts is None                                     # nothing went on the wire
    d = _run(st, [252.6] * 3, t0=10.0, actual=100, actual_age=2)
    assert d[2].action == 'run' and d[2].want['value'] == 60


def test_armed_runs_and_the_rate_limit_holds_the_next_change():
    st = RuleState(_rule(mode='armed'))
    d = _run(st, [250.4] * 3)
    assert d[2].action == 'run' and d[2].state == 'Warning'
    # one tick later the signal is a step higher — debounced, then rate-limited
    d = _run(st, [251.2] * 3, t0=6.0)
    assert d[2].action == 'hold' and 'rate limit' in d[2].reason and st.pending
    d = st.evaluate(40.0, 251.2, 0.5)
    assert d.action == 'run' and d.want['value'] == 70 and not st.pending


def test_the_release_threshold_is_a_dead_band():
    st = RuleState(_rule(mode='armed'))
    _run(st, [252.6] * 3)
    assert st.state == 'Severe' and st.want['value'] == 60
    d = _run(st, [249.0] * 5, t0=40.0)                # under the first step, above the release: hold
    assert st.state == 'Severe' and all(x.state == 'Severe' for x in d)
    d = _run(st, [247.9] * 3, t0=60.0)                # under the release: normal after the debounce
    assert st.state == 'normal' and st.want == {'value': 100, 'revert_s': 0, 'ramp_s': 10}
    assert d[2].action == 'run'


def test_a_restart_in_the_dead_band_resumes_the_step_the_device_holds():
    """The gateway restarted while an inverter held 80 %
    (Warning) at 249.6 V — between the release (248) and the first step
    (250). A fresh rule took "normal" and wrote 100 %. It now resumes the
    step whose value the device holds, until the signal is under release."""
    st = RuleState(_rule(mode='armed'))                  # a fresh state: a restart
    d = _run(st, [249.6] * 5, actual=80)
    assert st.state == 'Warning' and st.want['value'] == 80
    assert not [x for x in d if x.action in ('run', 'reassert')]   # the device holds it: nothing sent
    d = _run(st, [247.9] * 3, t0=40.0, actual=80)       # under the release: normal, as always
    assert st.state == 'normal' and st.want['value'] == 100 and d[2].action == 'run'


def test_a_restart_in_the_dead_band_without_a_read_back_waits_for_a_threshold():
    st = RuleState(_rule(mode='armed'))
    d = _run(st, [249.6] * 5, actual=None)
    assert st.want is None and not [x for x in d if x.action in ('run', 'reassert')]
    d = _run(st, [250.4] * 3, t0=20.0, actual=None)     # a threshold: it decides
    assert st.state == 'Warning' and d[-1].action == 'run'


def test_a_restart_in_the_dead_band_with_the_device_at_full_power_is_normal():
    st = RuleState(_rule(mode='armed'))
    _run(st, [249.6] * 5, actual=100)
    assert st.state == 'normal' and st.want['value'] == 100

def test_the_fast_step_skips_the_debounce():
    st = RuleState(_rule(mode='armed'))
    d = st.evaluate(0.0, 253.4, 0.5)
    assert d.action == 'run' and d.state == 'Emergency' and d.want['value'] == 50


def test_a_sample_outside_the_valid_range_is_ignored_and_ages_into_stale():
    st = RuleState(_rule(mode='armed'))
    _run(st, [252.6] * 3)
    d = st.evaluate(10.0, 5.0, 0.5)                   # sensor garbage
    assert d.action == 'ignored' and st.state == 'Severe' and st.ignored == 1
    d = st.evaluate(80.0, 5.0, 0.5)                   # 74 s of garbage: the signal is stale
    assert d.action == 'stale' and st.state == 'stale' and st.want['value'] == 60   # fail closed
    d = st.evaluate(82.0, None, None)
    assert d.action == 'stale' and 'for' in d.reason


def test_stale_holds_or_asks_for_safe_and_resumes_when_the_signal_returns():
    st = RuleState(_rule(mode='armed'))
    _run(st, [252.6] * 3)
    d = st.evaluate(10.0, 252.6, 90.0)                # a fresh-looking value that is 90 s old
    assert d.action == 'stale' and st.want['value'] == 60
    d = _run(st, [231.0] * 3, t0=100.0)               # back, and low: debounce to normal
    assert st.state == 'normal' and d[2].action == 'run' and d[2].want['value'] == 100
    # on_stale: safe asks for the command's safe parameters
    st = RuleState(_rule(mode='armed', on_stale='safe'))
    _run(st, [252.6] * 3)
    d = st.evaluate(100.0, None, None)
    assert d.action == 'run' and d.state == 'stale' and 'asking for safe' in d.reason
    assert st.want == {'value': 100, 'revert_s': 0, 'ramp_s': 10}


def test_the_clamp_folds_into_the_want_and_never_expires_into_a_step():
    st = RuleState(_rule(mode='armed'))
    st.set_clamp(60, expires_at=50.0)
    d = _run(st, [250.4] * 3)                         # Warning wants 80, the clamp says 60
    assert d[2].want['value'] == 60 and d[2].state == 'Warning'
    d = _run(st, [250.4] * 3, t0=60.0)                # expired, but the signal is still over the release
    assert st.clamp is not None and st.want['value'] == 60
    d = _run(st, [240.0] * 3, t0=100.0)               # under the release: the clamp clears with the step
    assert st.clamp is None and st.state == 'normal' and st.want['value'] == 100
    # a clamp under the normal value is a limit of its own
    st.set_clamp(70, expires_at=None)
    d = _run(st, [240.0] * 3, t0=200.0)
    assert d[0].want['value'] == 70 and d[0].action == 'run'     # the next evaluation, not a debounce later (CLAMP-1)
    assert st.want['value'] == 70 and st.state == 'normal'


def test_the_closed_loop_reasserts_on_drift_only():
    st = RuleState(_rule(mode='armed'))
    _run(st, [252.6] * 3)                             # commanded 60 at t=4
    d = st.evaluate(10.0, 252.6, 0.5, actual=60.2, actual_age_s=3, actual_stale_s=60)
    assert d.action == 'idle' and 'matches' in d.reason
    d = st.evaluate(12.0, 252.6, 0.5, actual=100, actual_age_s=3, actual_stale_s=60)
    assert d.action == 'idle' and 'watching' in d.reason
    d = st.evaluate(100.0, 252.6, 0.5, actual=100, actual_age_s=3, actual_stale_s=60)
    assert d.action == 'idle'                          # 88 s of drift, under reassert_s
    d = st.evaluate(140.0, 252.6, 0.5, actual=100, actual_age_s=3, actual_stale_s=60)
    assert d.action == 'reassert' and st.last_cmd_ts == 140.0
    # a read-back that is missing or old is a sweep, never a blind write
    d = st.evaluate(150.0, 252.6, 0.5, actual=None)
    assert d.action == 'sweep'
    d = st.evaluate(152.0, 252.6, 0.5, actual=100, actual_age_s=300, actual_stale_s=60)
    assert d.action == 'sweep'


def test_shadow_never_reasserts_for_real():
    st = RuleState(_rule())
    _run(st, [252.6] * 3)
    d = st.evaluate(200.0, 252.6, 0.5, actual=100, actual_age_s=3, actual_stale_s=60)
    d = st.evaluate(400.0, 252.6, 0.5, actual=100, actual_age_s=3, actual_stale_s=60)
    assert d.action == 'shadow' and 'would reassert' in d.reason


def test_an_override_pauses_the_rule():
    st = RuleState(_rule(mode='armed'))
    _run(st, [252.6] * 3)
    st.paused_until = 500.0
    d = st.evaluate(100.0, 253.5, 0.5)
    assert d.action == 'hold' and 'paused' in d.reason and st.state == 'Emergency'   # it still thinks
    d = st.evaluate(600.0, 253.5, 0.5)
    assert d.action == 'run'


def test_results_are_counted():
    st = RuleState(_rule(mode='armed'))
    st.note_result(False); st.note_result(False); st.note_result(False)
    assert st.failures == 3
    st.note_result(True)
    assert st.failures == 0


# ── condition ─────────────────────────────────────────────────────────────────

def test_a_condition_runs_then_and_else():
    raw = {'id': 'grid-lost', 'mode': 'armed', 'kind': 'condition',
           'target': {'endpoint': 'pv', 'group': 'inverters', 'command': 'power_limit'},
           'when': 'pv-meter.frequency < 45', 'then': {'params': {'value': 100, 'revert_s': 0}}, 'else': None,
           'timing': {'debounce': 2, 'min_interval_s': 0}, 'stale_after_s': 30}
    assert validate_rule_def(raw) == []
    st = RuleState(parse_rule_def(raw))
    d = _run(st, [False, True, True])
    assert d[0].action == 'idle' and d[1].action == 'hold' and d[2].action == 'run'
    assert d[2].state == 'true' and d[2].want == {'value': 100, 'revert_s': 0}
    d = _run(st, [False, False], t0=10.0)
    assert d[1].state == 'false' and d[1].want is None and d[1].action == 'idle'


def test_a_condition_with_a_release_holds_through_the_dead_band():
    """A heat pump buffer thermostat: on under 25 °C, off only over 35 °C.
    Between the two the rule keeps what it has, whichever way the water is
    heading — without `release`, `else` would follow at 25.1 °C."""
    raw = {'id': 'buffer', 'mode': 'armed', 'kind': 'condition',
           'target': {'device': 'hp', 'command': 'power'},
           'when': 'hp.water_in < 25', 'release': 'hp.water_in > 35',
           'then': {'params': {'value': 1}}, 'else': {'params': {'value': 0}},
           'timing': {'debounce': 1, 'min_interval_s': 0}, 'stale_after_s': 30}
    assert validate_rule_def(raw) == []
    st = RuleState(parse_rule_def(raw))
    # (when, release) as the runtime hands it: water 30 → 24 → 28 → 34 → 36 → 30 → 24
    water = [30, 24, 28, 34, 36, 30, 24]
    d = _run(st, [(w < 25, w > 35) for w in water])
    # 30 °C at the start is in the dead band and the latch is not known yet:
    # it waits for a threshold instead of guessing
    assert [x.state for x in d] == ['normal', 'true', 'true', 'true', 'false', 'false', 'true']
    assert d[1].want == {'value': 1} and d[4].want == {'value': 0}
    assert parse_rule_def(raw).to_dict()['release'] == 'hp.water_in > 35'


def test_a_bad_release_is_named():
    raw = {'id': 'buffer', 'kind': 'condition', 'target': {'device': 'hp', 'command': 'power'},
           'when': 'hp.t < 25', 'release': 'hp.t >', 'then': {'params': {'value': 1}}}
    assert validate_rule_def(raw, validate_expr=lambda e: 'syntax' if e.endswith('>') else None) == ['release: syntax']


# ── validation ────────────────────────────────────────────────────────────────

def test_validation_speaks_in_words():
    errs = validate_rule_def({'id': 'Bad Id', 'kind': 'steps', 'mode': 'maybe', 'target': {}, 'signal': 'x',
                              'steps': [{'at': 250, 'value': 80}, {'at': 250, 'value': 70}],
                              'release_below': 251, 'timing': {'debounce': 0}})
    text = ' | '.join(errs)
    for want in ('id:', 'mode:', 'target.command', 'steps: two steps share', 'release_below',
                 'timing.debounce', 'normal:'):
        assert want in text, want
    assert any(e.startswith('kind:') for e in validate_rule_def(dict(OV, kind='magic')))
    assert validate_rule_def(OV) == []
    assert validate_rule_def(dict(OV, signal='pv-u1.voltage_l1_n +'), validate_expr=lambda e: 'syntax' if e.endswith('+') else None) == ['signal: syntax']


def test_a_numeric_on_stale_asks_for_that_value_while_blind():
    """Node-RED's OV fails closed to 80 % when its voltage feed goes stale;
    the rule can do the same: a number instead of hold/safe."""
    assert validate_rule_def({**OV, 'on_stale': 80}) == []
    st = RuleState(_rule(mode='armed', on_stale=80))
    _run(st, [231.0] * 3)                                   # normal, full power
    d = st.evaluate(100.0, None, None)                       # the signal went away
    assert d.action == 'run' and d.state == 'stale' and st.want['value'] == 80 and 'asking for value 80' in d.reason
    d = _run(st, [231.0] * 3, t0=200.0)                      # back and low: normal again
    assert st.state == 'normal' and d[2].want['value'] == 100
    # the string form from YAML/UI and the validator agree
    from multibus.rules import _on_stale
    assert _on_stale('80') == 80.0 and _on_stale(75.5) == 75.5 and _on_stale('hold') == 'hold' and _on_stale(None) == 'hold'
    raw = {'id': 'x', 'target': {'device': 'd', 'command': 'power_limit'}, 'kind': 'steps', 'signal': 'd.v',
           'steps': [{'at': 250, 'value': 80}], 'on_stale': 'sometimes'}
    assert any('on_stale' in e for e in validate_rule_def(raw))
    assert not any('on_stale' in e for e in validate_rule_def({**raw, 'on_stale': 80}))
    assert not any('on_stale' in e for e in validate_rule_def({**raw, 'on_stale': '80'}))


# ── the plausibility guard and sample-counted debounce ──────────────────────

def test_a_one_sample_jump_is_held_and_never_reaches_the_fast_step():
    """One Solar API reading of 273 V on all phases, the grid meter far
    under it, put Emergency on. With max_step the reading is held until the next
    sample; a lone artefact changes nothing."""
    st = RuleState(_rule(mode='armed', signal_valid={'min': 100, 'max': 350, 'max_step': 10}))
    _run(st, [246.0] * 3)
    assert st.state == 'normal'
    st.evaluate(98.0, 246.0, 0.5)
    d = st.evaluate(100.0, 273.0, 0.5)                   # the artefact (past the rate limit of the normal want)
    assert d.action == 'ignored' and 'implausible jump +27' in d.reason and st.state == 'normal' and st.guarded == 1
    d = st.evaluate(102.0, 273.0, 2.5)                   # same sample, next tick: still held
    assert d.action == 'ignored' and st.guarded == 1
    d = st.evaluate(105.0, 246.3, 0.5)                   # the next reading is back: forgotten
    assert d.action != 'ignored' and st.state == 'normal'


def test_a_real_jump_is_confirmed_by_the_second_sample_and_acts_at_once():
    st = RuleState(_rule(mode='armed', signal_valid={'max_step': 10}))
    _run(st, [246.0] * 3)
    st.evaluate(98.0, 246.0, 0.5)
    assert st.evaluate(100.0, 258.0, 0.5).action == 'ignored'       # held one poll
    d = st.evaluate(105.0, 258.4, 0.5)                              # confirmed: fast step, no debounce
    assert d.action == 'run' and d.state == 'Emergency' and d.want['value'] == 50
    assert st.snapshot()['guarded'] == 1


def test_without_max_step_nothing_changes():
    st = RuleState(_rule(mode='armed'))
    _run(st, [246.0] * 3)
    d = st.evaluate(100.0, 273.0, 0.5)
    assert d.action == 'run' and d.state == 'Emergency' and st.guarded == 0


def test_the_debounce_counts_distinct_samples_not_ticks():
    """every_s 2 with a 5-s signal: three ticks see the same reading; they are
    one vote, not three."""
    st = RuleState(_rule(mode='armed'))
    _run(st, [231.0] * 3)
    # one 252.6 reading polled at t=10, evaluated at 10, 12, 14 (age grows)
    for now, age in ((100.0, 0.5), (102.0, 2.5), (104.0, 4.5)):
        d = st.evaluate(now, 252.6, age)
        assert d.action == 'hold' and 'debounce 1/3' in d.reason
    d = st.evaluate(105.0, 252.6, 0.5)                   # a second reading
    assert 'debounce 2/3' in d.reason
    d = st.evaluate(110.0, 252.6, 0.5)                   # a third: transition
    assert d.action == 'run' and d.state == 'Severe'


def test_validation_knows_max_step():
    raw = {'id': 'r', 'target': {'device': 'd', 'command': 'c'}, 'kind': 'steps', 'signal': 'd.v',
           'steps': [{'at': 1, 'value': 1}], 'normal': {'value': 100}}
    assert not [e for e in validate_rule_def(dict(raw, signal_valid={'max_step': 10})) if 'signal_valid' in e]
    assert any('max_step' in e for e in validate_rule_def(dict(raw, signal_valid={'max_step': 0})))
    assert any('signal_valid' in e for e in validate_rule_def(dict(raw, signal_valid={'bogus': 1})))


def test_rule_numbers_must_be_finite():
    """F-30 (3.83.0): NaN/±inf are not setpoints, thresholds or stale values."""
    for bad in ({'on_stale': float('inf')}, {'on_stale': 'nan'},
                {'steps': [{'at': 250, 'value': float('nan'), 'label': 'x'}]},
                {'steps': [{'at': 'inf', 'value': 80, 'label': 'x'}]},
                {'release_below': float('-inf')}):
        errs = validate_rule_def(dict(OV, **bad))
        assert errs, bad
    assert validate_rule_def(dict(OV, on_stale=70)) == []


def test_the_runtime_reads_the_release_with_the_same_inputs():
    """_signal hands a condition with a release the pair (when, release),
    aged by the oldest input of either expression."""
    from multibus.rules_runtime import RulesRuntime
    store = {"hp.water_in": (30.0, 100.0), "hp.water_out": (40.0, 90.0)}

    def resolver_factory(_):
        def resolve(name):
            v = store.get(name)
            if v is None:
                return None
            resolve.touched_mono.append(v[1])
            return v[0]
        resolve.touched_mono, resolve.touched_ts, resolve.touched_interval = [], [], []
        return resolve

    rt = RulesRuntime.__new__(RulesRuntime)
    rt._resolver_factory = resolver_factory
    rt._mono = lambda: 110.0
    rule = parse_rule_def({'id': 'buffer', 'kind': 'condition', 'target': {'device': 'hp', 'command': 'power'},
                           'when': 'hp.water_in < 25', 'release': 'hp.water_out > 35',
                           'then': {'params': {'value': 1}}})
    val, age, smono = rt._signal(rule, now=0.0)
    assert val == (False, True) and smono == 90.0 and age == 20.0


# ── a state register as the read-back ("On" stopped every rule) ──

def _power_rule():
    raw = {'id': 'hp-on', 'mode': 'shadow', 'kind': 'condition', 'target': {'device': 'hp', 'command': 'power'},
           'when': 'm.p < -10000', 'then': {'params': {'value': 1}}, 'else': {'params': {'value': 0}},
           'timing': {'debounce': 1, 'min_interval_s': 0}, 'stale_after_s': 30}
    return parse_rule_def(raw)


def test_a_text_read_back_is_never_compared_as_a_number():
    st = RuleState(_power_rule())
    d = _run(st, [True, True, True], actual="On")       # an unmapped state text
    assert all(x.action in ('hold', 'shadow', 'idle', 'sweep') for x in d)


def test_the_runtime_maps_a_state_text_back_to_its_code():
    from types import SimpleNamespace as NS
    from multibus.rules_runtime import RulesRuntime
    rt = RulesRuntime.__new__(RulesRuntime)
    reg = NS(name='iu0_power', enum={'0': 'Off', '1': 'On'})
    rt._find_device = lambda did: (0, None, NS(registers=[reg]))
    cfg = NS(id='hp')
    assert rt._code_of(cfg, 'iu0_power', 'On') == 1.0
    assert rt._code_of(cfg, 'iu0_power', 'Heating') == 'Heating'          # unknown text stays text
    # a device read several ways: the map is on its parts
    rt._find_device = lambda did: (0, None, NS(parts=[(NS(id='default'), NS(registers=[reg]))]))
    assert rt._code_of(cfg, 'iu0_power', 'Off') == 0.0
    st = RuleState(_power_rule())
    d = _run(st, [True], actual=rt._code_of(cfg, 'iu0_power', 'On'))
    assert d[0].action == 'idle' and 'already matches' in d[0].reason


def test_one_rule_that_fails_does_not_stop_the_others(caplog):
    from multibus.rules_runtime import RulesRuntime
    rt = RulesRuntime.__new__(RulesRuntime)
    import threading
    rt._lock = threading.Lock()
    rt.errors = {}
    rt._clock = lambda: 100.0
    rt._mono = lambda: 100.0
    rt.tick_errors, rt.alert_mgr = {}, None
    a, b = _power_rule(), _power_rule()
    a.id, b.id = 'bad', 'good'
    rt.rules = {'bad': a, 'good': b}
    ran = []

    def fake(rule, now, mono):
        if rule.id == 'bad':
            raise ValueError("could not convert string to float: 'On'")
        ran.append(rule.id)
        return [{'rule': rule.id}]
    rt._tick_rule = fake
    assert rt.tick() == [{'rule': 'good'}] and ran == ['good']
