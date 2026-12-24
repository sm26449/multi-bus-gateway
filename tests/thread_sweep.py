# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A test stops the gateway threads it started (TEST-THREADS-1).

A full run used to end with ~110 gateway threads (Modbus/HTTP pollers, MQTT command workers and
paho loops, InfluxDB reconnect loops, CAN and RTU-tap readers, MQTT-in links) and dozens of test
fake servers alive, polling dead endpoints until the interpreter exited (GATE-FLAKE-2).

``snapshot()`` before a test, ``sweep(snap)`` after it: everything started in between is told to
stop. Stops only SIGNAL (set an event, close a socket); anything that may block (a paho
``loop_stop``, a server ``shutdown``) runs on a fire-and-forget daemon helper, so the sweep never
waits and never hangs a test. ``census()`` names the gateway threads still alive.
"""
from __future__ import annotations

import socketserver
import threading
import weakref
from typing import Any, Callable, Dict, List


def _pollers() -> tuple:
    """The gateway's Thread subclasses whose ``stop()`` only sets an event."""
    from multibus.devices.endpoint_aggregator import EndpointAggregator
    from multibus.transports.http.http_client import _JsonPoller
    from multibus.transports.modbus.modbus_client import RegisterPoller
    from multibus.vendors.pq_recorder import PqRecorder
    return (RegisterPoller, _JsonPoller, EndpointAggregator, PqRecorder)


def _owners() -> List[Any]:
    """Every live object that owns gateway threads through a closure or a bound method."""
    from multibus.outputs.influxdb_publisher import InfluxDBPublisher
    from multibus.outputs.mqtt_publisher import MQTTPublisher
    from multibus.transports.can.can_client import CanClient
    from multibus.transports.modbus import rtu_tap
    from multibus.transports.mqtt import mqtt_link
    with rtu_tap._READERS_LOCK:
        readers = list(rtu_tap._READERS.values())
    # a reader replaced in the table, or never in it, still runs: known by its thread
    for t in threading.enumerate():
        o = getattr(getattr(t, "_target", None), "__self__", None)
        if isinstance(o, rtu_tap.TapReader) and not any(o is r for r in readers):
            readers.append(o)
    return [*MQTTPublisher._instances, *InfluxDBPublisher._instances, *CanClient._instances,
            *readers, *mqtt_link.links()]


def snapshot() -> Dict[str, Any]:
    owners: "weakref.WeakSet[Any]" = weakref.WeakSet()
    for o in _owners():
        try:
            owners.add(o)
        except TypeError:          # not weakly referenceable: never swept
            pass
    return {"threads": weakref.WeakSet(threading.enumerate()), "owners": owners}


def snapshot_empty() -> Dict[str, Any]:
    """Nothing existed before: ``sweep`` then stops every gateway thread (the session's end)."""
    return {"threads": weakref.WeakSet(), "owners": weakref.WeakSet()}


def _later(fn: Callable[[], Any]) -> None:
    """Run a stop that may block on its own daemon thread; nobody waits for it."""
    def run():
        try:
            fn()
        except Exception:  # noqa: BLE001 — a sweep never fails a test
            pass
    threading.Thread(target=run, daemon=True, name="test-sweep").start()


def _paho_stop(client: Any) -> None:
    if client is not None:
        _later(client.loop_stop)


def _signal(o: Any) -> None:
    from multibus.outputs.influxdb_publisher import InfluxDBPublisher
    from multibus.outputs.mqtt_publisher import MQTTPublisher
    from multibus.transports.can.can_client import CanClient
    from multibus.transports.modbus.rtu_tap import TapReader
    from multibus.transports.mqtt import mqtt_link
    if isinstance(o, MQTTPublisher):
        o._stop_reconnect.set()             # also ends the throttle flusher
        o._stop_commands.set()
        _paho_stop(getattr(o, "client", None))
    elif isinstance(o, InfluxDBPublisher):
        o._stop_reconnect.set()
    elif isinstance(o, CanClient):
        o._stop.set()
        _later(o._carrier.close)
    elif isinstance(o, TapReader):
        with o._lock:
            o._stop_locked()                # a later observe() starts a fresh loop
    elif isinstance(o, mqtt_link.MqttLink):
        with mqtt_link._pool_lock:          # never handed to a later test, closed
            if mqtt_link._pool.get(o.key) is o:
                del mqtt_link._pool[o.key]
        _later(o._close)


def _shutdown_server(srv: socketserver.BaseServer) -> None:
    def run():
        srv.shutdown()
        srv.server_close()
    _later(run)


def sweep(snap: Dict[str, Any]) -> None:
    """Tell every gateway thread started since ``snap`` (and the objects owning them) to stop."""
    before_threads, before_owners = snap["threads"], snap["owners"]
    pollers = _pollers()
    servers: "weakref.WeakSet[Any]" = weakref.WeakSet()
    for t in threading.enumerate():
        if t in before_threads or t is threading.current_thread() or not t.is_alive():
            continue
        if isinstance(t, pollers):
            try:
                t.stop()
            except Exception:  # noqa: BLE001
                pass
            continue
        owner = getattr(getattr(t, "_target", None), "__self__", None)
        if isinstance(owner, socketserver.BaseServer) \
                and getattr(t._target, "__name__", "") == "serve_forever" and owner not in servers:
            servers.add(owner)               # one shutdown per server (handler threads too)
            _shutdown_server(owner)
    for o in _owners():
        if o in before_owners:
            continue
        try:
            _signal(o)
        except Exception:  # noqa: BLE001
            pass


def _is_gateway(t: threading.Thread) -> bool:
    if type(t).__module__.startswith("multibus."):
        return True
    target = getattr(t, "_target", None)
    return str(getattr(target, "__module__", "") or "").startswith("multibus.")


def census() -> List[str]:
    """The names of the gateway threads still alive."""
    return sorted(t.name for t in threading.enumerate() if t.is_alive() and _is_gateway(t))
