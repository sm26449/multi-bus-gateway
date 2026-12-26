# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Bridges: boxes a serial bus is reached through, several slaves per bus,
devices following their bridge, and telling a transparent converter from a
Modbus TCP gateway by asking it."""
import socket
import struct
import threading

import pytest

from multibus.bridges import TYPES, resolve_connection, validate_bridge
from multibus.routes.bridges import _crc16
from tests.devices.test_devices_api import make_app, needs_tc


def test_the_three_kinds_are_described_by_data():
    assert {"mbg_serial_bridge", "rtu_transparent", "modbus_gateway"} <= set(TYPES)
    assert TYPES["rtu_transparent"]["framing"] == "rtu"
    assert TYPES["modbus_gateway"]["framing"] == "modbus_tcp"
    assert all(t.get("setup") for t in TYPES.values())


def test_a_device_on_a_bridge_gets_host_port_and_protocol_from_it():
    bridges = [{"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60",
                "ports": [{"port": 4196}]},
               {"id": "gw", "type": "modbus_gateway", "host": "192.0.2.61",
                "max_connections": 3, "ports": [{"port": 502}]}]
    a = resolve_connection({"bridge": "ws", "unit_id": 2}, bridges)
    assert (a["host"], a["port"], a["protocol"]) == ("192.0.2.60", 4196, "rtu-tcp")
    b = resolve_connection({"bridge": "gw", "bridge_port": 502, "unit_id": 5}, bridges)
    assert (b["protocol"], b["max_connections"]) == ("tcp", 3)
    gone = {"bridge": "nope", "host": "x"}
    assert resolve_connection(gone, bridges) == gone


def test_a_converter_declares_its_buses_and_errors_are_words():
    assert validate_bridge({"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60",
                            "ports": [{"port": 4196}]}) == []
    errs = " | ".join(validate_bridge({"id": "WS", "type": "x", "host": "", "ports": []}))
    for frag in ("id:", "type:", "host:"):
        assert frag in errs
    assert any("add at least one" in e for e in validate_bridge(
        {"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60"}))


def test_the_line_settings_of_a_bus_are_text():
    """REL-2: an object was stored and the card showed "[object Object]"."""
    def errs(serial):
        return validate_bridge({"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60",
                                "ports": [{"port": 4196, "serial": serial}]})
    for fine in ("9600 8N1", "", None, 9600):
        assert errs(fine) == [], fine
    for bad in ({"baud": 9600}, {}, [9600, "8N1"]):
        assert errs(bad) == ["ports[0].serial: text such as 9600 8N1"], bad


@needs_tc
def test_an_object_as_line_settings_is_refused_by_the_api(tmp_path):
    cfg, client = make_app(tmp_path)
    body = {"id": "ws", "name": "Panel", "type": "rtu_transparent", "host": "192.0.2.60",
            "ports": [{"port": 4196, "serial": {"baud": 9600}}]}
    assert client.post("/api/bridges", json=body).status_code == 422 and not cfg.bridges
    good = {**body, "ports": [{"port": 4196, "serial": "9600 8N1"}]}
    assert client.post("/api/bridges", json=good).status_code == 200
    assert client.put("/api/bridges/ws", json=body).status_code == 422
    assert cfg.get_raw_bridge("ws")["ports"][0]["serial"] == "9600 8N1"


@needs_tc
def test_several_slaves_on_one_bus_and_devices_follow_their_bridge(tmp_path):
    cfg, client = make_app(tmp_path)
    r = client.post("/api/bridges", json={"id": "ws", "name": "Panel", "type": "rtu_transparent",
                                          "host": "192.0.2.60", "ports": [{"port": 4196, "label": "bus A"}]})
    assert r.status_code == 200, r.text
    dev = lambda did, unit: {"id": did, "template": "fronius_smart_meter_65a", "enabled": False,  # noqa: E731
                             "connection": {"bridge": "ws", "bridge_port": 4196, "unit_id": unit}}
    assert client.post("/api/devices", json=dev("m1", 1)).status_code == 200
    assert client.post("/api/devices", json=dev("m2", 2)).status_code == 200      # same bus, another slave
    r = client.post("/api/devices", json=dev("m3", 2))
    assert r.status_code == 422 and "unit 2" in r.text                            # same slave twice
    d = {x.id: x for x in cfg.devices}
    assert (d["m1"].protocol, d["m1"].connection.host, d["m1"].connection.port) == ("rtu-tcp", "192.0.2.60", 4196)
    b = client.get("/api/bridges/ws").json()
    assert [x["unit_id"] for x in b["ports"][0]["devices"]] == [1, 2]
    assert b["state"]["status"] == "unknown"           # disabled devices: nothing to judge by
    # the box moves: its devices follow
    r = client.put("/api/bridges/ws", json={"name": "Panel", "type": "rtu_transparent",
                                            "host": "192.0.2.70", "ports": [{"port": 4196}]})
    assert r.status_code == 200
    assert {x.id: x.connection.host for x in cfg.devices if x.id in ("m1", "m2")} == \
        {"m1": "192.0.2.70", "m2": "192.0.2.70"}
    # a bridge in use cannot go
    assert client.delete("/api/bridges/ws").status_code == 409
    # a port the converter does not have is refused
    r = client.post("/api/devices", json={**dev("m4", 4), "connection": {
        "bridge": "ws", "bridge_port": 9999, "unit_id": 4}})
    assert r.status_code == 422 and "not a port" in r.text


@needs_tc
def test_our_bridge_gets_a_token_and_a_ready_command(tmp_path):
    cfg, client = make_app(tmp_path)
    r = client.post("/api/bridges", json={"id": "pi", "type": "mbg_serial_bridge", "host": "192.0.2.50"})
    assert r.status_code == 200, r.text
    assert r.json()["has_token"] is True and "token" not in r.json()
    setup = client.get("/api/bridges/pi/setup").json()
    assert setup["token"] and f"BRIDGE_TOKEN='{setup['token']}'" in setup["docker_run"]
    # editing without a token keeps the one made
    client.put("/api/bridges/pi", json={"type": "mbg_serial_bridge", "host": "192.0.2.51"})
    assert cfg.get_raw_bridge("pi")["token"] == setup["token"]


# ── telling the two converter modes apart ───────────────────────────────────

def _serve(handler):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            with c:
                c.settimeout(2)
                try:
                    data = c.recv(256)
                except OSError:
                    continue
                out = handler(data)
                if out:
                    c.sendall(out)
    threading.Thread(target=loop, daemon=True).start()
    return srv


def _transparent(data):          # a slave behind a transparent converter
    if len(data) == 8 and data[1] == 3:
        body = bytes([data[0], 3, 2, 0x12, 0x34])
        return body + struct.pack("<H", _crc16(body))
    return b""


def _gateway(data):              # a Modbus TCP gateway
    if len(data) >= 12:
        tid, _p, _l, unit, fn = struct.unpack(">HHHBB", data[:8])
        return struct.pack(">HHHBBBH", tid, 0, 5, unit, 3, 2, 0x1234)
    return b""


@needs_tc
@pytest.mark.parametrize("kind,handler,speaks", [("rtu_transparent", _transparent, "rtu"),
                                                 ("modbus_gateway", _gateway, "modbus_tcp")])
def test_probe_tells_transparent_from_gateway_and_says_when_the_type_is_wrong(tmp_path, kind, handler, speaks):
    srv = _serve(handler)
    port = srv.getsockname()[1]
    try:
        cfg, client = make_app(tmp_path)
        # declared as the OTHER kind on purpose
        wrong = "modbus_gateway" if kind == "rtu_transparent" else "rtu_transparent"
        client.post("/api/bridges", json={"id": "box", "type": wrong, "host": "127.0.0.1",
                                          "ports": [{"port": port}]})
        r = client.post("/api/bridges/box/probe", json={"port": port, "unit_id": 3}).json()
        assert r["speaks"] == speaks, r
        assert ("GATEWAY" if speaks == "modbus_tcp" else "TRANSPARENT") in r["verdict"]
        client.put("/api/bridges/box", json={"type": kind, "host": "127.0.0.1", "ports": [{"port": port}]})
        r = client.post("/api/bridges/box/probe", json={"port": port, "unit_id": 3}).json()
        assert r["verdict"].startswith("It speaks the way this bridge is set up"), r
    finally:
        srv.close()


@needs_tc
def test_renumbering_a_bus_takes_its_devices_and_a_used_bus_cannot_vanish(tmp_path):
    import yaml
    cfg, client = make_app(tmp_path)
    client.post("/api/bridges", json={"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60",
                                      "ports": [{"port": 4196}, {"port": 4197}]})
    for did, unit in (("da", 1), ("db", 2)):
        assert client.post("/api/devices", json={"id": did, "template": "fronius_smart_meter_65a",
            "enabled": False, "connection": {"bridge": "ws", "bridge_port": 4196, "unit_id": unit}}).status_code == 200
    # only the reference is saved
    saved = yaml.safe_load(cfg.config_path.read_text())["devices"]
    assert all(set(d["connection"]) <= {"bridge", "bridge_port", "unit_id", "timeout"} for d in saved)
    r = client.put("/api/bridges/ws", json={"type": "rtu_transparent", "host": "192.0.2.60",
                                            "ports": [{"port": 5000}, {"port": 4197}]})
    assert r.status_code == 200, r.text
    assert {d.id: d.connection.port for d in cfg.devices if d.id in ("da", "db")} == {"da": 5000, "db": 5000}
    r = client.put("/api/bridges/ws", json={"type": "rtu_transparent", "host": "192.0.2.60",
                                            "ports": [{"port": 4197}]})
    assert r.status_code == 409 and ":5000" in r.text


@needs_tc
def test_one_unit_twice_on_a_gateway_bus_is_refused_too(tmp_path):
    cfg, client = make_app(tmp_path)
    client.post("/api/bridges", json={"id": "gw", "type": "modbus_gateway", "host": "192.0.2.61",
                                      "ports": [{"port": 502}]})
    body = lambda did: {"id": did, "template": "fronius_smart_meter_65a", "enabled": False,  # noqa: E731
                        "connection": {"bridge": "gw", "bridge_port": 502, "unit_id": 2}}
    assert client.post("/api/devices", json=body("g1")).status_code == 200
    r = client.post("/api/devices", json=body("g2"))
    assert r.status_code == 422 and "unit 2" in r.text


# ── phase 2: scan a bus, its budget, moving devices, export / import ───────

def _rtu_bus(regs_by_unit):
    """A transparent converter: raw RTU over TCP, several slaves; FC3 only,
    an exception for an address a slave does not have."""
    def handler(data):
        if len(data) < 8:
            return b""
        unit, fn, addr, cnt = struct.unpack(">BBHH", data[:6])
        regs = regs_by_unit.get(unit)
        if regs is None:
            return b""                                    # no such slave: silence
        if fn != 3 or any((addr + i) not in regs for i in range(cnt)):
            body = bytes([unit, fn | 0x80, 2])
        else:
            vals = b"".join(struct.pack(">H", regs[addr + i]) for i in range(cnt))
            body = bytes([unit, 3, len(vals)]) + vals
        return body + struct.pack("<H", _crc16(body))
    return handler


def _serve_many(handler):
    """Like _serve, but answers every frame on a connection (a scan asks many)."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def conn(c):
        with c:
            c.settimeout(5)
            while True:
                try:
                    data = c.recv(256)
                except OSError:
                    return
                if not data:
                    return
                out = handler(data)
                if out:
                    c.sendall(out)

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=conn, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return srv


