# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The go-e map says whether a car is there (AUD-ACQ-6)."""
import json
import re
from pathlib import Path

import pytest

from multibus.codec.value_decode import apply_corrections
from multibus.core.expressions import evaluate
from multibus.device_template import parse_template, validate_template
from tests.bus.test_rtu_tap import reg

TPL = Path('multibus/device_templates/go_e_charger.json')


@pytest.mark.parametrize('code,label,car', [(0, 'Unknown or defective', 0), (1, 'Ready, no car', 0), (2, 'Charging', 1),
                                            (3, 'Waiting for the car', 1), (4, 'Finished, car connected', 1)])
def test_each_state_gives_a_label_and_a_car(code, label, car):
    raw = json.loads(TPL.read_text())
    assert not validate_template(raw)
    t = parse_template(raw)
    rows = {r.name: r for r in t.registers}
    calcs = {c.name: c for c in t.calculated}
    # what the store holds after the row's own decoding: a formula reads that, not the wire
    store = {'car_state': apply_corrections(code, rows['car_state'])}
    assert evaluate(calcs['ev_connected'].expr, lambda n: store[n]) == car
    state = evaluate(calcs['ev_status'].expr, lambda n: store[n])
    assert apply_corrections(state, reg(0, 'ev_status', 'float', enum=calcs['ev_status'].enum)) == label


def test_no_formula_of_a_bundled_map_does_sums_with_a_label():
    """A row with an enum is stored as its text: arithmetic or a comparison with a number on it never has a value.
    ``state_is(row, "a state")`` is how a formula asks, and the states it names are the row's own."""
    from multibus.core.expressions import validate_expression
    bad = []
    for p in sorted(TPL.parent.glob('*.json')):
        t = parse_template(json.loads(p.read_text()))
        texts = {r.name: set(r.enum.values()) for r in t.registers if getattr(r, 'enum', None)}
        for c in t.calculated:
            sums = re.sub(r'state_is\([^)]*\)', '1', c.expr)
            wrong = [w for row, said in re.findall(r'state_is\(\s*([\w.]+)\s*,([^)]*)\)', c.expr)
                     for w in re.findall(r'["\']([^"\']+)["\']', said) if w not in texts.get(row, ())]
            if set(texts) & set(validate_expression(sums)[2] or []) or wrong:
                bad.append(f'{p.stem}: {c.name} {wrong}')
    assert bad == []
