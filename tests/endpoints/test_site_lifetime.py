# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""TOTAL-LIFE-1: a datalogger answers "energy since commissioning" with the sum of the inverters awake at that
moment. The installation's figure is the sum of the inverters' own counters: whole or absent, and an inverter
that sleeps keeps what it last said."""
import logging
import time
from types import SimpleNamespace as NS

import pytest

from multibus.devices import endpoint_aggregator as ea
from multibus.devices.ingest import DataCallbackFactory
from tests.devices.test_devices_api import needs_tc

OWN = "energy_active_generated"


@pytest.fixture(autouse=True)
def _datalogger():
    before = ea._sleeper
    ea.set_sleeper_provider(lambda dev: dev.id == "site")
    yield
    ea.set_sleeper_provider(before)


class _Site:
    """The site device of an installation, and what its inverters have said so far."""

    def __init__(self, units, reads=None, role="inverter"):
        self.stores = {"site": {}, **{u: {} for u in units}}
        self.site = NS(id="site", role="site", endpoint_id="pv", primary=False, enabled=True, mqtt_topic_prefix="pv/site",
                       influxdb_bucket="", influxdb_device_tag="", influxdb_tags=None, mqtt_enabled=True,
                       influxdb_enabled=False, mqtt_publish_mode="", mqtt_heartbeat_s=None, influxdb_publish_mode="",
                       influxdb_write_interval_s=None, influxdb_heartbeat_s=None)
        self.units = [NS(id=u, role=role, endpoint_id="pv", enabled=True) for u in units]
        reads = {u: [OWN] for u in units} if reads is None else reads
        self.sent = []
        cfg = NS(get_device=lambda d: self.site, primary_id="", endpoint_devices=lambda e: [*self.units, self.site],
                 unit_registers=lambda d, shared=False: [NS(name=n, aggregates=None) for n in reads[d.id]],
                 load_calculated=lambda d: [])
        reg = NS(ensure_store=lambda d: self.stores[d], store_for=self.stores.get)
        mqtt = NS(publish_register_data=lambda group, data, **k: self.sent.append(
            {i["register"].name: i["value"] for i in data.values()}))
        self.callback = DataCallbackFactory(
            current_values={}, registry=reg, gw_role=NS(active=True), config=cfg, pub=NS(mqtt=mqtt, influx=None),
            logger=logging.getLogger("t"), calc_engine=NS(dependents=lambda d: (), run=lambda *a, **k: {}),
            main_loop={"loop": None}, ws_manager=None, calc_runners={}, last_update={}).make(self.site)

    def says(self, unit, wh, unit_of="Wh", age=0.0):
        self.stores[unit][1] = {"name": OWN, "value": wh, "unit": unit_of, "ts": time.time() - age,
                                "mono": time.monotonic() - age}

    def logger_says(self, wh):
        def item(name, value):
            return {"value": value, "ts": time.time(), "mono": time.monotonic(), "interval": 30,
                    "register": NS(name=name, label=name, unit="Wh", address=0, register_type="holding", aggregates=None)}
        self.callback("normal", {7: item("energy_today", 5), 9: item("energy_lifetime", wh)})
        shown = next((e["value"] for e in self.stores["site"].values() if e["name"] == "energy_lifetime"), None)
        assert self.sent[-1].get("energy_lifetime") == shown and self.sent[-1]["energy_today"] == 5
        return shown


def test_an_inverter_asleep_keeps_what_it_last_said():
    s = _Site(["u1", "u2"])
    s.says("u1", 100_000)
    s.says("u2", 50_000)
    assert s.logger_says(150_000) == 150_000
    s.says("u2", 50_000, age=12 * 3600)                    # it sleeps: the datalogger leaves it out
    s.says("u1", 100_010)
    assert s.logger_says(100_010) == 150_010


def test_no_figure_while_an_inverter_was_never_read():
    s = _Site(["u1", "u2"])
    s.says("u1", 100_000)
    assert s.logger_says(100_000) is None
    s.says("u2", 50_000)
    assert s.logger_says(100_000) == 150_000


def test_a_counter_that_reads_0_while_its_inverter_starts_does_not_lower_the_figure():
    s = _Site(["u1", "u2"])
    s.says("u1", 100_000)
    s.says("u2", 50_000)
    assert s.logger_says(1) == 150_000
    s.says("u2", 0)
    s.callback("normal", {})
    assert s.stores["site"][9]["value"] == 150_000
    assert ea.inverters_lifetime(NS(endpoint_devices=lambda e: [*s.units, s.site], unit_registers=lambda d, shared=False: [
        NS(name=OWN, aggregates=None)], load_calculated=lambda d: []), NS(store_for=s.stores.get), s.site, "Wh") == (True, None)


def test_a_disabled_inverter_is_still_a_member():
    s = _Site(["u1", "u2"])
    s.units[1].enabled = False
    s.says("u1", 100_000)
    assert s.logger_says(100_000) is None


def test_a_counter_in_another_unit_is_converted():
    s = _Site(["u1", "u2"])
    s.says("u1", 100_000)
    s.says("u2", 50, unit_of="kWh")
    assert s.logger_says(1) == 150_000


def test_the_datalogger_is_believed_where_the_inverters_cannot_say():
    assert _Site([]).logger_says(70) == 70                                      # only the site is read
    assert _Site(["u1", "u2"], reads={"u1": [OWN], "u2": ["power"]}).logger_says(70) == 70
    assert _Site(["m1"], role="grid").logger_says(70) == 70


def test_a_site_that_counts_for_itself_is_left_alone():
    ea.set_sleeper_provider(lambda dev: False)
    s = _Site(["u1"])
    s.says("u1", 100)
    assert s.logger_says(70) == 70


@needs_tc
def test_the_gateway_as_it_is_built(tmp_path):
    from tests.endpoints.test_endpoints import make_app
    cfg, tc = make_app(tmp_path)
    r = tc.post("/api/endpoints", json={"id": "pv", "name": "PV", "enabled": False, "connection": {}, "groups": [
        {"id": "inverters", "role": "inverter", "units": [1, 2], "sources": [
            {"id": "api", "protocol": "http", "url": "http://192.0.2.9/x?u=${unit_id}", "template": "fronius_solar_api_inverter"}]},
        {"id": "site", "role": "site", "units": [{"unit_id": 0, "id": "pv-site"}], "sources": [
            {"id": "api", "protocol": "http", "url": "http://192.0.2.9/y", "template": "fronius_solar_api_site"}]}]})
    assert r.status_code == 200, r.text
    from multibus.devices.endpoint_aggregator import inverters_lifetime
    site = cfg.get_device("pv-site")
    assert inverters_lifetime(cfg, tc.app.state.registry, site, "Wh") == (True, None)
    for n, uid in enumerate(d.id for d in cfg.endpoint_devices("pv") if d.role == "inverter"):
        tc.app.state.registry.ensure_store(uid)[1] = {"name": OWN, "value": 100 + n, "unit": "Wh"}
    assert inverters_lifetime(cfg, tc.app.state.registry, site, "Wh") == (True, 201)
