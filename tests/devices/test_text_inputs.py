# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""UC-G1: a field decoded to text never gives a formula a value. A save that
starts reading one is refused with the reason; what is stored already keeps
working as it did, and can always be edited."""
from types import SimpleNamespace

import pytest
import yaml

from multibus.core import expressions
from tests.commands.test_commands import _Inverter
from tests.devices.test_devices_api import make_app
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules import OV
from tests.rules.test_rules_api import _rule_app

STATE = {'name': 'run_state', 'expr': '1 + 1', 'enum': {'2': 'Running'}}


@pytest.mark.parametrize('expr,refs', [
    ('inv.state + inv.p', ['inv.p', 'inv.state']),
    ('fresh(inv.state)', []),
    ('inv.p if count_fresh(inv.state, inv.q) else 0', ['inv.p']),
    ('age(inv.state) + prev(inv.state)', ['inv.state']),
    ('first(inv.state, x[1])', ['inv.state', 'x[1]']),
    ('not a formula', []),
])
def test_the_values_a_formula_computes_with(expr, refs):
    assert expressions.value_refs(expr) == refs


def test_the_text_fields_of_a_device_are_its_decoded_and_string_registers():
    from multibus.devices.text_inputs import text_fields
    reg = lambda name, **kw: SimpleNamespace(**{'name': name, 'enum': None, 'bits': None, 'data_type': 'uint16', **kw})  # noqa: E731
    cfg = SimpleNamespace(
        get_device=lambda d: object() if d == 'inv' else None,
        unit_registers=lambda dev, shared: [reg('p'), reg('state', enum={1: 'on'}), reg('flags', bits={0: 'a'}),
                                            reg('serial', data_type='string:16')],
        load_calculated=lambda d: [{'name': 'eff', 'expr': 'p'}, STATE])
    assert text_fields(cfg, 'inv') == {'state', 'flags', 'serial', 'run_state'}
    assert text_fields(cfg, 'plant') == set()


@needs_tc
def test_a_rule_that_starts_reading_a_text_field_is_refused_with_the_reason(tmp_path):
    cfg, app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    cfg.save_calculated('pv-u1', [dict(STATE)])
    bad = dict(OV, id='txt', signal='pv-u1.run_state')
    for q in ('', '?dry_run=true'):
        r = client.post('/api/rules' + q, json=bad)
        assert r.status_code == 422 and 'decoded to text' in r.json()['detail']['fields']['signal'], r.text
        r = client.put('/api/rules/ov-inv1' + q, json=dict(OV, signal='pv-u1.run_state'))
        assert r.status_code == 422, r.text
    assert 'txt' not in rt.rules and rt.rules['ov-inv1'].signal == OV['signal']
    got = client.post('/api/rules/import', json={'yaml': yaml.safe_dump({'rules': [bad]}), 'apply': True}).json()
    assert got['rules'][0]['status'] == 'invalid' and 'decoded to text' in got['rules'][0]['errors'][0]
    # asking whether it is there is not computing with it
    ok = dict(OV, id='ok', signal='pv-u1.voltage_l1_n if fresh(pv-u1.run_state) else 230')
    assert client.post('/api/rules', json=ok).status_code == 200


@needs_tc
def test_a_stored_rule_that_reads_one_is_still_edited_and_disarmed(tmp_path):
    cfg, app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    raw = dict(OV, id='old', signal='first(pv-u1.run_state, pv-u1.voltage_l1_n)')
    assert client.post('/api/rules', json=raw).status_code == 200       # no such field yet
    cfg.save_calculated('pv-u1', [dict(STATE)])
    r = client.put('/api/rules/old', json=dict(raw, label='renamed'))
    assert r.status_code == 200 and rt.rules['old'].label == 'renamed', r.text
    assert client.post('/api/rules/old/mode', json={'mode': 'shadow'}).status_code == 200


@needs_tc
def test_a_new_formula_on_a_text_field_is_refused_and_a_stored_one_is_told(tmp_path):
    cfg, client = make_app(tmp_path)
    url = '/api/devices/umg512/calculated'
    body = {'calculated': [dict(STATE), {'name': 'twice', 'expr': 'run_state * 2'}]}
    r = client.post(url, json=body)
    assert r.status_code == 422 and "reads 'run_state'" in r.text, r.text
    assert cfg.load_calculated('umg512') == []
    cfg.save_calculated('umg512', body['calculated'])                    # as an older version stored it
    r = client.post(url, json={'calculated': body['calculated'] + [{'name': 'three', 'expr': '1 + 2'}]})
    assert r.status_code == 200, r.text
    assert any("reads 'run_state'" in w for w in r.json()['warnings'])
