# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A command that takes only listed values (a heat pump's mode, its compressor
limit) is never asked for another one, and it is said (RULE-PAGE-25)."""
import pytest

from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules import OV
from tests.rules.test_rules_api import _feed, _rule_app

HIGH = {'voltage_l1_n': 231, 'voltage_l2_n': 230, 'voltage_l3_n': 231, 'power_limit_pct': 100}
TRIM = {'id': 'trim-u1', 'mode': 'shadow', 'target': {'device': 'pv-u1', 'command': 'power_limit'},
        'kind': 'trim', 'signal': 'pv-u1.voltage_l1_n', 'above': 250, 'below': 240,
        'step': 25, 'min': 0, 'max': 100, 'params': {'revert_s': 0},
        'timing': {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 0}}


@pytest.fixture
def listed(tmp_path):
    """The power limit of an inverter that takes only 0, 50, 70, 80 and 100."""
    inv = _Inverter(sf=-2)
    _cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': inv}, mode='armed')
    real = rt._commands_for

    def commands(cfg):
        out = real(cfg)
        for c in out or []:
            if c['def'].name == 'power_limit':
                c['def'].params['value'].allowed = [0, 50, 60, 70, 80, 100]
        return out
    rt._commands_for = commands
    rt.__dict__.setdefault('_chan_cache', {}).clear()
    return inv, app, client, clock, rt


@needs_tc
def test_a_ceiling_the_command_does_not_take_is_refused_with_those_it_takes(listed):
    _inv, _app, client, _clock, rt = listed
    r = client.post('/api/rules/ov-inv1/clamp', json={'max': 65})
    assert r.status_code == 422 and '0, 50, 60, 70, 80, 100' in r.text
    assert rt.states.get(('ov-inv1', 'pv-u1')) is None or rt.states[('ov-inv1', 'pv-u1')].clamp is None
    for ok in (60, 100, 250):                    # one of them, or above all of them: it never cuts
        assert client.post('/api/rules/ov-inv1/clamp', json={'max': ok}).status_code == 200


@needs_tc
def test_a_ceiling_kept_from_before_sends_nothing_and_is_said(listed):
    inv, app, client, clock, rt = listed
    rt.tick(clock())
    rt.states[('ov-inv1', 'pv-u1')].set_clamp(65, None)          # stored by an older version
    n = len(inv.writes)
    for _ in range(4):
        clock.t += 2
        _feed(app, clock, 'pv-u1', HIGH)
        rt.tick(clock())
    assert len(inv.writes) == n
    u = client.get('/api/rules/ov-inv1').json()['live']['units']['pv-u1']
    assert u['want']['value'] == 65 and u['refused']['value'] == 65
    assert u['refused']['allowed'] == [0, 50, 60, 70, 80, 100]
    said = next(d for d in rt.decisions['ov-inv1'] if d.get('result') == 'rejected')
    assert '65 is not one of' in said['result_reason']
    # lifted: it asks for what it wanted, and nothing is refused any more
    assert client.delete('/api/rules/ov-inv1/clamp').status_code == 200
    for _ in range(20):
        clock.t += 2
        _feed(app, clock, 'pv-u1', HIGH)
        rt.tick(clock())
    assert 'refused' not in client.get('/api/rules/ov-inv1').json()['live']['units']['pv-u1']


@needs_tc
def test_a_trim_that_would_stop_between_them_is_told_at_save(listed):
    _inv, _app, client, _clock, _rt = listed
    r = client.post('/api/rules?dry_run=true', json=TRIM)
    assert r.status_code == 200, r.text
    assert any('0, 50, 60, 70, 80, 100' in w for w in r.json()['warnings'])
    fits = {**TRIM, 'step': 10, 'min': 50, 'max': 80}
    assert 'warnings' not in client.post('/api/rules?dry_run=true', json=fits).json()


@needs_tc
def test_a_save_answers_with_the_version_it_stored(tmp_path):
    _cfg, _app, client, _clock, _rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    a = client.put('/api/rules/ov-inv1', json={**OV, 'label': 'mine'})
    mine = a.json()['etag']
    assert mine == a.headers['ETag']
    assert client.put('/api/rules/ov-inv1', json={**OV, 'label': 'theirs'}).status_code == 200
    r = client.put('/api/rules/ov-inv1', json={**OV, 'label': 'mine again'}, headers={'If-Match': mine})
    assert r.status_code == 412 and r.json()['detail']['current']['label'] == 'theirs'
    c = client.post('/api/rules', json={**OV, 'id': 'ov-new'})
    assert c.json()['etag'] == client.get('/api/rules/ov-new').headers['ETag']
