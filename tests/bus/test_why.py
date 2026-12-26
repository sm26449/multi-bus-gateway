# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Why a device is not read, in words (live audit M1, M2, M12): the reason of a
polled device, the words of Test, the table a Test reads, and what a silent unit
does to the load of its bus."""
import errno
import socket
import socketserver
import struct
import threading
import time

import pytest

from multibus.core import why
from multibus.core.config import ModbusConfig
from multibus.devices.buses import load_view
from multibus.transports.modbus import modbus_client as mc
from tests.devices.test_devices_api import make_app, needs_tc


@pytest.mark.parametrize("no, code", [
    (errno.ECONNREFUSED, "refused"), (errno.EHOSTUNREACH, "no_route"), (errno.ETIMEDOUT, "timed_out"),
    (errno.ENOENT, "port_missing"), (errno.EACCES, "no_permission"), (errno.EBUSY, "busy"),
])
def test_the_usual_errors_are_said_in_words(no, code):
    r = why.said(OSError(no, "whatever"), "192.0.2.5:502")
    assert r.code == code and "Errno" not in r and "192.0.2.5:502" in r
    assert why.wire(r) == {"code": code, "where": "192.0.2.5:502"}


def test_the_page_has_every_reason_in_both_languages_with_the_same_values():
    import json
    import re
    from pathlib import Path
    ui = Path(__file__).resolve().parents[2] / "ui" / "languages"
    en, ro = (json.loads((ui / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ro"))
    for code, text in why.TEXTS.items():
        assert en[f"why.{code}"] == text
        assert set(re.findall(r"{\w+}", ro[f"why.{code}"])) == set(re.findall(r"{\w+}", text)), code


def test_a_number_inside_a_text_and_a_wrapped_error_are_read_too():
    assert why.said(Exception("[Errno 2] could not open port /dev/ttyQ: [Errno 2] No such file"), "/dev/ttyQ").code \
        == "port_missing"
    import urllib.error
    assert why.said(urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "x")), "h:80").code == "refused"
    assert why.said(socket.timeout("timed out"), "h:80").code == "timed_out"
    assert why.said(OSError(errno.ENODEV, "x"), "can0", "no_interface").code == "no_interface"
    odd = why.said(ValueError("[Errno 99] something else"), "h")
    assert odd == "something else" and why.wire(odd) is None


def test_how_long():
    assert [why.lasted(s) for s in (5, 125, 3600, 11100, 187200)] == ["5 s", "2 min", "1 h", "3 h 5 min", "2 d 4 h"]


class _Meter(socketserver.BaseRequestHandler):
    """Answers FC4 for unit 1 (FC3: exception 2), is silent for unit 9."""

    def handle(self):
        while True:
            head = self.request.recv(7)
            if len(head) < 7:
                return
            tid, _p, n, unit = struct.unpack(">HHHB", head)
            pdu = self.request.recv(n - 1)
            self.server.asked.append((unit, pdu[0]))
            if unit == 9:
                continue
            count = struct.unpack(">H", pdu[3:5])[0]
            out = bytes([4, 2 * count]) + b"\0\1" * count if pdu[0] == 4 else bytes([pdu[0] | 0x80, 2])
            self.request.sendall(struct.pack(">HHHB", tid, 0, len(out) + 1, unit) + out)


@pytest.fixture
def meter():
    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = daemon_threads = True
    srv = Server(("127.0.0.1", 0), _Meter)
    srv.asked = []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _conn(port, unit=1, **kw):
    return mc.ModbusConnection(ModbusConfig(host="127.0.0.1", port=port, unit_id=unit, timeout=0.2,
                                            retry_attempts=1, retry_delay=0, **kw), trace_label=f"d{unit}")


def test_a_modbus_connection_knows_why(meter):
    c = _conn(meter.server_address[1])
    assert c.read_registers(0, 2, "holding") is None and c.why.code == "exception"
    assert c.read_registers(0, 2, "input") == [1, 1] and c.why is None
    c.disconnect()
    silent = _conn(meter.server_address[1], unit=9)
    assert silent.read_registers(0, 2, "input") is None and silent.why.code == "no_answer"
    silent.disconnect()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    dead = _conn(free)
    assert dead.connect() is False and dead.why.code == "refused"
    assert dead.read_registers(0, 2) is None and dead.why.code == "refused"
    dead.disconnect()


def _yaml(port, kind="input"):
    return f"""
devices:
  - id: em
    enabled: false
    template: eastron_sdm120
    connection: {{ protocol: tcp, host: 127.0.0.1, port: {port}, unit_id: 1, timeout: 0.3 }}
"""


@needs_tc
def test_a_test_reads_the_table_of_the_address(tmp_path, meter):
    cfg, client = make_app(tmp_path, extra_yaml=_yaml(meter.server_address[1]))
    cfg.save_device_registers("em", [{"address": 0, "name": "voltage", "label": "V", "unit": "V",
                                      "data_type": "float", "poll_group": "normal", "register_type": "input"}])
    r = client.post("/api/devices/em/test").json()
    assert r["ok"] is True and "exception" not in r["message"], r
    assert meter.asked == [(1, 4)]
    # the wizard's: the model says what is read first, and from where
    r = client.post("/api/devices/test", json={"template": "eastron_sdm120", "connection": {
        "protocol": "tcp", "host": "127.0.0.1", "port": meter.server_address[1], "unit_id": 1, "timeout": 0.3}}).json()
    assert r["ok"] is True and "exception" not in r["message"], r


@needs_tc
def test_a_test_says_the_reason_and_its_code(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    _cfg, client = make_app(tmp_path)
    r = client.post("/api/devices/test", json={"connection": {
        "protocol": "tcp", "host": "127.0.0.1", "port": free, "unit_id": 1, "timeout": 0.3}}).json()
    assert r["ok"] is False and r["why"]["code"] == "refused" and "refused" in r["message"], r


def test_a_silent_unit_is_not_an_overloaded_bus():
    m = mc._WireMeter(now=0.0)
    for k in range(60):
        m.add(0.9, now=float(k + 1), lost_by=("em9", 9))
        m.add(0.08, now=float(k + 1))
    m.miss(now=59.0)
    real = time.monotonic
    try:
        mc.time.monotonic = lambda: 60.0
        occ = mc._occupancy([m])
    finally:
        mc.time.monotonic = real
    v = load_view(occ)
    assert v["pct"] == 98 and v["over_capacity"] is False and v["level"] == "high"
    assert v["waiting_pct"] == 90 and v["waiting_on"] == {"device": "em9", "unit": 9}
    # the same load made of answers is over capacity
    assert load_view({"share": 0.98, "missed": 0})["over_capacity"] is True
    assert load_view({"share": 0.4, "missed": 1})["over_capacity"] is True


def test_the_unit_that_costs_the_time_is_named_by_the_reads(meter):
    port = meter.server_address[1]
    good, silent = _conn(port, 1), _conn(port, 9)
    assert good.read_registers(0, 2, "input")
    silent.read_registers(0, 2, "input")
    good._arbiter.wire._born -= 60
    occ = mc.bus_occupancy("127.0.0.1", port)
    assert [x["device"] for x in occ["lost_by"]] == ["d9"]
    good.disconnect()
    silent.disconnect()
