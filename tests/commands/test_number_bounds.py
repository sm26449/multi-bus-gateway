# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The number that goes out is the one that was asked, within its bounds (CMD-NUM-1, 2, 3)."""
from types import SimpleNamespace as NS

import pytest

from multibus.codec.encoder import RegisterEncoder
from multibus.control.commands import mqtt_payload, normalize_params, parse_command_def, run_command
from tests.commands.test_commands import _Inverter
from tests.commands.test_raw_dispatch import _gw
from tests.endpoints.test_endpoints import needs_tc


def _run(value, tolerance=0, param=None, **reg):
    inv = _Inverter()
    r = NS(**{'name': 'r', 'address': 60, 'register_type': 'holding', 'data_type': 'uint16', 'scale': 1, **reg})
    cmd = parse_command_def('limit', {'params': {'value': param or {}}, 'settle_s': 0,
                                      'writes': [{'register': 'r', 'value': '${value}'}],
                                      'verify': [{'read': 'r', 'expect': '${value}', 'tolerance': tolerance}]})
    return run_command(cmd, normalize_params(cmd, {'value': value}), inv, {'r': r}), inv


@pytest.mark.parametrize('value, reg, param, word', [
    (25.6, {'write_max': 25.6}, None, 25),
    (25.6, {}, {'max': 25.6}, 25),                       # the parameter's bound, on a register without one
    (0.4, {'write_min': 0.4}, None, 1),
    (25.5, {'write_max': 25.6}, None, 25),               # 26 would be over it too
    (25.4, {'write_max': 30}, None, 25),
    (0.29, {'write_max': 0.29, 'scale': 100}, None, 29),    # 28.999… is no fraction
    (-25.6, {'write_min': -25.6, 'scale': -1}, None, 25)])
def test_rounding_never_goes_past_a_bound(value, reg, param, word):
    res, inv = _run(value, 1, param, **reg)
    assert res['status'] == 'success' and inv.mem[60] == word


def test_a_value_no_register_can_hold_within_its_bounds_is_refused():
    res, inv = _run(25.6, 1, write_min=25.5, write_max=25.7)
    assert res['status'] == 'rejected' and 'within its bounds' in res['reason'] and inv.writes == []


def test_a_double_keeps_its_fraction():
    res, inv = _run(0.49, 0, {'max': 1}, data_type='double')
    assert res['status'] == 'success' and res['after'] == {'r': 0.49}


@pytest.mark.parametrize('value', [2**53 + 1, str(2**53 + 1)])
def test_a_64_bit_integer_is_written_and_checked_to_its_last_digit(value):
    res, inv = _run(value, 0, {'max': 2**54}, data_type='uint64', write_max=2**54)
    assert res['status'] == 'success' and res['params'] == {'value': 2**53 + 1} and res['after'] == {'r': 2**53 + 1}
    inv.write = lambda *a, **k: (True, None)
    inv.mem.update({63: 0})                              # …992 on the device
    r = NS(name='r', address=60, register_type='holding', data_type='uint64', scale=1)
    cmd = parse_command_def('x', {'params': {'value': {}}, 'writes': [{'register': 'r', 'value': '${value}'}],
                                  'verify': [{'read': 'r', 'expect': '${value}'}], 'settle_s': 0})
    assert run_command(cmd, {'value': 2**53 + 1}, inv, {'r': r})['status'] == 'mismatch'
    assert mqtt_payload(r, 2**53 + 1, {}) == str(2**53 + 1)


def test_a_number_too_large_for_anything_is_refused_with_a_reason():
    cmd = parse_command_def('x', {'params': {'value': {'max': 5}}})
    with pytest.raises(ValueError, match='finite'):
        normalize_params(cmd, {'value': 10**400})


@needs_tc
def test_a_raw_write_at_its_maximum_stays_under_it(tmp_path, monkeypatch):
    g = _gw(tmp_path, monkeypatch)
    rule = next(r for r in g.app.state.template_registry._templates['ctrl_tpl'].registers if r.name == 'setpoint')
    rule.write_max = 25.6
    r = g.client.post('/api/devices/ctrl/write', json={'address': 200, 'value': 25.6})
    assert r.status_code == 200 and r.json()['written'] == 25 and g.fakes['ctrl'].writes == [(200, 25)]
    assert RegisterEncoder.value_within(30, 'uint16', 1.0, 0.0, 0, 50) == 30
