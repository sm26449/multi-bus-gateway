# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""LIMIT-DEAD-1: a measurement over its limit raises an alert on a device as the gateway builds it
(sources behind one client), not only on a driver by itself."""
import time
from types import SimpleNamespace as NS

import pytest

from multibus.devices.multi_source import MultiSourceClient
from multibus.outputs.alerting import alert_harvest as H
from multibus.outputs.alerting.alerts import AlertManager
from multibus.outputs.alerting.threshold_engine import ThresholdEngine
from tests.alerts.test_episode_harvester import Influx, Rounds, _harvester

LIMITS = {"enabled": True, "warningHigh": 245.0, "dangerHigh": 253.0, "warningLow": None, "dangerLow": None}


def _driver(*regs):
    return NS(registers=list(regs), get_stats=lambda: {"connected": True}, publish_callback=None,
              write_value=lambda *a, **k: None)


def _reg(key, name, thresholds=LIMITS):
    return NS(key=key, name=name, label=name, unit="V", thresholds=thresholds, address=key)


def _said(monkeypatch, client, store, on_round):
    """The limit alerts of six rounds of the real harvester."""
    if isinstance(client, MultiSourceClient):
        monkeypatch.setattr(client, "get_stats", lambda: {"connected": True})
    dev = NS(id="m", name="Meter", primary=False, mqtt_topic_prefix="m", enabled=True, template="", endpoint_id="")
    clock, fires = [1_000_000.0], []
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": True, "mqtt": False, "signals": {"threshold": True}}, None, None, scope=lambda: "gw")
    am.fire = lambda *a, **k: fires.append(a[:4])
    on_round(0)
    _harvester(am, NS(devices=[dev], mqtt=NS(enabled=False), influxdb=NS(enabled=False)), Influx(),
               Rounds(6, clock, on_round), pairs=[(dev, client)], store_for=lambda d: store,
               engine=ThresholdEngine()).run()
    am.stop()
    return [(f[0], f[1]) for f in fires if str(f[1]).startswith("thr:")]


def _two(first, second):
    return MultiSourceClient("m", [(NS(id="a", stale_after_s=0), _driver(first)),
                                   (NS(id="b", stale_after_s=0), _driver(second))])


@pytest.mark.parametrize("built", ["one source", "two sources", "a driver"])
def test_a_value_over_its_limit_raises_and_ends(monkeypatch, built):
    volts = _reg(1, "voltage_l1_n")
    client = _driver(volts) if built == "a driver" else _two(_reg(2, "power", None), volts) if built == "two sources" \
        else MultiSourceClient("m", [(NS(id="b", stale_after_s=0), _driver(volts))])
    store = {1: {"name": "voltage_l1_n", "value": 256.0, "interval": 5}}

    def on_round(i):
        store[1].update(value=256.0 if i < 3 else 230.0, mono=time.monotonic())
    assert _said(monkeypatch, client, store, on_round) == [("error", "thr:m:1"), ("info", "thr:m:1")]


def test_one_name_has_one_limit_the_first_sources(monkeypatch):
    """Two rows of one value with different limits took turns: two alerts every round, for ever."""
    wide = dict(LIMITS, warningHigh=260.0, dangerHigh=270.0)
    store = {1: {"name": "voltage_l1_n", "interval": 5}}
    client = _two(_reg(1, "voltage_l1_n"), _reg(1, "voltage_l1_n", wide))
    said = _said(monkeypatch, client, store, lambda i: store[1].update(value=256.0, mono=time.monotonic()))
    assert said == [("error", "thr:m:1")]


def test_a_limit_is_never_judged_on_another_measurement(monkeypatch):
    """Address 1 of one source is not address 1 of the other."""
    store = {1: {"name": "power", "interval": 5}}
    client = _two(_reg(1, "voltage_l1_n"), _reg(1, "power", None))
    assert _said(monkeypatch, client, store, lambda i: store[1].update(value=3000.0, mono=time.monotonic())) == []


def test_a_limit_follows_the_value_to_the_other_source(monkeypatch):
    store = {}
    client = _two(_reg(1, "voltage_l1_n"), _reg(40079, "voltage_l1_n", None))

    def on_round(i):                                    # the first source is silent, the second brings it
        store[40079] = {"name": "voltage_l1_n", "value": 256.0 if i < 3 else 230.0, "interval": 5,
                        "mono": time.monotonic()}
    assert _said(monkeypatch, client, store, on_round) == [("error", "thr:m:1"), ("info", "thr:m:1")]