@needs_tc
def test_scanning_a_bus_finds_its_slaves_and_recognises_a_fingerprinted_one(tmp_path):
    import time as _t
    srv = _serve_many(_rtu_bus({3: {0: 1}, 7: {0: 5, 11: 731}}))   # unit 7 = Fronius 65A (model 731)
    port = srv.getsockname()[1]
    try:
        cfg, client = make_app(tmp_path)
        client.post("/api/bridges", json={"id": "ws", "type": "rtu_transparent", "host": "127.0.0.1",
                                          "ports": [{"port": port}]})
        # a transparent converter cannot say who else is connected (L3.7): asked first, then confirmed
        r = client.post(f"/api/bridges/ws/ports/{port}/scan", json={"from": 1, "to": 10, "timeout": 0.2})
        assert r.status_code == 409 and r.json()["detail"]["client"] == "unknown", r.text
        job = client.post(f"/api/bridges/ws/ports/{port}/scan",
                          json={"from": 1, "to": 10, "timeout": 0.2, "confirm_open": True}).json()["job"]
        for _ in range(100):
            st = client.get(f"/api/bus-scan/{job}").json()
            if st["state"] != "running":
                break
            _t.sleep(0.1)
        assert st["state"] == "done", st
        found = {f["unit_id"]: f for f in st["found"]}
        assert set(found) == {3, 7}
        assert found[7]["suggested"] == "fronius_smart_meter_65a"
        assert found[3]["suggested"] is None and found[3]["matches"] == []
    finally:
        srv.close()


