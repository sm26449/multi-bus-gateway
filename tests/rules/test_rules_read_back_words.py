# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A rule compares what the device reads back with what the wanted value is WRITTEN AS, not with
the value itself: "run" 1 (forward) is the command word 6, and the word 1 is a stopped motor."""
import glob
import json
import os

import pytest

from multibus.control.commands import parse_command_def
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_disarm_never_refused import _driven, ids  # noqa: F401
from tests.rules.test_rules_api import _feed
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule

WORD = 0x2000


def _words(drive):
    return [v[0] for a, v in drive.writes if a == WORD]


def _run(value, **over):
    return _rule('r', 'schedule', ALWAYS, value, target={'device': 'vfd1', 'command': 'run'}, **over)


@needs_tc
def test_a_stopped_motor_is_not_taken_for_a_running_one(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    _feed(app, ck, 'vfd1', {'command_word': 1})
    assert client.post("/api/rules", json=_run(1)).status_code == 200
    rt.tick()
    assert _words(drive)[-1:] == [6]


@needs_tc
def test_a_motor_that_already_runs_gets_no_second_start(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    _feed(app, ck, 'vfd1', {'command_word': 6})
    assert client.post("/api/rules", json=_run(1)).status_code == 200
    d = rt.tick()[0]
    assert not _words(drive) and 'already matches' in d['reason'] and d['actual'] == 1


@needs_tc
def test_a_word_no_value_is_written_as_never_matches(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    _feed(app, ck, 'vfd1', {'command_word': 2})
    assert client.post("/api/rules", json=_run(2)).status_code == 200
    assert rt.tick()[0]['actual'] == 'command_word 2'
    assert _words(drive)[-1:] == [10]


@needs_tc
@pytest.mark.parametrize('word, sent', [(1, True), (6, False), (None, False)])
def test_the_right_frequency_on_a_stopped_motor_is_not_enough(tmp_path, word, sent):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    _feed(app, ck, 'vfd1', {'frequency_command': 30, **({} if word is None else {'command_word': word})})
    assert client.post("/api/rules", json=_rule('r', 'schedule', ALWAYS, 30)).status_code == 200
    rt.tick()
    assert bool(drive.writes) is sent


@needs_tc
def test_a_limit_read_back_before_its_flag_was_is_not_a_disagreement(tmp_path):
    """The value agrees; the flag's reading is older than the rule's own write: it says nothing yet."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    _feed(app, ck, 'vfd1', {'frequency_command': 10, 'command_word': 1})
    assert client.post("/api/rules", json=_rule('r', 'schedule', ALWAYS, 30)).status_code == 200
    rt.tick()
    n = len(drive.writes)
    assert n
    (rule,), (st,) = rt.rules.values(), rt.states.values()
    cfg = rt._targets(rule)[0][0]
    now = rt._mono()
    st.last_cmd_ts, st.readback_floor = now - 2, None
    ages = {'frequency_command': 1.0, 'command_word': 3.0}
    rt._read_back = lambda c, reg: ({'frequency_command': 30.0, 'command_word': 1.0}[reg], ages[reg], 60.0)
    assert rt._holds(rule, cfg, {'value': 30}) is True
    ages['command_word'] = 1.0                          # read after the write, and still stopped
    assert rt._holds(rule, cfg, {'value': 30}) is False


@needs_tc
def test_an_inverter_limit_switched_off_from_outside_is_sent_again(tmp_path, ids):  # noqa: F811
    """RP-2: WMaxLim_Ena cleared by the Datamanager or Solar.web while WMaxLimPct still reads the limit."""
    inv, (cfg, app), client, clock, rt = _driven(tmp_path, ids)
    n = len(inv.writes)
    reasons = []
    for i in range(90):
        clock.t += 2
        _feed(app, clock, 'pv-u2', {'voltage_l1_n': 252.6, 'voltage_l2_n': 230, 'voltage_l3_n': 231})
        _feed(app, clock, 'pv-u1', {'power_limit_pct': 60, 'power_limit_enabled': 1 if i < 5 else 0})
        reasons += [d['reason'] for d in rt.tick(clock()) if d['rule'] == 'h']
        if i < 5:
            assert len(inv.writes) == n                              # in force: nothing to send
        if len(inv.writes) > n:
            break
    assert any('not in force' in r for r in reasons)
    assert inv.writes[n][0] == 40232 and inv.writes[n][1][0] == 6000 and inv.writes[n][1][4] == 1


