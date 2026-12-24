# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""TEST-THREADS-1: a test's gateway threads are stopped after it; what existed before is not."""
import socketserver
import threading
import time

from tests import thread_sweep


def _server():
    srv = socketserver.TCPServer(("127.0.0.1", 0), socketserver.BaseRequestHandler)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    return srv, t


def _ends(t, within=3.0):
    t.join(within)
    return not t.is_alive()


def test_the_sweep_stops_what_the_test_started_and_nothing_else():
    from multibus.core.config.models import MQTTConfig
    from multibus.devices.endpoint_aggregator import EndpointAggregator
    from multibus.outputs.mqtt_publisher import MQTTPublisher

    old_srv, old_t = _server()                      # a shared fixture's: started before
    try:
        snap = thread_sweep.snapshot()
        agg = EndpointAggregator(None, None, lambda: None, lambda: None, interval_s=60)
        agg.start()
        pub = MQTTPublisher(MQTTConfig(broker="127.0.0.1", port=1), [])
        pub._start_command_worker()
        worker = pub._command_worker
        srv, srv_t = _server()
        thread_sweep.sweep(snap)
        assert _ends(agg) and _ends(worker) and _ends(srv_t)
        time.sleep(0.2)
        assert old_t.is_alive()                     # never touched
        assert "Endpoint-Aggregator" not in thread_sweep.census()
    finally:
        old_srv.shutdown()
        old_srv.server_close()


def test_an_ended_aggregator_can_be_joined():
    """EndpointAggregator kept its stop Event as ``_stop``, shadowing ``Thread._stop()``:
    ``join()``/``is_alive()`` on it once ended raised TypeError."""
    from multibus.devices.endpoint_aggregator import EndpointAggregator
    agg = EndpointAggregator(None, None, lambda: None, lambda: None, interval_s=60)
    agg.start()
    agg.stop()
    agg.join(3)
    assert agg.is_alive() is False


def test_the_census_names_gateway_threads_only():
    from multibus.devices.endpoint_aggregator import EndpointAggregator
    agg = EndpointAggregator(None, None, lambda: None, lambda: None, interval_s=60)
    plain = threading.Thread(target=time.sleep, args=(1,), daemon=True, name="not-ours")
    agg.start()
    plain.start()
    try:
        names = thread_sweep.census()
        assert "Endpoint-Aggregator" in names and "not-ours" not in names
    finally:
        agg.stop()


def test_a_tap_reader_nobody_lists_is_stopped_too():
    """TAP-STRAY-1: a reader replaced in rtu_tap's table kept opening its port through the
    fakes of every later test."""
    from types import SimpleNamespace

    from multibus.transports.modbus import rtu_tap
    snap = thread_sweep.snapshot()
    reader = rtu_tap.TapReader(SimpleNamespace(serial_port="/dev/null-tap-stray", protocol="rtu_tap"))
    reader.register(1, object())
    t = next(t for t in threading.enumerate() if t.name == "rtu-tap:/dev/null-tap-stray")
    assert reader not in rtu_tap._READERS.values()
    thread_sweep.sweep(snap)
    assert _ends(t, 10)
