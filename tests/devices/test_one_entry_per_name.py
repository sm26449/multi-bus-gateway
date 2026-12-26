# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""CALC-FRESH-1 at its root: a unit read two ways (a Solar API at address 1, SunSpec at 40083) keeps ONE
entry of a name in its store. Two of them counted twice in the installation's total, took turns on one OPC UA
node, and the old one hid the live one from a formula."""
import logging
import time
from types import SimpleNamespace as NS

from multibus.devices.ingest import DataCallbackFactory
from multibus.devices.multi_source import MultiSourceClient


class _Driver:
    publish_callback = None

    def says(self, address, name, value, mono=None):
        reg = NS(name=name, label=name, unit="W", address=address, register_type="holding", aggregates=None)
        self.publish_callback("normal", {address: {"value": value, "register": reg, "ts": time.time(),
                                                   "mono": time.monotonic() if mono is None else mono, "interval": 5}})


def _unit(stale_after_s=30.0):
    store, fast, full = {}, _Driver(), _Driver()
    client = MultiSourceClient("pv-u1", [(NS(id="solar_api", stale_after_s=stale_after_s), fast),
                                         (NS(id="sunspec", stale_after_s=0.0), full)])
    dev = NS(id="pv-u1", primary=False, mqtt_topic_prefix="u1", influxdb_bucket="", influxdb_device_tag="",
             influxdb_tags=None, mqtt_enabled=False, influxdb_enabled=False, mqtt_publish_mode="", mqtt_heartbeat_s=None,
             influxdb_publish_mode="", influxdb_write_interval_s=None, influxdb_heartbeat_s=None)
    client.publish_callback = DataCallbackFactory(
        current_values={}, registry=NS(ensure_store=lambda d: store), gw_role=NS(active=True),
        config=NS(get_device=lambda d: dev, primary_id=""), pub=NS(mqtt=None, influx=None),
        logger=logging.getLogger("t"), calc_engine=NS(dependents=lambda d: (), run=lambda *a, **k: {}),
        main_loop={"loop": None}, ws_manager=None, calc_runners={}, last_update={}).make(dev)
    return store, fast, full


def _power(store):
    return [e["value"] for e in store.values() if e["name"] == "power"]


def test_the_source_that_takes_a_value_over_removes_the_others_entry():
    store, fast, full = _unit()
    now = time.monotonic()
    fast.says(1, "power", 1000, mono=now - 100)
    fast.says(2, "frequency", 50.0)
    full.says(40083, "power", 1010)                     # the first went silent: the second fills in
    assert _power(store) == [1010]
    fast.says(1, "power", 3000)                         # and it is back
    assert _power(store) == [3000]
    assert {e["name"] for e in store.values()} == {"power", "frequency"}


def test_the_losing_source_and_another_name_at_its_address_change_nothing():
    store, fast, full = _unit()
    fast.says(1, "power", 1000)
    full.says(40083, "power", 1010)                     # not its turn
    assert _power(store) == [1000]
    full.says(1, "voltage", 230)                        # the address is now another measurement's
    full.says(40083, "power", 1020, mono=time.monotonic() + 100)
    assert {(k, e["name"]) for k, e in store.items()} == {(1, "voltage"), (40083, "power")}
