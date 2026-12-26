# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""CX-INFLUX-01: the replay buffer holds nanoseconds only. A PQ point in
milliseconds kept as it was landed in 1970 when it was replayed."""
import json
import time

import pytest

pytest.importorskip("influxdb_client")
from influxdb_client import Point, WritePrecision  # noqa: E402

from tests.core.test_reliability import make_publisher  # noqa: E402

MS = 1_800_000_000_123


def _ms_point():
    return Point("pq_events").tag("device", "m").field("vmax", 1.5).time(MS, WritePrecision.MS)


def _time(line):
    return int(line.rsplit(" ", 1)[1])


def test_a_millisecond_point_buffered_offline_keeps_its_time():
    pub = make_publisher()
    pub.connected = False
    pub.write_point(_ms_point())
    pub.write_point(Point("v").field("value", 1.0).time(MS * 1_000_000, WritePrecision.NS))
    assert [_time(line) for _, _, line in pub._buffer] == [MS * 1_000_000] * 2


def test_a_failed_batch_is_recovered_in_its_own_precision():
    pub = make_publisher()
    pub._on_write_error(("b", "org", "ms"), f"pq v=1 {MS}\npq v=2 {MS + 1}", RuntimeError("down"))
    assert [_time(line) for _, _, line in pub._buffer] == [MS * 1_000_000, (MS + 1) * 1_000_000]
    assert pub._buffer[0][0] == pytest.approx(MS / 1000)      # the age window, too


def test_a_line_without_a_time_is_left_alone():
    from multibus.outputs.influxdb_publisher import line_in_ns
    assert line_in_ns("m v=1i", "ms") == "m v=1i"
    assert line_in_ns('m v="at 12"', "ms") == 'm v="at 12"'
    assert line_in_ns("m v=1 5", "ns") == "m v=1 5"


def test_a_buffer_file_of_an_older_version_is_read_right(tmp_path):
    pub = make_publisher()
    pub._persist_path = tmp_path / "buffer.jsonl"
    now = time.time()
    now_ms, now_ns = int(now * 1000), int(now * 1e9)
    pub._persist_path.write_text("\n".join(json.dumps([t, "b", x]) for t, x in (
        (now_ms / 1e9, f"pq v=1 {now_ms}"), (now, f"voltage value=2 {now_ns}"))))
    pub._load_persisted_buffer()
    assert [_time(line) for _, _, line in pub._buffer] == [now_ms * 1_000_000, now_ns]
