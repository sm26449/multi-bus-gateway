# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The regulators this project hands out (kind: trim) come to rest on a loop that answers late: the recipes of
docs/rules.md and the presets of the bundled templates, run by the real rule against a simulated plant."""
import json
import re
from pathlib import Path

import pytest
import yaml

from multibus.control.rules import RuleState, parse_rule_def

ROOT = Path(__file__).resolve().parents[2]
TARGET = {'device': 'd', 'command': 'c', 'param': 'value'}


def _recipe(rid):
    text = (ROOT / 'docs' / 'rules.md').read_text(encoding='utf-8')
    return next(r for b in re.findall(r'```yaml\n(.*?)```', text, re.S) if f'- id: {rid}\n' in b
                for r in yaml.safe_load(b) if r['id'] == rid)


def _run(raw, meter_reads, delay, meter, seconds, ramp=None, whole=False):
    """(what the device holds, the signal) each second. A value is taken ``delay`` after it is sent, then
    reached at ``ramp`` units a second."""
    rule = parse_rule_def({**raw, 'target': TARGET, 'mode': 'armed', 'enabled': True})
    st, every = RuleState(rule), int(rule.timing.every_s)
    asked, target, held, seen, out = [], 0.0, 0.0, None, []
    for t in range(seconds):
        if asked and asked[0][0] <= t:
            target = asked.pop(0)[1]
        held = target if ramp is None else held + max(-ramp, min(ramp, target - held))
        signal = meter_reads(held)
        if t % meter == 0:
            seen = (t, signal)
        if t % every == 0:
            d = st.evaluate(1e6 + t, seen[1], float(t - seen[0]), actual=target, actual_age_s=0.0, actual_stale_s=600.0,
                            sample_ts=1e6 + seen[0])
            if d.action in ('run', 'reassert'):
                v = float(st.commanded['value'])
                asked.append((t + delay, float(round(v)) if whole else v))
        out.append((held, signal))
    return out


def _turns(values):
    """How often it goes the other way."""
    ways = [b > a for a, b in zip(values, values[1:]) if b != a]
    return sum(a != b for a, b in zip(ways, ways[1:]))


@pytest.mark.parametrize('rid', ['vfd-surplus', 'pool-solar'])
@pytest.mark.parametrize('kw', [0.75, 2.2, 7.5, 22])
def test_a_pump_on_the_surplus_comes_to_rest_whatever_its_size(rid, kw):
    """In watts and with a fixed step it swung for ever from 2.2 kW up, by the delay."""
    r = _recipe(rid)
    assert '/ 22' in r['signal']                                  # % of the motor's own power
    for delay, ramp in ((1, 10), (5, 2), (10, 2), (20, 1), (25, .5)):
        for share in (.35, .7, .9):
            surplus = kw * 1000 * (.25 + share)
            out = _run(r, lambda hz: (surplus - kw * 1000 * (hz / 50) ** 3) / (kw * 10), delay, 2, 3600, ramp)
            tail = out[-900:]
            at = (rid, kw, delay, share, tail[-1])
            assert _turns([h for h, _s in tail]) == 0 and min(s for _h, s in out) >= 0, at      # no swing, nothing bought
            assert r['below'] <= tail[-1][1] <= r['above'] + 10, at


def test_the_only_regulator_in_the_bundled_templates_is_the_one_simulated_here():
    found = [(f.stem, r['id']) for f in sorted((ROOT / 'multibus' / 'device_templates').glob('*.json'))
             for r in (lambda d: d.get('device_template', d))(json.loads(f.read_text(encoding='utf-8'))).get('rules') or []
             if r.get('kind') == 'trim']
    assert found == [('deye_hybrid_1p', 'charge_from_excess')]


@pytest.mark.parametrize('pace', [600, 60])
@pytest.mark.parametrize('volts', [44, 51, 58])
def test_the_charge_from_the_surplus_comes_to_rest(pace, volts):
    d = json.loads((ROOT / 'multibus' / 'device_templates' / 'deye_hybrid_1p.json').read_text(encoding='utf-8'))
    r = next(x for x in d['device_template']['rules'] if x['id'] == 'charge_from_excess')
    r = {**r, 'timing': {**r['timing'], 'min_interval_s': pace}}
    for surplus in (1000, 3000, 8000, 16000):
        for delay in (5, 20, 45):
            out = _run(r, lambda a: surplus - a * volts, delay, 2, 8 * 3600 if pace == 600 else 7200, whole=True)
            (amps, export), held = out[-1], [h for h, _s in out]
            assert _turns(held) <= 1, (surplus, delay)            # at most one step back at the end
            assert abs(export) <= 50 + volts or amps == 180, (surplus, delay, amps, export)
