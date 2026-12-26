# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A device that is switched off does not stay 'online' on the broker; a disturbance that is over does
not stay an active alarm."""
from types import SimpleNamespace as NS

import pytest

from multibus.outputs.alerting import alert_harvest as H
from multibus.outputs.alerting.alert_harvest import EventHarvester
from multibus.outputs.alerting.alarms import AlarmList
from multibus.outputs.alerting.alerts import AlertManager
from tests.alerts.test_episode_harvester import Log, Rounds


def _dev(id_, prefix, enabled):
    return NS(id=id_, name=id_, mqtt_topic_prefix=prefix, enabled=enabled, primary=False)


class _Mq:
    connected = True

    def __init__(self):
        self.said = set()

    def publish_device_availability(self, prefix, online, *a, **k):
        self.said.add((prefix, online))

    def publish_device_runtime(self, *a, **k):
        pass

    def get_stats(self):
        return {'connected': True}


def _run(monkeypatch, pairs, devices):
    clock, mq = [1_000_000.0], _Mq()
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": False}, None, None, scope=lambda: "gw")
    EventHarvester(
        config=NS(devices=devices, mqtt=NS(enabled=False), influxdb=NS(enabled=False)),
        app=NS(state=NS(vmeter_manager=None, bridge_diag=None, rules_runtime=None)),
        alert_mgr=am, event_log=Log(), registry=NS(pairs=lambda: pairs, store_for=lambda d: {}), gw_role=NS(active=True),
        threshold_engine=NS(deadband_pct=2, alert_on_start=True, retain=lambda keep: None), modbus_client=None,
        _pub=NS(mqtt=mq, influx=None), harvester_stop=Rounds(3, clock, lambda i: None), client_is_live=lambda c: True,
        _display_of=lambda d: {}, _unit_alarms=lambda d: {"active": []}).run()
    return mq.said


def test_a_device_switched_off_is_told_offline(monkeypatch):
    off = _dev('a', 'm/a', False)                         # it stays registered, without a client
    assert ('m/a', False) in _run(monkeypatch, [(off, None)], [off])


def test_not_on_topics_a_running_device_uses(monkeypatch):
    off, on = _dev('a', 'm/a', False), _dev('b', 'm/a', True)
    client = NS(connected=True, get_stats=lambda: {'connected': True, 'successful_reads': 1, 'failed_reads': 0},
                data_health=lambda *a: {'status': 'ok', 'last_success_ts': 1.0, 'connected': True})
    assert ('m/a', False) not in _run(monkeypatch, [(off, None), (on, client)], [off, on])


@pytest.mark.parametrize('key', ['pq_m', 'sequence:start-pool'])
def test_what_is_over_when_it_is_said_waits_only_to_be_seen(tmp_path, key):
    a = AlarmList(tmp_path / 'alarms.json', clock=lambda: 1000.0, mono=lambda: 1000.0)
    a.note('warn', key, 'Meter', 'a dip of 180 V', transition=False)
    assert a.counts()['active'] == 0 and a.counts()['unacknowledged'] == 1
    one, = a.view()['alarms']
    assert one['event'] is True and a.acknowledge([one['id']], 'ana') == [one['id']]
    assert not a.view()['alarms']