@needs_tc
@pytest.mark.parametrize('limit, force, reads', [(16, 0, 16), (6, 1, 0), (6, 0, 6)])
def test_a_chargers_current_is_read_from_the_register_that_carries_it(tmp_path, limit, force, reads):
    from types import SimpleNamespace
    app, client, rt, drive, ck = _drive_app(tmp_path)
    path = glob.glob(os.path.join(os.path.dirname(__file__), '../../multibus/device_templates/go_e*.json'))[0]
    with open(path, encoding='utf-8') as f:
        cd = parse_command_def('charge_at', _commands(json.load(f))['charge_at'])
    rule = SimpleNamespace(id='x', param='value', params={}, safe_params=dict(cd.safe or {}),
                           readback_tolerance=lambda d, a: d, target={'device': 'vfd1', 'command': 'charge_at'})
    rt._commands_for = lambda cfg: [{'def': cd, 'enabled': True}]
    assert rt._bind(rule) is None and rule.target['_readback'] == 'ev_current_limit'
    rt._read_back = lambda cfg, reg: ({'ev_current_limit': limit, 'force_state': force}.get(reg), 0.0, 60.0)
    assert rt._actual(rule, SimpleNamespace(id='vfd1'))[0] == reads


@needs_tc
@pytest.mark.parametrize('held, reads', [(306, 50), (406, 150), (0, 0), (256, 'compressor_limit 256'), (50, 'compressor_limit 50')])
def test_a_limit_with_no_verify_is_read_as_it_is_written(tmp_path, held, reads):
    """The heat pump's compressor limit holds 256 + the percentage, and its command says so only where it writes."""
    from types import SimpleNamespace
    app, client, rt, drive, ck = _drive_app(tmp_path)
    path = os.path.join(os.path.dirname(__file__), '../../multibus/device_templates/samsung_mim_b19n.json')
    with open(path, encoding='utf-8') as f:
        cd = parse_command_def('compressor_limit', _commands(json.load(f))['compressor_limit'])
    rule = SimpleNamespace(id='x', param='value', params={}, safe_params=dict(cd.safe or {}),
                           readback_tolerance=lambda d, a: d, target={'device': 'vfd1', 'command': 'compressor_limit'})
    rt._commands_for = lambda cfg: [{'def': cd, 'enabled': True}]
    assert rt._bind(rule) is None and rule.target['_readback'] == 'compressor_limit'
    rt._read_back = lambda cfg, reg: (held, 0.0, 60.0)
    assert rt._actual(rule, SimpleNamespace(id='vfd1'))[0] == reads
    assert not drive.writes


def _commands(o):
    if isinstance(o, dict):
        if isinstance(o.get('commands'), dict):
            return o['commands']
        for v in o.values():
            got = _commands(v)
            if got:
                return got
    return {}


@needs_tc
def test_for_every_built_in_command_each_allowed_value_reads_back_as_itself(tmp_path):
    from types import SimpleNamespace
    app, client, rt, drive, ck = _drive_app(tmp_path)
    seen = 0
    for path in sorted(glob.glob(os.path.join(os.path.dirname(__file__), '../../multibus/device_templates/*.json'))):
        with open(path, encoding='utf-8') as f:
            cmds = _commands(json.load(f))
        for name, raw in cmds.items():
            cd = parse_command_def(name, raw)
            p = cd.params.get('value')
            if p is None or not p.allowed or not cd.verify:
                continue
            from multibus.control.commands import evaluate
            rule = SimpleNamespace(id='x', param='value', params={}, safe_params=dict(cd.safe or {}),
                                   readback_tolerance=lambda d, a: d, target={'device': 'vfd1', 'command': name})
            rt._commands_for = lambda cfg, _d=cd: [{'def': _d, 'enabled': True}]
            assert rt._bind(rule) is None, (path, name)
            for v in p.allowed:
                read = {r['read']: evaluate(r['expect'], {'value': v}) for r in cd.verify if r.get('read')}
                rt._read_back = lambda cfg, reg, _r=read: (_r.get(reg), 0.0, 60.0)
                assert rt._actual(rule, SimpleNamespace(id='vfd1'))[0] == v, (path, name, v)
                seen += 1
    assert seen > 20
