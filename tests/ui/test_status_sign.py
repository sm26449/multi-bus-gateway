# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One status sign (ADR-0080 A): ``/api/attention`` brings what the Status page judges, only the fields
its judgement reads, and says what did not answer; the header's own signs are gone."""
import json
import re
from pathlib import Path

import pytest
from fastapi import HTTPException

from tests.devices.test_devices_api import make_app, needs_tc

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def app(tmp_path):
    client = make_app(tmp_path)[1]
    return client, client.app.state.ctx.status_feeds


def _feeds():
    return {
        'fleet': {'devices': [{'id': 'a', 'name': 'A', 'hero': [1], 'alarms': {'danger': 1, 'warning': 0}},
                              {'id': 'b', 'alarms': {'danger': 0, 'warning': 0}}], 'endpoints': []},
        'alarmList': {'alarms': [{'key': 'dev:a', 'severity': 'error', 'source': 'A', 'about': {'type': 'device', 'id': 'a'},
                                  'raised': 5, 'message': 'long text', 'cleared': None}], 'history': [], 'counts': {}},
        'vm': {'instances': [{'name': 'v', 'template': 't', 'port': 502, 'enabled': True, 'running': False, 'values': {}}]},
        'rules': {'rules': [{'id': 'r', 'label': 'R', 'mode': 'armed', 'enabled': True, 'raw': {'secret': 1}, 'reads': ['a'],
                             'target': {'device': 'a', 'field': 'x'}, 'inputs': [{'ref': 'a.x', 'problem': 'no_device', 'more': 1}],
                             'live': {'state': 'stale', 'error': None, 'units': {'a': {'want': 1}}, 'last': {}}}]},
        'sequences': {'sequences': [{'id': 's', 'label': 'S', 'steps': [1], 'running': None,
                                     'last': [{'status': 'aborted', 'started': 1, 'ended': 2, 'reason': 'x', 'steps': []}, {'status': 'done'}]}]},
        'bridges': {'bridges': [{'id': 'b1', 'name': 'B', 'host': '192.0.2.1', 'state': {'status': 'offline', 'health': {}},
                                 'ports': [{'port': 1, 'devices': [{'id': 'a', 'unit_id': 1}]}]}]},
        'opcua': {'enabled': True, 'running': False, 'error': 'e', 'endpoint': 'opc.tcp://x', 'values': 9},
        'res': {'uptime_s': 100, 'cpu_pct': 3},
        'alerts': {'status': {'thresholds': {'latency_ms': 900, 'stale_s': 1}, 'alertd': {'url': 'http://x'}}},
    }


@needs_tc
def test_it_carries_what_the_judgement_reads_and_no_more(app):
    client, feeds = app
    assert set(feeds) == set(_feeds())                      # every feed is registered by the route that serves it
    feeds.update({k: (lambda v=v: v) for k, v in _feeds().items()})
    got = client.get('/api/attention').json()
    assert got.pop('health') is not None
    assert got == {
        'failed': [],
        'fleet': {'devices': [{'id': 'a', 'alarms': {'danger': 1, 'warning': 0}}]},
        'alarmList': {'alarms': [{'key': 'dev:a', 'severity': 'error', 'source': 'A', 'about': {'type': 'device', 'id': 'a'}, 'raised': 5}]},
        'vm': {'instances': [{'name': 'v', 'template': 't', 'port': 502, 'enabled': True, 'running': False}]},
        'rules': {'rules': [{'id': 'r', 'label': 'R', 'mode': 'armed', 'enabled': True, 'reads': ['a'], 'target': {'device': 'a'},
                             'inputs': [{'ref': 'a.x', 'problem': 'no_device'}], 'live': {'state': 'stale', 'units': {'a': 1}}}]},
        'sequences': {'sequences': [{'id': 's', 'label': 'S', 'running': None,
                                     'last': [{'status': 'aborted', 'started': 1, 'ended': 2, 'reason': 'x'}]}]},
        'bridges': {'bridges': [{'id': 'b1', 'name': 'B', 'state': {'status': 'offline'}, 'ports': [{'devices': [{'id': 'a'}]}]}]},
        'opcua': {'enabled': True, 'running': False, 'error': 'e'},
        'res': {'uptime_s': 100},
        'alerts': {'status': {'thresholds': {'latency_ms': 900}}},
    }


@needs_tc
def test_the_real_views_fit(app):
    client, _ = app
    r = client.get('/api/attention')
    assert r.status_code == 200 and r.json()['failed'] == [], r.text


@needs_tc
def test_a_feed_that_fails_is_named_and_the_others_count(app):
    client, feeds = app

    def broken():
        raise RuntimeError('x')

    def absent():
        raise HTTPException(status_code=503, detail='not here')
    feeds.update(rules=broken, opcua=absent, sequences=absent)
    got = client.get('/api/attention').json()
    assert got['failed'] == ['rules'] and 'rules' not in got
    assert got['opcua'] == {'unavailable': True} and 'fleet' in got       # a part this gateway has not is no fault


@needs_tc
def test_one_round_serves_every_page_for_a_while(app, monkeypatch):
    client, feeds = app
    asked = []
    feeds['res'] = lambda: asked.append(1) or {'uptime_s': 1}
    for _ in range(4):
        client.get('/api/attention')
    assert len(asked) == 1
    monkeypatch.setattr('multibus.routes.attention.HOLD_S', 0.0)
    client.get('/api/attention')
    assert len(asked) == 2


def test_the_header_has_one_sign_and_no_words_of_the_old_ones():
    page = (ROOT / 'ui/templates/index.html').read_text()
    assert len(re.findall(r'data-status-sign', page)) == 2                 # the menu's, and beside the folded menu
    for gone in ('statusDevices', 'statusMqtt', 'statusInflux', 'statusVmeter', 'statusAlarms', 'statusDetailModal', 'status-indicators'):
        for f in [ROOT / 'ui/templates/index.html', *(ROOT / 'ui/js').glob('*.js'), *(ROOT / 'ui/css').glob('*.css')]:
            assert not re.search(rf'[\'"#.]{gone}\b', f.read_text()), (gone, f.name)
    en = json.loads((ROOT / 'ui/languages/en.json').read_text())
    assert not [k for k in en if k in ('alarms.pill', 'status.allFine', 'status.allBad', 'status.lastKnown', 'status.vmeterShort')]


def test_the_page_and_the_sign_judge_with_the_same_code():
    js = (ROOT / 'ui/js/app-status.js').read_text()
    assert js.count('StatusModel.assess(') == 1
