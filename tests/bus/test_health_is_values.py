# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A device is well when its values arrive, not when something answers or talks (AUD-ACQ-3)."""
import json
import time
from types import SimpleNamespace

import pytest

from multibus.config import PollGroup, SelectedRegister
from multibus.devices.device_registry import client_is_live
from multibus.transports.http.http_client import HttpClient, _JsonPoller
from multibus.transports.mqtt.mqtt_input import MqttInputClient, _said_null
from multibus.transports.modbus.modbus_client import ModbusClient, ModbusConfig


def row(addr, name, path='', topic='', group='normal'):
    return SelectedRegister(address=addr, name=name, label=name, unit='', data_type='float',
                            poll_group=group, json_path=path, topic=topic)


# ── HTTP ─────────────────────────────────────────────────────────────────────

FAST, SLOW = row(1, 'power', 'Data.PAC', group='fast'), row(2, 'energy', 'Data.DAY', group='slow')


def http(doc):
    c = HttpClient({'url': 'http://192.0.2.1/x'}, [FAST, SLOW], {'fast': PollGroup(5), 'slow': PollGroup(300)})
    c._fetch = lambda: doc
    c.pollers = [SimpleNamespace(interval=5, running=True), SimpleNamespace(interval=300, running=True)]
    return c


def poll(c, reg):
    """One round of one group's poller."""
    p = _JsonPoller(reg.poll_group, 5, [reg], lambda: c._fetch(), None, c)
    p._stop_event.wait = lambda s: p._stop_event.set()
    p.run()


def test_an_error_page_is_not_a_reading():
    c = http({'Head': {'Status': {'Code': 8, 'Reason': 'no device'}}})
    assert c.connect() is True and c.last_success_mono is None
    poll(c, FAST)
    assert c.connected is True and c.successful_reads == 0
    assert c.data_health()['status'] == 'down' and client_is_live(c) is False


def test_a_group_with_nothing_to_say_does_not_make_the_device_down():
    """At night the power is null and the day's energy, read every five minutes, is not."""
    c = http({'Data': {'PAC': None, 'DAY': 41000}})
    c.last_success_mono = time.monotonic() - 200       # the slow group's last round
    poll(c, FAST)
    assert c.data_health()['status'] == 'ok'


# ── MQTT ─────────────────────────────────────────────────────────────────────

def mqtt(*paths):
    return MqttInputClient({'topic': 's/x', 'stale_after_s': 60},
                           [row(i, f'r{i}', p, 's/x') for i, p in enumerate(paths, 1)])


def say(c, payload):
    c._on_message(None, None, SimpleNamespace(
        topic='s/x', payload=payload if isinstance(payload, bytes) else json.dumps(payload).encode(), retain=False))


@pytest.mark.parametrize('payload', [b'\xff\xfe garbage', b'', {'error': 'unknown command'}, {'power': 'n/a'},
                                     [], {'power': {'nested': 1}}])
def test_a_message_with_none_of_our_values_is_not_a_reading(payload):
    c = mqtt('power')
    say(c, payload)
    assert c.messages == 1 and c.last_msg_mono is None


@pytest.mark.parametrize('payload', [{'power': 12}, {'power': None}, {'power': 0}, {'power': False}])
def test_a_value_or_a_plain_null_is_the_source_speaking(payload):
    c = mqtt('power')
    say(c, payload)
    assert c.last_msg_mono is not None


@pytest.mark.parametrize('doc,path,want', [
    ({'value': None}, 'value', True), ({}, 'value', False), ({'a': {'b': None}}, 'a.b', True),
    ({'a': None}, 'a.b', False), ({'a': [1, None]}, 'a[1]', True), ({'a': [1, None]}, 'a.1', True),
    ({'a': [1]}, 'a[1]', False), ([None], '[0]', True), ('text', 'value', False)])
def test_a_null_is_told_from_a_missing_key(doc, path, want):
    assert _said_null(doc, path) is want


def test_a_source_never_heard_is_down_after_its_time(monkeypatch):
    c = mqtt('power')
    c._on_connect(SimpleNamespace(subscribe=lambda t: None), None, None, 0)
    assert c.data_health()['status'] == 'ok'            # just subscribed
    t0 = c.subscribed_mono
    monkeypatch.setattr(time, 'monotonic', lambda: t0 + 59)
    assert client_is_live(c) is True                    # a slow source has its own time
    monkeypatch.setattr(time, 'monotonic', lambda: t0 + 61)
    assert c.data_health()['status'] == 'down' and client_is_live(c) is False


# ── Modbus ───────────────────────────────────────────────────────────────────

def modbus(age_s, interval, answered=None):
    c = ModbusClient(ModbusConfig(host='192.0.2.1'), [row(1, 'a')], {})
    now = time.monotonic()
    c.connection.last_success_mono, c.connection.last_success_ts = now, time.time()
    c.connection.connected = True
    c.pollers = [
        SimpleNamespace(poll_group_name='fast', interval=1, running=True, last_poll_mono=now, started_mono=now - age_s),
        SimpleNamespace(poll_group_name='slow', interval=interval, running=True, last_poll_mono=answered,
                        started_mono=now - age_s)]
    return c


def test_a_group_that_never_answered_is_named():
    h = modbus(age_s=100, interval=10).data_health()
    assert h['status'] == 'degraded' and [g['group'] for g in h['stale_groups']] == ['slow']


@pytest.mark.parametrize('age_s,interval', [(5, 1), (31, 1), (600, 300), (3000, 3600)])
def test_a_slow_group_has_time_for_its_first_answer(age_s, interval):
    h = modbus(age_s, interval).data_health()
    assert h['status'] == 'ok' and h['stale_groups'] == []