@needs_tc
def test_a_device_moves_to_another_bus_keeping_its_identity_and_bridges_travel(tmp_path):
    import yaml
    cfg, client = make_app(tmp_path)
    client.post("/api/bridges", json={"id": "ws", "type": "rtu_transparent", "host": "192.0.2.60",
                                      "ports": [{"port": 4196}, {"port": 4197}]})
    body = {"id": "m1", "template": "fronius_smart_meter_65a", "enabled": False,
            "connection": {"bridge": "ws", "bridge_port": 4196, "unit_id": 1}}
    assert client.post("/api/devices", json=body).status_code == 200
    prefix = next(d for d in cfg.devices if d.id == "m1").mqtt_topic_prefix
    r = client.put("/api/devices/m1", json={**body, "connection": {"bridge": "ws", "bridge_port": 4197, "unit_id": 1}})
    assert r.status_code == 200, r.text
    d = next(d for d in cfg.devices if d.id == "m1")
    assert (d.connection.port, d.mqtt_topic_prefix) == (4197, prefix)     # moved; same topics
    # export, then import on another gateway
    text = client.get("/api/bridges/export").text
    assert "ws" in text
    (tmp_path / "gw2").mkdir()
    _cfg2, client2 = make_app(tmp_path / "gw2")
    prev = client2.post("/api/bridges/import", json={"yaml": text}).json()
    assert prev["bridges"][0]["status"] == "new" and _cfg2.get_raw_bridge("ws") is None
    done = client2.post("/api/bridges/import", json={"yaml": text, "apply": True}).json()
    assert done["bridges"][0]["status"] == "created" and _cfg2.get_raw_bridge("ws")["host"] == "192.0.2.60"
    # back home: replacing it with a file that drops a bus a device uses is refused
    one_bus = yaml.safe_load(text)
    one_bus["bridges"][0]["ports"] = [{"port": 4196}]
    r = client.post("/api/bridges/import", json={"yaml": yaml.safe_dump(one_bus), "replace": True}).json()
    assert r["bridges"][0]["status"] == "invalid" and "4197" in r["bridges"][0]["errors"][0]


