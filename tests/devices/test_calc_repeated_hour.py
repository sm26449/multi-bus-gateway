# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The hour local time repeats in autumn: a calculated value is as old as its oldest input, by the
clock that does not repeat."""
from datetime import datetime, timezone
from types import SimpleNamespace

from multibus.calc_engine import CALC_ADDR_BASE, CalcEngine


def _calc(a, b):
    store = {1: {"name": "_A", "value": 1.0, "mono": 1.0, **a}, 2: {"name": "_B", "value": 2.0, "mono": 2.0, **b}}
    eng = CalcEngine(SimpleNamespace(load_calculated=lambda d: [{"name": "_P", "expr": "_A + _B"}]),
                     store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load("dev")
    eng.run("dev", "normal", store, topic_prefix="", bucket=None, device_tag=None, device_id="dev",
            mqtt_on=False, influx_on=False)
    return store[CALC_ADDR_BASE]


def test_the_oldest_input_is_told_by_its_epoch_not_its_local_text():
    first = datetime(2026, 10, 25, 0, 59, 50, tzinfo=timezone.utc).timestamp()      # 03:59:50 summer time
    out = _calc({"timestamp": "2026-10-25T03:59:50", "ts": first},
                {"timestamp": "2026-10-25T03:00:05", "ts": first + 15})             # 03:00:05 winter time
    assert out["ts"] == first and out["timestamp"] == "2026-10-25T03:59:50"


def test_a_value_of_the_second_pass_is_not_put_an_hour_back():
    t = datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc).timestamp()
    out = _calc({"timestamp": "2026-10-25T03:30:00", "ts": t}, {"timestamp": "2026-10-25T03:30:01", "ts": t + 1})
    assert out["ts"] == t
