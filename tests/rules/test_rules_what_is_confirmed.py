# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a page needs to name what a person confirms (ADR-0087): the value's
unit and bounds, who else is armed on the same channel, and what a save of the
draft — not of the stored rule — would do."""
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _rule_app
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule


def _put(client, body, **q):
    return client.put(f"/api/rules/{body['id']}", json=body, params=q)


@needs_tc
def test_a_rule_says_the_unit_and_bounds_of_what_it_asks_for(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post("/api/rules", json=_rule('pace', 'schedule', ALWAYS, 30, 0)).status_code == 200
    asks = client.get("/api/rules").json()['rules'][0]['asks']
    p = next(c['def'] for c in rt._commands_for(rt._find_device('vfd1')[1]) if c['def'].name == 'run_at').value_param
    assert asks['unit'] == p.unit == 'Hz' and (asks.get('min'), asks.get('max')) == (p.min, p.max) and asks['command']


@needs_tc
def test_the_other_armed_rules_of_the_channel_are_named_and_only_those(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    for body in (_rule('low', 'optimize', ALWAYS, 20, 0), _rule('high', 'safety', ALWAYS, 10, 0),
                 {**_rule('trial', 'manual', ALWAYS, 40, 0), 'mode': 'shadow'}):
        assert client.post("/api/rules", json=body).status_code == 200
    by = {r['id']: r['rivals'] for r in client.get("/api/rules").json()['rules']}
    assert [x['rule'] for x in by['trial']] == ['high', 'low'] and by['trial'][0]['units'] == ['vfd1']
    assert [x['rule'] for x in by['low']] == ['high'] and [x['rule'] for x in by['high']] == ['low']
    assert client.post("/api/rules/high/enable", json={'enabled': False}).status_code == 200
    assert [x['rule'] for x in client.get("/api/rules/trial").json()['rivals']] == ['low']


@needs_tc
def test_a_dry_run_answers_for_the_draft_and_stores_nothing(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2), 'pv-u2': _Inverter(sf=-2)})
    body = client.get("/api/rules/ov-inv1").json()['raw']
    body = {k: v for k, v in body.items() if k not in ('mode', 'enabled')}
    d = _put(client, {**body, 'target': {'device': 'pv-u2', 'command': 'power_limit'}}, dry_run=True).json()
    assert d['would'] == 'update' and d['asks']['unit'] == '%' and d['starts_over'] is True and d['rivals'] == []
    assert client.get("/api/rules/ov-inv1").json()['target']['device'] == 'pv-u1'
    assert _put(client, {**body, 'release_below': 247}, dry_run=True).json()['starts_over'] is True
    # the name is not what it asks for: nothing is forgotten; an unchanged one neither
    assert _put(client, {**body, 'label': 'Another name'}, dry_run=True).json()['starts_over'] is False
    same = _put(client, body, dry_run=True).json()
    assert same['would'] == 'unchanged' and same['starts_over'] is False


@needs_tc
def test_a_draft_names_the_parameter_it_sets_and_a_broken_target_breaks_no_list(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post("/api/rules", json=_rule('pace', 'schedule', ALWAYS, 30, 0)).status_code == 200
    cdef = next(c['def'] for c in rt._commands_for(rt._find_device('vfd1')[1]) if c['def'].name == 'run_at')
    cdef.params['pct'] = type(cdef.value_param)(name='pct', unit='%')
    draft = _rule('new', 'optimize', ALWAYS, 30, 0)
    assert rt.drives({**draft, 'target': {**draft['target'], 'param': 'pct'}})['asks']['param'] == 'pct'
    # a file edited by hand: the list still answers, for every rule
    rt.rules['pace'].target['command'] = ['run_at']
    r = client.get("/api/rules")
    assert r.status_code == 200 and r.json()['rules'][0]['asks'] == {}