@needs_tc
def test_listening_through_a_bridge_a_bus_is_polled_or_tapped_never_both(tmp_path):
    cfg, client = make_app(tmp_path)
    for b in ({"id": "ws", "name": "Panel", "type": "rtu_transparent", "host": "192.0.2.60",
               "ports": [{"port": 4196}, {"port": 4197}]},
              {"id": "gw", "name": "GW", "type": "modbus_gateway", "host": "192.0.2.61",
               "ports": [{"port": 502}]}):
        assert client.post("/api/bridges", json=b).status_code == 200
    tap = lambda did, unit, br="ws", port=4196: {  # noqa: E731
        "id": did, "template": "fronius_smart_meter_65a", "enabled": False,
        "connection": {"protocol": "rtu_tap", "bridge": br, "bridge_port": port, "unit_id": unit}}
    r = client.post("/api/devices", json=tap("t1", 1))
    assert r.status_code == 200, r.text
    assert client.post("/api/devices", json=tap("t2", 2)).status_code == 200     # two taps, one bus
    d = {x.id: x for x in cfg.devices}
    assert (d["t1"].protocol, d["t1"].connection.host, d["t1"].connection.port) == ("rtu_tap", "192.0.2.60", 4196)
    assert d["t1"].connection.bus == "192.0.2.60:4196"
    # saved as the reference, listening kept
    raw = next(x for x in cfg._raw_devices if x["id"] == "t1")["connection"]
    assert raw == {"protocol": "rtu_tap", "bridge": "ws", "bridge_port": 4196, "unit_id": 1}
    # the same unit twice, a polled device on a tapped bus, a gateway: refused
    r = client.post("/api/devices", json=tap("t3", 1))
    assert r.status_code == 422 and "already tapped" in r.text
    r = client.post("/api/devices", json={"id": "p1", "template": "fronius_smart_meter_65a", "enabled": False,
                                          "connection": {"bridge": "ws", "bridge_port": 4196, "unit_id": 9}})
    assert r.status_code == 422 and "polled or tapped" in r.text
    r = client.post("/api/devices", json=tap("t4", 1, br="gw", port=502))
    assert r.status_code == 422 and "transparent bridge" in r.text
    # …and the other way round: a polled bus takes no tap
    assert client.post("/api/devices", json={"id": "p2", "template": "fronius_smart_meter_65a", "enabled": False,
                                             "connection": {"bridge": "ws", "bridge_port": 4197,
                                                            "unit_id": 1}}).status_code == 200
    r = client.post("/api/devices", json=tap("t5", 3, port=4197))
    assert r.status_code == 422 and "polled or tapped" in r.text
    # the bridge says which bus is listened to, and nothing may transmit there
    b = client.get("/api/bridges/ws").json()
    by = {p["port"]: p for p in b["ports"]}
    assert by[4196]["tapped"] is True and by[4197]["tapped"] is False
    assert all(x["tap"] for x in by[4196]["devices"])
    # a tap holds the bus while it runs (ADR-0025: only an enabled listener
    # claims it; these were saved off so that no client starts in the test)
    for x in cfg.devices:
        if x.id in ("t1", "t2"):
            x.enabled = True
    r = client.post("/api/bridges/ws/ports/4196/scan", json={})
    assert r.status_code == 409 and "only listens" in r.text
    r = client.post("/api/bridges/ws/probe", json={"port": 4196, "unit_id": 1})
    assert r.status_code == 409


