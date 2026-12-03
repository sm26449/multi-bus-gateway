# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""RULE-TOL-1 (ADR-0055): a rule's read-back tolerance never makes two of its
own outputs look alike.

Prod 2026-11-26 16:59: the armed rule hp-return-room wanted the heat pump off
(power 0), the unit read back On (1), and the rule said "read-back already
matches, nothing to send" — the Samsung power command has no verify tolerance,
so the rule took the default 1.0, and |1 − 0| ≤ 1.0. Every on/off rule was
mute the same way (hp-floor-pv-on's "matches" for want 0 on 2026-11-16)."""
from multibus.rules import RuleState, parse_rule_def, validate_rule_def
from tests.rules.test_rules import _rule as _ov_rule

POWER = {
    'id': 'hp-return-room', 'mode': 'armed',
    'target': {'device': 'samsung-dvm', 'command': 'power'},
    'kind': 'condition', 'when': 'hydro.t_return < 27', 'release': 'hydro.t_buffer_bottom > 32',
    'then': {'params': {'value': 1}}, 'else': {'params': {'value': 0}},
    'stale_after_s': 300, 'on_stale': 1,
    'timing': {'every_s': 10, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 1800},
}

SURPLUS = {
    'id': 'hp-pv-surplus', 'mode': 'armed',
    'target': {'device': 'samsung-dvm', 'command': 'water_out_set'},
    'kind': 'steps', 'signal': 'site.export_w', 'normal': {'value': 35},
    'steps': [{'at': 5000, 'value': 36}, {'at': 15000, 'value': 38}, {'at': 25000, 'value': 42}],
    'release_below': 3000, 'stale_after_s': 120,
    'timing': {'every_s': 10, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 1800},
}


def _parse(raw):
    assert validate_rule_def(raw) == [], validate_rule_def(raw)
    return parse_rule_def(raw)


def test_an_on_off_rule_cannot_read_1_as_0():
    r = _parse(POWER)
    assert sorted(r.output_values()) == [0.0, 1.0, 1.0]
    assert r.readback_tolerance(1.0) == 0.5
    # the parameter's allowed set alone is enough
    lone = _parse(dict(POWER, on_stale='hold', **{'else': None}))     # asks for 1 only
    assert lone.readback_tolerance(1.0) == 1.0 and lone.readback_tolerance(1.0, [0, 1]) == 0.5


def test_one_degree_steps_are_told_apart():
    """35 → 36 under a command with no declared tolerance: a read-back of 35 'matched' 36."""
    assert _parse(SURPLUS).readback_tolerance(1.0) == 0.5


def test_the_rule_params_count_as_an_output():
    """`params` is merged under every want: a value there is one the rule asks for."""
    r = _parse(dict(POWER, params={'value': 30}, then={'params': {'value': 30.6}}, **{'else': {'params': {}}},
                    on_stale='hold'))
    assert 30.0 in r.output_values() and abs(r.readback_tolerance(1.0) - 0.3) < 1e-9


def test_a_tolerance_already_tighter_is_kept_and_the_ov_rule_is_unchanged():
    assert _parse(POWER).readback_tolerance(0.05) == 0.05
    r = _ov_rule()                               # OV steps are ≥ 10 % apart (+ safe 100)
    assert r.readback_tolerance(1.0) == 1.0


def test_trim_and_a_lone_value_keep_the_command_tolerance():
    r = _parse(dict(POWER, **{'else': None}, on_stale='hold'))   # one value only: no gap
    assert r.readback_tolerance(1.0) == 1.0
    trim = _parse({'id': 't', 'mode': 'shadow', 'target': {'device': 'd', 'command': 'c'}, 'kind': 'trim',
                   'signal': 'a.b', 'above': 10, 'below': 5, 'step': 1, 'min': 0, 'max': 100,
                   'stale_after_s': 60, 'timing': {'every_s': 2, 'debounce': 1}})
    assert trim.output_values() == [] and trim.readback_tolerance(0.05) == 0.05


def _sends(st, truth, actual, t):
    """One tick: the condition's truth (False = release → else), the read-back."""
    return st.evaluate(t, truth, 0.5, actual=actual, actual_age_s=1.0, actual_stale_s=600)


def test_the_2026_11_26_sequence_sends_the_off():
    """want 0 (the release went true), the unit reads back 1: the off goes out."""
    r = _parse(POWER)
    r.tolerance = r.readback_tolerance(1.0)          # what the runtime binds now
    st = RuleState(r)
    d = _sends(st, False, 1, 0.0)
    assert d.action == 'run' and d.want['value'] == 0, (d.action, d.reason)
    assert 'already matches' not in d.reason


def test_the_old_default_was_mute():
    """The defect itself, kept as a statement: with 1.0 the same tick sent nothing."""
    r = _parse(POWER)
    r.tolerance = 1.0
    d = _sends(RuleState(r), False, 1, 0.0)
    assert d.action == 'idle' and 'read-back already matches' in d.reason


def test_a_matching_read_back_still_saves_the_send():
    r = _parse(POWER)
    r.tolerance = r.readback_tolerance(1.0)
    d = _sends(RuleState(r), False, 0, 0.0)
    assert d.action == 'idle' and 'read-back already matches' in d.reason


def _bound(rule_raw, command):
    """What RulesRuntime._bind gives a rule aimed at the bundled Samsung command."""
    import json
    from pathlib import Path
    from multibus.control.commands import parse_command_def
    from multibus.control.rules_runtime import RulesRuntime
    tpl = json.loads((Path(__file__).resolve().parents[2] / 'multibus/device_templates/samsung_mim_b19n.json')
                     .read_text())['device_template']
    cd = parse_command_def(command, tpl['commands'][command])
    rt = RulesRuntime.__new__(RulesRuntime)
    rt._targets = lambda rule: [(object(), None)]
    rt._commands_for = lambda cfg: [{'def': cd, 'enabled': True}]
    r = _parse(rule_raw)
    assert rt._bind(r) is None
    return r


def test_the_runtime_binds_the_samsung_power_rule_at_half_a_step():
    assert _bound(POWER, 'power').tolerance == 0.5          # no declared tolerance: capped default


def test_a_declared_verify_tolerance_is_kept_as_the_device_resolution():
    """water_out_set declares 0.5 (its 0.1 °C register): schedule entries 0.1 apart must not
    tighten it under what the device can hold — that would re-send every reassert."""
    raw = {'id': 'sched', 'mode': 'armed', 'target': {'device': 'samsung-dvm', 'command': 'water_out_set'},
           'kind': 'schedule', 'schedule': [{'days': 'all', 'at': '06:00', 'value': 35.0},
                                            {'days': 'all', 'at': '22:00', 'value': 35.1}],
           'stale_after_s': 120, 'timing': {'every_s': 10, 'debounce': 1}}
    assert _bound(raw, 'water_out_set').tolerance == 0.5
