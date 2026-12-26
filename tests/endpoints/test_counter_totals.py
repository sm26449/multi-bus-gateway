# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Counters in a total the operator or a template declares: whole or absent, never a step back —
and the totals an installation no longer has leave the broker."""
import json
from types import SimpleNamespace

import pytest

from multibus.devices import endpoint_aggregator as ea
from multibus.endpoint_aggregator import EndpointAggregator, compute_endpoint_aggregates
from tests.endpoints.test_endpoint_aggregator import _Cfg, _entry, _Mqtt, _Reg

A, B = "energy_active_import", "energy_active_export"


@pytest.fixture(autouse=True)
def _forget():
    ea._counter_parts.clear()
    yield
    ea._counter_parts.clear()


class _Known(_Cfg):
    """It knows what each unit is set to read."""

    def __init__(self, read, sources=(A, B)):
        super().__init__(list(read), [{"id": "p", "enabled": True, "totals": {"all_kwh": {"op": "sum", "from": list(sources)}}}])
        self.read = read

    def unit_registers(self, dev, shared=False):
        return [SimpleNamespace(name=n, aggregates=None) for n in self.read[dev.id]]

    def load_calculated(self, _did):
        return []


def _stores(**units):
    return _Reg({u: {i: _entry(n, v) for i, (n, v) in enumerate(vals.items())} for u, vals in units.items()})


def _total(cfg, reg):
    return compute_endpoint_aggregates(cfg, reg, "p").get("all_kwh")


def _plain(sources=(A, B), units=("u1", "u2")):
    return _Cfg(list(units), [{"id": "p", "enabled": True, "totals": {"all_kwh": {"op": "sum", "from": list(sources)}}}])


def test_a_unit_without_its_counter_withholds_the_total():
    assert _total(_plain(), _stores(u1={A: 100}, u2={A: 50})) == 150
    assert _total(_plain(), _stores(u1={A: 100}, u2={})) is None


def test_a_counter_missing_from_a_unit_that_gave_it_withholds_the_total():
    assert _total(_plain(), _stores(u1={A: 100, B: 5}, u2={A: 50})) == 155
    assert _total(_plain(), _stores(u1={A: 100}, u2={A: 50})) is None


def test_an_old_counter_still_counts():
    reg = _stores(u1={A: 100}, u2={A: 50})
    for e in reg.store_for("u2").values():
        e["ts"] -= 86400
    assert _total(_plain(), reg) == 150


def test_after_a_start_the_total_waits_for_every_counter_a_unit_is_set_to_read():
    cfg = _Known({"u1": [A, B], "u2": [A]})
    assert _total(cfg, _stores(u1={A: 100}, u2={A: 50})) is None
    assert _total(cfg, _stores(u1={A: 100, B: 5}, u2={A: 50})) == 155


def test_a_field_no_longer_read_withholds_nothing():
    cfg = _Known({"u1": [A, B], "u2": [A]})
    assert _total(cfg, _stores(u1={A: 100, B: 5}, u2={A: 50})) == 155
    cfg.read["u1"] = [A]
    assert _total(cfg, _stores(u1={A: 100}, u2={A: 50})) == 150


def test_a_field_taken_out_of_the_total_withholds_nothing():
    assert _total(_plain(), _stores(u1={A: 100, B: 5}, u2={A: 50})) == 155
    assert _total(_plain(sources=(A,)), _stores(u1={A: 100}, u2={A: 50})) == 150


def test_a_template_total_of_counters_is_whole_or_absent():
    def reg(**vals):
        return _Reg({u: {1: dict(_entry(A, v), aggregates={"bank_kwh": "sum"})} for u, v in vals.items()})
    cfg = _Cfg(["u1", "u2"])
    assert compute_endpoint_aggregates(cfg, reg(u1=100, u2=50), "p")["bank_kwh"] == 150
    assert "bank_kwh" not in compute_endpoint_aggregates(cfg, reg(u1=100), "p")


class _Broker(_Mqtt):
    def __init__(self):
        super().__init__()
        self.cleared = set()

    def clear_topics(self, topics):
        self.cleared |= set(topics)
        return len(topics)


def _ag(cfg, mq):
    reg = _stores(u1={"power_active_total": 10}, u2={"power_active_total": 5})
    return EndpointAggregator(cfg, reg, lambda: mq, lambda: None)


def test_the_totals_of_an_installation_that_is_gone_leave_the_broker(tmp_path):
    cfg, mq = _Cfg(["u1", "u2"]), _Broker()
    cfg.config_path = str(tmp_path / "config.yaml")
    ag = _ag(cfg, mq)
    ag._publish_all()
    ag._publish_all()
    assert mq.sent and not mq.cleared
    sent = set(mq.sent)
    cfg.endpoints = []                                    # deleted while the gateway was down
    _ag(cfg, mq)._publish_all()
    assert mq.cleared == sent
    assert json.loads((tmp_path / "endpoint_topics.json").read_text()) == {}


def test_a_total_only_withheld_stays_on_the_broker(tmp_path):
    cfg, mq = _Cfg(["u1", "u2"]), _Broker()
    cfg.config_path = str(tmp_path / "config.yaml")
    ag = _ag(cfg, mq)
    ag._publish_all()
    ag._registry = _stores(u1={}, u2={})
    ag._publish_all()
    assert not mq.cleared