def test_lan_discovery_names_our_bridge_and_tells_converters_apart():
    """The kinds say where to look; our bridge answers /health, a converter is
    told by asking one register both ways. A host already added is not touched."""
    import http.server
    from multibus.bridges import TYPES as _T
    from multibus.bridges import discover

    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = b'{"status": "ok", "adapters": 2, "version": "1.4.0"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    tr, gw = _serve(_transparent), _serve(_gateway)
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(4)
    ports = {"h": hs.server_address[1], "t": tr.getsockname()[1], "g": gw.getsockname()[1],
             "s": silent.getsockname()[1]}
    conv = [ports["t"], ports["g"], ports["s"]]
    types = {"mbg_serial_bridge": {**_T["mbg_serial_bridge"], "lan_discovery": {
                 "ports": [ports["h"]], "http_path": "/health", "json_keys": ["adapters", "version"]}},
             "rtu_transparent": {**_T["rtu_transparent"], "lan_discovery": {"ports": conv}},
             "modbus_gateway": {**_T["modbus_gateway"], "lan_discovery": {"ports": conv}}}
    try:
        found = {x["port"]: x for x in discover(["127.0.0.1"], types=types, unit_id=3, timeout=0.3)}
        assert found[ports["h"]]["type"] == "mbg_serial_bridge" and found[ports["h"]]["version"] == "1.4.0"
        assert found[ports["t"]]["type"] == "rtu_transparent"
        assert found[ports["g"]]["type"] == "modbus_gateway"
        assert found[ports["s"]]["type"] == "" and set(found[ports["s"]]["candidates"]) == \
            {"rtu_transparent", "modbus_gateway"}
        again = discover(["127.0.0.1"], types=types, known={"127.0.0.1": "pi"}, timeout=0.3)
        assert again == [{"host": "127.0.0.1", "port": None, "bridge": "pi", "type": "",
                          "detail": "already added"}]
    finally:
        hs.shutdown()
        for s in (tr, gw, silent):
            s.close()


