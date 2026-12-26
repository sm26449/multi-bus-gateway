# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One bad record costs one record, a line break in a text is not a record's end, a deadband never
holds a counter back, a report asks for a name as it was written."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from multibus.outputs.influxdb_publisher import MAX_REPLAY_SPLITS, InfluxDBPublisher, split_records
from tests.core.test_reliability import make_publisher
from tests.outputs.test_mqtt_throttle import _feed, _pub, _reg, clock  # noqa: F401


@pytest.mark.parametrize('text, records', [
    ('a v=1 1\nb v=2 2', ['a v=1 1', 'b v=2 2']),
    ('a t="x\ny" 1\nb v=2 2', ['a t="x\ny" 1', 'b v=2 2']),
    ('a t="q\\"\n" 1\nb v=2 2', ['a t="q\\"\n" 1', 'b v=2 2']),
    ('a,tag=5" v=1 1\nb v=2 2', ['a,tag=5" v=1 1', 'b v=2 2']),                # a quote in a tag opens nothing
])
def test_a_batch_is_cut_between_its_records(text, records):
    assert split_records(text) == records


class _Refused(Exception):
    status = 400

    def __str__(self):
        return 'unable to parse: bad record'


def _drain(lines, bad):
    pub, took, calls = make_publisher(), [], []
    now = __import__('time').time()
    for line in lines:
        pub._buffer_line(line, now)

    def write(**kw):
        calls.append(1)
        got = kw['record'].split('\n')
        if any(bad(x) for x in got):
            raise _Refused()
        took.extend(got)
    wapi = MagicMock()
    wapi.write.side_effect = write
    pub.client = MagicMock()
    pub.client.write_api.return_value = wapi
    pub.connected = True
    pub._drain_buffer()
    return pub, took, len(calls)


def test_one_bad_record_does_not_take_the_batch_with_it():
    lines = [f"line {i}" for i in range(100)]
    pub, took, _n = _drain(lines, lambda x: x == 'line 37')
    assert took == [x for x in lines if x != 'line 37'] and pub.points_dropped == 1 and not pub._buffer


def test_a_buffer_of_bad_records_is_not_tried_for_ever():
    pub, took, n = _drain([f"line {i}" for i in range(1000)], lambda x: True)
    assert took == [] and pub.points_dropped == 1000 and n <= 2 * MAX_REPLAY_SPLITS + 1


def test_a_deadband_holds_a_reading_and_never_a_counter(monkeypatch, clock):  # noqa: F811
    pub = _pub(monkeypatch, deadband_pct=1.0)
    for name in ('voltage_l1_n', 'energy_active_import'):
        for v in (100000.0, 100001.0, 100002.0):
            _feed(pub, v, reg=_reg(name))
            clock[0] += 5
    topics = [t for t, _p in pub.client.sent]
    assert sum('voltage' in t for t in topics) == 1 and sum('energy' in t for t in topics) == 3


def test_a_report_asks_for_the_name_as_it_was_written(monkeypatch):
    import influxdb_client
    asked = []
    api = SimpleNamespace(query=lambda flux, org=None: asked.append(flux) or [])
    monkeypatch.setattr(influxdb_client, 'InfluxDBClient',
                        lambda **k: SimpleNamespace(query_api=lambda: api, close=lambda: None))
    pub = object.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(enabled=True, url='', token='', org='', bucket='b')
    pub.energy_report(datetime.now().year, 1, [{'name': 'Energy – "T1" (kWh)', 'label': 'E', 'unit': 'kWh'}],
                      device_tag='a "b"')
    assert asked and all('r["name"]=="Energy – \\"T1\\" (kWh)"' in f and 'r["device"]=="a \\"b\\""' in f for f in asked)
