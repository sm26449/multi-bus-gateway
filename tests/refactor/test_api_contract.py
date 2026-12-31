# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The API contract (ADR-0096): what was promised is still promised, and is what a running gateway answers.

``api_contract.json`` is the promise as it was given. After a new line in ``contract.STABLE``:
``MBG_WRITE_API_CONTRACT=1 pytest tests/refactor/test_api_contract.py``; it refuses to drop one while the number stays."""
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from multibus.core import api_contract as contract
from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _audit
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _feed, _rule_app

HERE = Path(__file__).resolve().parent
GIVEN = HERE / 'api_contract.json'
DOC = (HERE.parents[1] / 'docs' / 'api-contract.md').read_text()
TYPES = {'n': (int, float), 's': (str,), 'b': (bool,), 'o': (dict,), 'l': (list,)}


def broken(given, api, stable):
    """What was promised under this number and is not any more."""
    if api != given['api']:
        return []
    return [f'{route} {field}' for route, fields in given['stable'].items() for field, kind in {**fields, '': None}.items()
            if route not in stable or (field and stable[route].get(field) != kind)]


def test_a_promise_is_taken_back_only_with_a_new_number():
    given = json.loads(GIVEN.read_text()) if GIVEN.exists() else {'api': contract.API, 'stable': {}}
    gone = broken(given, contract.API, contract.STABLE)
    assert not gone, f'promised under API {contract.API}: raise contract.API, and say in CHANGELOG what a client has to change'
    now = {'api': contract.API, 'stable': contract.STABLE}
    if os.environ.get('MBG_WRITE_API_CONTRACT'):
        GIVEN.write_text(json.dumps(now, indent=1) + '\n')
    assert json.loads(GIVEN.read_text()) == now, 'new in the contract: write it down (see the top of this file)'


def test_the_guard_sees_a_field_or_a_route_gone_and_a_type_changed():
    given = {'api': 1, 'stable': {'GET /a': {'x': 'n', 'y': 's'}, 'GET /b': {}}}
    ok = {'GET /a': {'x': 'n', 'y': 's', 'z': 'b'}, 'GET /b': {}, 'GET /c': {}}
    assert broken(given, 1, ok) == []
    assert broken(given, 1, {**ok, 'GET /a': {'x': 'n'}}) == ['GET /a y']
    assert broken(given, 1, {**ok, 'GET /a': {'x': 's', 'y': 's'}}) == ['GET /a x']
    assert broken(given, 1, {'GET /a': ok['GET /a']}) == ['GET /b ']
    assert broken(given, 2, {}) == []


def test_every_route_of_it_exists_and_is_in_the_text():
    routes = {' '.join(line.split()[:2]) for line in (HERE / 'route_snapshot.txt').read_text().splitlines()}
    assert set(contract.STABLE) <= routes
    for route in contract.STABLE:
        assert f"`{route.split()[1]}`" in DOC, route
    assert f'{contract.HEADER}: {contract.API}' in DOC


def reach(value, path):
    """Every value a line of the contract speaks of; _GONE where a step is missing."""
    if not path:
        return [value]
    step, _dot, rest = path.partition('.')
    name, many = re.fullmatch(r'(\w+)(\[\]|\{\})?', step).groups()
    if not isinstance(value, dict) or name not in value:
        return [_GONE]
    below = value[name]
    if not many:
        return reach(below, rest)
    items = below if many == '[]' else list(below.values())
    return [x for item in items for x in reach(item, rest)]


_GONE = object()


def check(route, body, empty_too=False):
    for field, kind in contract.STABLE[route].items():
        got = reach(body, field)
        assert got or empty_too, f'{route}: nothing to judge {field} by'
        for v in got:
            if kind.endswith('?') and (v is None or v is _GONE):
                continue
            assert v is not _GONE, f'{route}: {field} is gone'
            if kind != 'any':
                assert isinstance(v, TYPES[kind[0]]) and (kind[0] == 'b' or not isinstance(v, bool)), f'{route}: {field} = {v!r}'


@needs_tc
def test_a_running_gateway_answers_it(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': inv}, mode='armed')
    for _ in range(3):
        _feed(app, clock, 'pv-u1', {'voltage_l1_n': 252.6, 'voltage_l2_n': 230, 'voltage_l3_n': 231, 'power_limit_pct': 100})
        rt.tick(clock())
        clock.t += 2

    class Influx:
        config = SimpleNamespace(enabled=True)

        def query_history(self, name, start, stop, every, *_a):
            return {'name': name, 'every': every, 'fn': 'mean', 'series': [{'t': '2026-12-31T00:00:00Z', 'v': 1.5}, {'t': '2026-12-31T00:01:00Z', 'v': None}]}

        def __getattr__(self, _name):
            return lambda *a, **k: None
    ids = {'{device_id}': 'pv-u1', '{name}': 'power_limit', '{rule_id}': 'ov-inv1'}
    bodies = {'POST /api/rules/{rule_id}/enable': {'enabled': False}, 'POST /api/rules/{rule_id}/mode': {'mode': 'shadow'},
              'POST /api/devices/{device_id}/commands/{name}': {'value': 50}, 'POST /api/devices/{device_id}/commands/{name}/dry-run': {'value': 50}}
    asks = {'GET /api/values': '?device=pv-u1', 'GET /api/history': '?name=voltage_l1_n&every=1m'}
    seen = set()
    order = sorted(contract.STABLE, key=lambda r: ('commands/{name}' in r, r.startswith('POST'), r))      # the rule lets go before the command
    for route in order:
        method, path = route.split()
        for k, v in ids.items():
            path = path.replace(k, v)
        if path.endswith('.csv'):
            continue                                        # their columns: tests/outputs, ADR-0091
        if path == '/api/history':
            app.state.ctx.influxdb_publisher = Influx()
        r = client.request(method, path + asks.get(route, ''), json=bodies.get(route))
        assert r.status_code == 200, (route, r.text)
        check(route, r.json())
        seen.add(route)
    assert len(seen) == len(contract.STABLE) - 2
    r = client.post('/api/devices/pv-u1/commands/power_limit', json={'value': 500})
    assert r.status_code == 422 and r.json()['status'] == 'rejected' and r.json()['reason']


@needs_tc
def test_it_holds_with_no_device_at_all(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    app, _ = create_api(write_config(tmp_path), None, None, None, devices=[])
    client = TestClient(app)
    for path in ('/health', '/api/status', '/api/devices', '/api/values', '/api/endpoints', '/api/rules', '/api/alarms', '/api/commands/history'):
        r = client.get(path)
        assert r.status_code == 200, (path, r.text)
        check('GET ' + path, r.json(), empty_too=True)
    assert client.get('/api/status').json()['devices'] == []


@needs_tc
def test_a_pinned_number(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': inv})
    url, H = '/api/devices/pv-u1/commands/power_limit', contract.HEADER
    assert client.get('/api/devices').headers[H] == str(contract.API)
    for n in ('0', str(contract.API + 1), 'v1', '', '1.0', '-1', '99999999999'):
        r = client.post(url, json={'value': 50}, headers={H: n})
        assert r.status_code == 400 and r.json()['detail']['api'] == contract.API and r.headers[H] == str(contract.API), n
    assert inv.writes == []                                 # refused before anything was done, and in the audit
    assert [a for a in _audit(tmp_path) if a['action'] == f'POST {url}' and a['status'] == 'failed (400)']
    assert client.post(url, json={'value': 50}, headers={H: str(contract.API)}).status_code == 200 and inv.writes
    client.cookies.clear()
    assert client.get('/api/devices', headers={H: '7'}).status_code == 401          # who asks comes first


@pytest.mark.parametrize('asked,ok', [(None, True), (' 1 ', True), ('١', False), ('+1', False)])
def test_what_counts_as_a_number(asked, ok):
    assert (contract.refuse(asked) is None) is ok