@needs_tc
def test_lan_discovery_route_keeps_to_the_lan(tmp_path):
    cfg, client = make_app(tmp_path)
    r = client.post("/api/bridges/discover", json={"cidr": "8.8.8.0/30"})
    assert r.status_code == 422 and "LAN" in r.text


@needs_tc
def test_a_modbus_device_changes_transport_keeping_its_map(tmp_path):
    """Editing may move a device between the Modbus variants (its map reads by
    address either way); HTTP/MQTT stay refused by the template-class check."""
    cfg, client = make_app(tmp_path)
    assert client.post("/api/bridges", json={"id": "gw", "name": "GW", "type": "modbus_gateway",
                                             "host": "192.0.2.61", "ports": [{"port": 502}]}).status_code == 200
    base = {"id": "mv", "template": "fronius_smart_meter_65a", "enabled": False}
    assert client.post("/api/devices", json={**base, "connection": {"protocol": "tcp", "host": "192.0.2.9",
                                                                    "port": 502, "unit_id": 1}}).status_code == 200
    r = client.put("/api/devices/mv", json={**base, "connection": {"protocol": "rtu", "serial_port": "/dev/ttyX",
                                                                   "baudrate": 9600, "unit_id": 1}})
    assert r.status_code == 200, r.text
    assert next(d for d in cfg.devices if d.id == "mv").protocol == "rtu"
    r = client.put("/api/devices/mv", json={**base, "connection": {"bridge": "gw", "bridge_port": 502, "unit_id": 4}})
    assert r.status_code == 200, r.text
    d = next(d for d in cfg.devices if d.id == "mv")
    assert (d.protocol, d.connection.host, d.connection.unit_id) == ("tcp", "192.0.2.61", 4)
    r = client.put("/api/devices/mv", json={**base, "connection": {"protocol": "http", "url": "http://192.168.1.5/x"}})
    assert r.status_code == 422


