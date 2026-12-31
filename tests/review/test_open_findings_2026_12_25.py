# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Findings that were left open and are closed on 2026-12-25: RULE-TOL-2, RULE-ED-9, MQTT-INPLACE-1,
L3.7-F1, DEYE-FMT-2."""
import json
import socket
from types import SimpleNamespace

import pytest

from multibus.control.commands import normalize_params, parse_command_def
from multibus.core.config import MQTTConfig
from multibus.outputs.mqtt_publisher import MQTTPublisher
from multibus.rules import Decision, RuleState
from multibus.transports.serial import bus_claims
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _rule_app
from tests.rules.test_rules_readback_tolerance import _parse


@pytest.mark.parametrize('held,want', [(1, 1), (0, 0), (0.4, 0), (0.9, 1), (3, 3), (99, 0), (None, 0)])
def test_a_trim_starts_where_the_device_is(held, want):
    r = _parse({'id': 't', 'mode': 'shadow', 'target': {'device': 'd', 'command': 'c'}, 'kind': 'trim',
                'signal': 'a.b', 'above': 10, 'below': 5, 'step': 1, 'min': 1, 'max': 5, 'off_value': 0,
                'stale_after_s': 60, 'timing': {'every_s': 2, 'debounce': 1}})
    r.tolerance = 1.0
    assert RuleState(r)._trim_seed(held) == want


@needs_tc
def test_the_state_on_mqtt_says_what_holds_now(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client, clock_, rt = _rule_app(tmp_path, {'pv-u1': inv}, mode='armed')
    rt.tick(clock_())
    rule = rt.rules['ov-inv1']
    dev_cfg, dev_client = rt._targets(rule)[0]
    st, sent = rt.states[('ov-inv1', 'pv-u1')], []
    rt._mqtt_pub = lambda topic, body, retain: sent.append(json.loads(json.dumps(body)))

    def idle(reason):
        rt._act(rule, dev_cfg, dev_client, st, Decision(clock_(), 'idle', reason, st.state, 0.0, {'value': 100}, 1.0), clock_())
        rt._publish_state(rule)
    st.drift_since = clock_()
    idle('read-back 45 ≠ want 30, watching')
    idle('nothing wanted')                               # still idle, still drifting: not a new record
    assert sent[-1]['reason'] == 'nothing wanted' and sent[-1]['decision'] == 'idle'
    n = len(sent)
    idle('nothing wanted')
    assert len(sent) == n                                # and not said twice


def test_saved_settings_reach_the_publisher_with_apply_only():
    cfg = MQTTConfig()
    cfg.broker, cfg.topic_prefix, cfg.enabled = 'old', 'old/x', True
    pub = MQTTPublisher(cfg, [])
    asked = []
    pub.reconnect = lambda: asked.append(pub.config.broker) or True
    cfg.broker, cfg.topic_prefix = 'new', 'new/x'         # what a save does
    reg = SimpleNamespace(mqtt_topic='v', name='v')
    assert pub._build_topic(reg) == 'old/x/v' and pub.config.broker == 'old'
    assert pub.update_config(cfg) is True and asked == ['new']
    assert pub._build_topic(reg) == 'new/x/v'
    assert pub.update_config(cfg) is False and asked == ['new']


def test_a_bus_by_name_is_the_bus_by_address(monkeypatch):
    calls = []

    def lookup(host, *_a, **_k):
        calls.append(host)
        if host == 'meter.local':
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.40', 0))]
        raise OSError('no such name')
    monkeypatch.setattr(bus_claims.socket, 'getaddrinfo', lookup)
    monkeypatch.setattr(bus_claims, '_resolved', {})
    same = bus_claims.same_bus
    assert same('meter.local:502', '192.0.2.40:502') and same('192.0.2.40:502', 'meter.local:502')
    assert not same('meter.local:502', '192.0.2.40:503') and not same('meter.local:502', '192.0.2.41:502')
    assert not same('gone.local:502', '192.0.2.40:502') and same('gone.local:502', 'gone.local:502')
    assert not same('chr:188:0', 'chr:188:1') and not same('/dev/ttyA:502', '192.0.2.40:502')
    assert calls.count('meter.local') == 1                # asked once, then remembered


@pytest.mark.parametrize('value,ok', [(0, True), (555, True), (2359, True), (1275, False), (2400, False), (100.5, False)])
def test_a_time_parameter_is_a_time(value, ok):
    cmd = parse_command_def('c', {'params': {'time': {'min': 0, 'max': 2400, 'format': 'hhmm', 'required': True}},
                                  'writes': [{'register': 'r', 'value': '${time}'}]})
    if ok:
        assert normalize_params(cmd, {'time': value}) == {'time': value}
    else:
        with pytest.raises(ValueError, match='HHMM'):
            normalize_params(cmd, {'time': value})


def test_a_name_and_its_address_are_one_bus_when_a_device_is_saved(tmp_path, monkeypatch):
    from tests.devices.test_devices_api import make_app
    monkeypatch.setattr(bus_claims, '_addresses', lambda h: frozenset({'192.0.2.40' if h == 'meter.local' else h}))
    _cfg, client = make_app(tmp_path)
    body = {'id': 'a1', 'name': 'A', 'enabled': False,
            'connection': {'protocol': 'rtu-tcp', 'host': 'meter.local', 'port': 502, 'unit_id': 7}}
    assert client.post('/api/devices', json=body).status_code in (200, 201)
    twin = client.post('/api/devices', json={**body, 'id': 'a2', 'connection': {**body['connection'], 'host': '192.0.2.40'}})
    assert twin.status_code in (409, 422) and 'unit 7' in twin.text


def test_every_idle_unit_is_heard_and_a_removed_one_is_not():
    from multibus.control.rules_runtime import RulesRuntime
    rt, sent = RulesRuntime.__new__(RulesRuntime), []
    rt.errors, rt._last_pub, rt._clock = {}, {}, lambda: 1.0
    rt._mqtt_pub = lambda topic, body, retain: sent.append(body)
    unit = {'state': 'normal', 'want': None}
    rt.live = lambda rid: {'units': {'u1': unit, 'u2': unit}, 'state': 'normal', 'signal': 1, 'last': None}
    rule = SimpleNamespace(id='r', label='', mode='armed', enabled=True)
    rt._idle_reason = {('r', 'u1'): 'read-back 45 ≠ want 30, watching', ('r', 'u2'): 'read-back matches', ('r', 'gone'): None}
    rt._publish_state(rule)
    assert sent[-1]['decision'] == 'idle' and sent[-1]['reason'] == 'u1: read-back 45 ≠ want 30, watching; u2: read-back matches'
    rt._idle_reason = {('r', 'u1'): 'read-back matches', ('r', 'u2'): 'read-back matches', ('r', 'gone'): 'old'}
    rt._publish_state(rule)
    assert sent[-1]['reason'] == 'read-back matches'
