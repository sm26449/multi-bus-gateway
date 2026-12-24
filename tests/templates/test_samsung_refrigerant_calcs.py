# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Samsung MIM template derives the refrigerant-side numbers an operator reads a
heat pump by: suction and discharge superheat, the lift between condensing and
evaporating saturation, and the evaporator approach (template 1.6.5)."""
import json
from pathlib import Path

import pytest

from multibus.core.expressions import evaluate, validate_expression
from multibus.device_template import parse_template, validate_template

TPL = Path('multibus/device_templates/samsung_mim_b19n.json')
SAMPLE = {'suction_temperature': -25.0, 'evaporating_saturation_temperature': -26.0,
          'discharge_temperature': 74.0, 'condensing_saturation_temperature': 36.0,
          'outdoor_temperature': -3.0}


def _calcs():
    raw = json.loads(TPL.read_text())
    assert not validate_template(raw), validate_template(raw)
    t = parse_template(raw)
    return {c['name']: c for c in raw['device_template']['calculated']}, t


@pytest.mark.parametrize('name,want', [('suction_superheat', 1.0), ('discharge_superheat', 38.0),
                                       ('refrigerant_lift', 62.0), ('evaporator_approach', 23.0)])
def test_the_refrigerant_numbers_are_derived_from_the_registers(name, want):
    calcs, t = _calcs()
    c = calcs[name]
    assert c['unit'] == 'K' and c['category'] == 'compressor'
    ok, err = validate_expression(c['expr'], check_places=False)[:2]
    assert ok, err
    regs = {r.name for r in t.registers}
    assert all(k in regs for k in SAMPLE if k in c['expr'])           # every input is a register of the map
    assert evaluate(c['expr'], lambda n: SAMPLE[n]) == pytest.approx(want)