@needs_tc
def test_scan_lists_ports_the_bridge_cannot_serve_with_the_reason(tmp_path):
    """A board UART the bridge lists but cannot serve (no-access, a console)
    comes back with its status, reason and fix and NO port — never offered as
    a bus — beside the ports it serves. RS-485 mode reaches the bridge."""
    import http.server
    import json as _json
    posted = []
    params = {"baud": 9600, "parity": "N", "databits": 8, "stopbits": 1}
    adapters = [
        {"stable_id": "1a86:7523@1-1", "dev": "/dev/ttyUSB0", "model": "USB Serial", "serial": "",
         "tcp_port": 7001, "available": True, "excluded": False, "kind": "usb",
         "label": "USB Serial (USB 1-1)", "status": "ok", "reason": "", "fix": "",
         "serial_params": params, "serial_text": "9600 8N1", "rs485": False},
        {"stable_id": "spi0.0:0", "dev": "/dev/ttySC0", "model": "", "serial": "",
         "tcp_port": None, "available": False, "excluded": False, "kind": "board",
         "label": "SC16IS752 ch0 (spi0.0)", "status": "no-access", "needs_major": 509,
         "reason": "the container may not open device major 509", "fix": "sh scripts/serial-access.sh",
         "serial_params": params, "serial_text": "9600 8N1", "rs485": False},
        {"stable_id": "107d001000.serial", "dev": "/dev/ttyAMA10", "tcp_port": None,
         "available": False, "kind": "board", "label": "pl011-axi (107d001000.serial)",
         "status": "reserved", "reason": "kernel console (console=ttyAMA10 in /proc/cmdline)"},
    ]

    adapters.append({"stable_id": "00:05", "dev": "/dev/ttyS0", "tcp_port": None,
                     "available": False, "kind": "board", "label": "serial (00:05)",
                     "status": "not-enabled", "needs_enable": True, "enabled": False,
                     "reason": "a UART of the board itself: served only once enabled"})
    warning = {"slot": 1, "rule": "509:*", "driver": "sc16is7xx", "fix": "sh scripts/serial-access.sh",
               "message": "device rule slot BRIDGE_TTY_1=509:* (written for sc16is7xx): no device "
                          "has that number now"}

    class Bridge(http.server.BaseHTTPRequestHandler):
        def _send(self, obj):
            body = _json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                self._send({"status": "ok", "adapters": 3, "version": "3.93.0",
                            "warnings": [warning["message"]]})
                return
            self._send({"version": "3.93.0", "hostname": "pi5", "adapters": adapters,
                        "warnings": [warning]})

        def do_POST(self):  # noqa: N802
            posted.append((self.path, _json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self._send({"stable_id": "spi0.0:0", "serial_text": "9600 8N1 RS-485", "rs485": True})

        def log_message(self, *a):
            pass
    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Bridge)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    try:
        _cfg, client = make_app(tmp_path)
        r = client.post("/api/bridges", json={"id": "pi", "type": "mbg_serial_bridge", "host": "127.0.0.1",
                                              "control_port": hs.server_address[1]})
        assert r.status_code == 200, r.text
        s = client.get("/api/bridges/pi/scan").json()
        by = {p["key"]: p for p in s["ports"]}
        assert set(by) == {"1a86:7523@1-1", "spi0.0:0", "107d001000.serial", "00:05"}
        assert by["00:05"]["status"] == "not-enabled" and by["00:05"]["needs_enable"] is True
        assert by["00:05"]["port"] is None
        assert s["warnings"][0]["slot"] == 1 and "sc16is7xx" in s["warnings"][0]["message"]
        assert by["1a86:7523@1-1"]["port"] == 7001 and by["1a86:7523@1-1"]["status"] == "ok"
        sc = by["spi0.0:0"]
        assert sc["port"] is None and sc["available"] is False and sc["status"] == "no-access"
        assert sc["kind"] == "board" and sc["label"] == "SC16IS752 ch0 (spi0.0)"
        assert sc["fix"] == "sh scripts/serial-access.sh" and "509" in sc["reason"]
        assert by["107d001000.serial"]["status"] == "reserved" and by["107d001000.serial"]["port"] is None
        r = client.post("/api/bridges/pi/ports/spi0.0%3A0/serial", json={"rs485": True, "baud": 9600})
        assert r.status_code == 200, r.text
        assert posted[-1] == ("/adapters/spi0.0%3A0/serial", {"baud": 9600, "rs485": True})
        client.post("/api/bridges/pi/ports/spi0.0%3A0/serial", json={"rs485": "yes", "baud": 9600})
        assert posted[-1][1] == {"baud": 9600}                    # only a real boolean is passed on
        n = len(posted)
        r = client.post("/api/bridges/pi/ports/1a86%3A7523%401-1/serial", json={"rs485": True})
        assert r.status_code == 422 and "board UART" in r.text and len(posted) == n
        r = client.post("/api/bridges/pi/ports/00%3A05/enable", json={"enabled": True})
        assert r.status_code == 200 and posted[-1] == ("/adapters/00%3A05/enable", {"enabled": True})
        assert client.post("/api/bridges/pi/ports/00%3A05/enable", json={"enabled": 1}).status_code == 422
        # the bridge's own warning reaches its card: degraded, with the reason
        import time as _t
        for _ in range(30):
            card = next(b for b in client.get("/api/bridges").json()["bridges"] if b["id"] == "pi")
            if (card.get("state") or {}).get("status") not in (None, "checking"):
                break
            _t.sleep(0.1)
        assert card["state"]["status"] == "degraded" and "BRIDGE_TTY_1" in card["state"]["detail"]
    finally:
        hs.shutdown()
        hs.server_close()
