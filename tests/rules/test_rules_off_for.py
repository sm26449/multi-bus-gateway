# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""`timing.off_for_s` (ADR-0075): the wait towards off, apart from the wait towards on."""
from multibus.control.rules import RuleState, parse_rule_def, validate_rule_def
from tests.rules.test_rules_timers import PUMP, _rule, _Run, _sent


def test_starts_slowly_and_stops_at_once():
    run = _Run(RuleState(_rule({'for_s': 60, 'off_for_s': 0})))
    assert _sent(run.feed(*[True] * 12)) == []                      # 55 s wanted: not yet
    assert _sent(run.feed(True)) == [25]
    assert _sent(run.feed(False)) == [0]                            # the first sample that says off
    assert _sent(run.feed(*[True] * 5, False, *[True] * 12)) == []  # the wait starts again


def test_starts_at_once_and_stops_slowly():
    run = _Run(RuleState(_rule({'off_for_s': 30})))
    assert _sent(run.feed(True)) == [25]
    held = run.feed(*[False] * 6)
    assert _sent(held) == [] and 'for 25/30 s' in held[-1].reason
    assert _sent(run.feed(False)) == [0]


def test_debounce_and_minimum_run_still_hold():
    run = _Run(RuleState(_rule({'off_for_s': 0, 'debounce': 3})))
    assert _sent(run.feed(True, True, True)) == [25]
    assert _sent(run.feed(False, False)) == [] and _sent(run.feed(False)) == [0]
    run = _Run(RuleState(_rule({'off_for_s': 0, 'min_on_s': 60})))
    assert _sent(run.feed(True)) == [25] and _sent(run.feed(*[False] * 10)) == []


def test_absent_is_for_s_both_ways_and_is_not_written():
    r = _rule({'for_s': 30})
    assert r.timing.off_for_s is None and 'off_for_s' not in r.to_dict()['timing']
    run = _Run(RuleState(r))
    assert _sent(run.feed(*[True] * 7)) == [25] and _sent(run.feed(*[False] * 6)) == []
    assert _sent(run.feed(False)) == [0]
    assert _rule({'off_for_s': 0}).to_dict()['timing']['off_for_s'] == 0


def test_what_is_refused():
    def errs(**over):
        return ' '.join(validate_rule_def(dict(PUMP, **over)))
    t = dict(PUMP['timing'])
    assert 'off_for_s' in errs(timing=dict(t, off_for_s=-1)) and 'off_for_s' in errs(timing=dict(t, off_for_s='soon'))
    assert 'means off' in errs(timing=dict(t, off_for_s=0), **{'else': None})
    assert parse_rule_def(dict(PUMP, timing=dict(t, off_for_s=5))).timing.off_for_s == 5


def test_letting_go_is_off_too():
    run = _Run(RuleState(_rule({'for_s': 60, 'off_for_s': 0}, **{'else': None}, off_value=0)))
    assert _sent(run.feed(*[True] * 13)) == [25]
    last, = run.feed(False)
    assert last.changed and last.want is None                       # at once, not after the minute
