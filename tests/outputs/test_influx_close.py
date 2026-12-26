# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Closing the InfluxDB writer ends in bounded time and loses nothing (STOP-1): the client's own
close waits up to five minutes, a container's stop does not."""
import re
import socket
import time
from pathlib import Path

import pytest

pytest.importorskip("influxdb_client")
from influxdb_client import InfluxDBClient, WriteOptions  # noqa: E402

from multibus.outputs.influxdb_publisher import close_writer, track_batches  # noqa: E402
from tests.core.test_reliability import make_publisher  # noqa: E402


@pytest.fixture()
def silent_port():
    """A server that takes the connection and never answers."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(20)
        yield s.getsockname()[1]


def _writer(port):
    client = InfluxDBClient(url=f"http://127.0.0.1:{port}", token="t", org="o", timeout=10_000)
    return client.write_api(write_options=WriteOptions(
        batch_size=10, flush_interval=10_000, jitter_interval=2_000, retry_interval=5_000,
        max_retries=10, max_retry_time=300_000, exponential_base=2))


@pytest.mark.timeout(40)
def test_a_close_that_cannot_send_is_short_and_keeps_every_point(silent_port):
    api, pub = track_batches(_writer(silent_port)), make_publisher()
    now = time.time_ns()
    for i in range(45):                                   # four full batches and an open one
        api.write(bucket=f"b{i % 2}", record=f"m v={i} {now + i}")
    pub._buffer.clear()
    t0 = time.monotonic()
    close_writer(api, pub._rebuffer_batch, wait_s=1.0)
    assert time.monotonic() - t0 < 5
    kept = {(bucket, line) for _, bucket, line in pub._buffer}
    assert kept == {(f"b{i % 2}", f"m v={i} {now + i}") for i in range(45)}


@pytest.mark.timeout(40)
def test_a_sent_batch_is_forgotten(silent_port):
    api = track_batches(_writer(silent_port))
    api._post_write = lambda *a, **k: None                # delivered
    for i in range(20):
        api.write(bucket="b", record=f"m v={i} {i + 1}")
    back = []
    close_writer(api, lambda *a, **k: back.append(a), wait_s=10)
    assert back == [] and api.unfinished == {}


def test_the_publisher_closes_and_saves_through_it(tmp_path, silent_port, monkeypatch):
    import multibus.outputs.influxdb_publisher as mod
    monkeypatch.setattr(mod, "CLOSE_WAIT_S", 1.0)
    monkeypatch.setattr(mod.close_writer, "__defaults__", (1.0,))
    pub = make_publisher()
    pub._persist_path = tmp_path / "buffer.jsonl"
    pub._buffer.clear()
    pub.client, pub.write_api = None, track_batches(_writer(silent_port))
    pub.connected = False
    pub.write_api.write(bucket="b", record=f"m v=1 {time.time_ns()}")
    pub.close()
    assert "m v=1" in pub._persist_path.read_text()


def test_the_process_does_not_wait_for_a_librarys_threads():
    """Python joins every ThreadPoolExecutor thread at its exit; the client's sits in a timer."""
    src = (Path(__file__).resolve().parents[2] / "main.py").read_text()
    assert re.search(r'if __name__ == "__main__":\n    main\(\)\n    _leave\(\)', src)
    assert "os._exit(0)" in src
