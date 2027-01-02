# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""WRITE-SRC-1, FC16-WRAP-1: one source of a unit writes, and the envelope, the
encoding and the transport are all that source's."""
import pytest

from multibus.core.config import DeviceConfig, ModbusConfig, SourceConfig
from multibus.core.config.models import device_wire_identity
from multibus.devices.multi_source import MultiSourceClient
from multibus.catalog.device_template import parse_template
from tests.devices.test_devices_api import needs_tc

pytestmark = needs_tc

HHMM = {"address": 250, "name": "slot", "data_type": "uint16", "format": "hhmm", "writable": True,
        "write_min": 0, "write_max": 2359, "write_safe": 0}
READ_ONLY = {"address": 250, "name": "power", "data_type": "uint16"}


def _set(register, **kw):
    return {"set": {"params": {"value": {"min": 0, "max": 100000, "required": True}},
                    "writes": [{"register": register, "value": "${value}"}], **kw}}


class _Wire:
    """A slave: what was written to it, and where its driver was told to look."""

    def __init__(self, bus):
        self.bus, self.mem, self.writes, self.reads = bus, {}, [], []
        self.config = None

    def read_registers(self, address, count, register_type='holding', **kw):
        self.reads.append((address, count))
        return [self.mem.get(address + i, 0) for i in range(count)]

    def write(self, address, register_type='holding', values=None, **kw):
        self.writes.append((address, list(values)))
        self.mem.update({address + i: v for i, v in enumerate(values)})
        return True, None

    def record_event(self, *a):
        pass


class _Drv:
    """The surface of a ModbusClient a write meets."""

    def __init__(self, bus, byte_order='big', max_read=0, fc16_only=False):
        self.connection = _Wire(bus)
        self.byte_order, self.max_read, self.fc16_only = byte_order, max_read, fc16_only
        self.registers, self.connected, self.swept = [], True, []

    def write_value(self, address, register_type, data_type, value, scale=1.0, offset=0.0, prefer_fc6=False):
        words = [int(float(value))]
        ok, err = self.connection.write(address, register_type, words)
        return ok, err, words

    def read_register(self, address, data_type, register_type):
        return self.connection.mem.get(address)

    def read_registers_batch(self, registers):
        return {}

    def poll_now(self, group=None):
        self.swept.append(group)
        return 1

    def get_stats(self):
        return {'connected': True, 'successful_reads': 1, 'failed_reads': 0}

    def data_health(self, *a, **kw):
        return {'status': 'ok', 'last_success_ts': 1.0, 'connected': True}

    def disconnect(self):
        self.connected = False


def _src(sid, template='', enabled=True, host='', protocol='tcp'):
    return SourceConfig(id=sid, template=template, enabled=enabled, protocol=protocol,
                        connection=ModbusConfig(host=host or f"192.0.2.{ord(sid[0])}", port=502))


def _app(tmp_path, sources, templates, drivers, running=None, commands=(), template='', mqtt=None, cfg_out=None):
    """A unit read through ``sources``; ``drivers`` by source id, those of ``running`` started."""
    from fastapi.testclient import TestClient

    from multibus import auth as _authmod
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    cfg.security.allow_writes = True
    cfg.ui.auth_enabled = True
    cfg.ui.auth_username, cfg.ui.auth_password = "admin", _authmod.hash_password("pw")
    dev = DeviceConfig(id="ctrl", name="ctrl", template=template, protocol="tcp", sources=list(sources),
                       commands=[{"name": n, "enabled": True} for n in commands])
    on = running if running is not None else [s.id for s in sources if s.enabled]
    client = MultiSourceClient("ctrl", [(s, drivers[s.id]) for s in sources if s.id in on])
    cfg.mqtt.allow_write_entities, cfg.mqtt.username = mqtt is not None, "gw"
    if cfg_out is not None:
        cfg_out.append(cfg)
    app, _ = create_api(cfg, None, mqtt, None, devices=[(d, None) for d in cfg.devices] + [(dev, client)])
    for tid, (regs, extra) in templates.items():
        app.state.template_registry._templates[tid] = parse_template({"device_template": {
            "schema_version": 1, "id": tid, "name": tid, "protocol": {}, "registers": regs, **extra}}, builtin=True)
    web = TestClient(app, raise_server_exceptions=False)
    web.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    return app, web, dev


def _write(web, **kw):
    return web.post("/api/devices/ctrl/write", json={"address": 250, **kw})


# ── the raw write ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("template", ["", "ta"])
def test_a_disabled_source_declares_nothing_for_the_one_that_writes(tmp_path, template):
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    _a, web, _d = _app(tmp_path, [_src("a", "ta", enabled=False), _src("b", "tb")],
                       {"ta": ([HHMM], {}), "tb": ([READ_ONLY], {})}, drv, template=template)
    r = _write(web, value="05:55")
    assert r.status_code == 403, r.text
    assert drv["b"].connection.writes == []
    info = web.get("/api/devices/ctrl/write-info/holding/250").json()
    assert info["declared"] is False


def test_what_a_second_source_declares_is_not_written_through_the_first(tmp_path):
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    _a, web, _d = _app(tmp_path, [_src("a", "ta"), _src("b", "tb")],
                       {"ta": ([READ_ONLY], {}), "tb": ([{**HHMM, "address": 300}], {})}, drv)
    assert web.post("/api/devices/ctrl/write", json={"address": 300, "value": 5}).status_code == 403
    assert drv["a"].connection.writes == drv["b"].connection.writes == []


@pytest.mark.parametrize("sources,wrote", [
    ([("a", "ta", True, "tcp")], "a"),                                              # one source
    ([("a", "ta", True, "tcp"), ("b", "tb", True, "tcp")], "a"),                    # the first of two
    ([("h", "tb", True, "http"), ("a", "ta", True, "tcp")], "a"),                   # a read-only one before it
    ([("b", "tb", False, "tcp"), ("a", "ta", True, "tcp")], "a"),                   # the first one is off
    ([("a", "", True, "tcp")], "a"),                                                # its map is the device's
])
def test_the_first_enabled_modbus_source_writes_by_its_own_map(tmp_path, sources, wrote):
    drv = {s[0]: _Drv(f"{s[0]}:502") for s in sources}
    if "h" in drv:
        drv["h"] = type("Http", (), {"publish_callback": None})()
    _a, web, _d = _app(tmp_path, [_src(i, t, e, protocol=p) for i, t, e, p in sources],
                       {"ta": ([HHMM], {}), "tb": ([READ_ONLY], {})}, drv, template="ta")
    r = _write(web, value="05:55")
    assert r.status_code == 200, r.text
    assert drv[wrote].connection.writes == [(250, [555])]
    assert all(d.connection.writes == [] for i, d in drv.items() if i not in (wrote, "h"))


def test_a_source_that_did_not_start_is_not_replaced_by_the_next(tmp_path):
    """The map says source a writes; what runs would write on b: refused, a return to safe too."""
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    app, web, dev = _app(tmp_path, [_src("a", "ta"), _src("b", "tb")],
                         {"ta": ([HHMM], _tpl_cmd("slot")), "tb": ([READ_ONLY], {})}, drv, running=["b"], commands=["set"])
    r = web.post("/api/devices/ctrl/write",
                 json={"address": 400, "value": 5, "data_type": "uint16", "unguarded": True})
    assert r.status_code == 409 and "source" in r.text, r.text
    r = web.post("/api/devices/ctrl/commands/set", json={"value": 5})
    assert r.status_code == 409 and "source" in r.text, r.text
    _i, cfg, cl = app.state.registry.find("ctrl")
    got = app.state.run_command(cfg, cl, "set", {"value": 0}, who="lease", ip="-", via="lease-revert",
                                is_current=lambda: True)
    assert got[0] == 409, got
    assert drv["b"].connection.writes == []


# ── commands ─────────────────────────────────────────────────────────────────

def test_a_single_source_writes_whatever_it_was_called_at_the_start(tmp_path):
    from multibus.control.command_transport import writes_elsewhere
    drv = _Drv("a:502")
    dev = DeviceConfig(id="ctrl", name="ctrl", protocol="tcp", sources=[_src("default", "ta")])
    assert writes_elsewhere(dev, MultiSourceClient("ctrl", [(_src("sunspec", "ta"), drv)])) is None
    # a read-only one beside it changes nothing
    beside = MultiSourceClient("ctrl", [(_src("h", protocol="http"), _Drv("h")), (_src("sunspec", "ta"), drv)])
    assert writes_elsewhere(dev, beside) is None
    # two were running, one of them is what is left in the configuration: that one must be the writer
    two = MultiSourceClient("ctrl", [(_src("b", "ta"), _Drv("b:502")), (_src("default", "ta"), drv)])
    assert "not running" in writes_elsewhere(dev, two)


def _tpl_cmd(register, **kw):
    return {"commands": _set(register, **kw)}


def test_a_command_writes_by_the_map_of_the_source_that_writes(tmp_path):
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    row = {"name": "slot", "data_type": "uint16", "writable": True}
    _a, web, _d = _app(tmp_path, [_src("a", "ta", enabled=False), _src("b", "tb")],
                       {"ta": ([{**row, "address": 250}], _tpl_cmd("slot")),
                        "tb": ([{**row, "address": 900}], _tpl_cmd("slot"))}, drv, commands=["set"])
    r = web.post("/api/devices/ctrl/commands/set", json={"value": 7})
    assert r.status_code == 200, r.text
    assert drv["b"].connection.writes == [(900, [7])]


def test_a_command_uses_the_byte_order_and_the_read_size_of_its_source(tmp_path):
    drv = {"a": _Drv("a:502", byte_order="little", max_read=2)}
    rows = [{"address": 10, "name": "p", "data_type": "uint32", "writable": True},
            {"address": 12, "name": "q", "data_type": "uint32"}]
    _a, web, _d = _app(tmp_path, [_src("a", "ta")], {"ta": (rows, _tpl_cmd(
        "p", verify=[{"read": "p", "expect": "${value}"}, {"read": "q", "min": 0}], readback_group="normal"))},
        drv, commands=["set"])
    r = web.post("/api/devices/ctrl/commands/set", json={"value": 65537 + 1})
    assert r.status_code == 200 and r.json()["status"] == "success", r.text
    assert drv["a"].connection.writes == [(10, [2, 1])]                 # the low word first
    assert all(n <= 2 for _s, n in drv["a"].connection.reads)
    assert drv["a"].swept == ["normal"]                                 # and it is read again at once


# ── the choice itself ────────────────────────────────────────────────────────

def test_who_writes():
    from multibus.core.config.models import writing_source
    a, b, m = _src("a", enabled=False), _src("b"), _src("m", protocol="mqtt")
    dev = DeviceConfig(id="d", sources=[a, m, b])
    assert writing_source(dev) is b                                      # Modbus before MQTT, wherever it stands
    assert writing_source(DeviceConfig(id="d", sources=[a, m])) is m
    assert writing_source(DeviceConfig(id="d", sources=[a])) is None
    assert writing_source(DeviceConfig(id="d", sources=[a]), off=True) is a
    assert writing_source(DeviceConfig(id="d", sources=[_src("t", protocol="rtu_tap")])) is None
    bare = writing_source(DeviceConfig(id="d", template="t", protocol="tcp"))
    assert bare.template == "t" and bare.protocol == "tcp"


def test_another_source_writing_is_another_target():
    a, b = _src("a"), _src("b")
    off = SourceConfig(**{**a.__dict__, "enabled": False})
    one = device_wire_identity(DeviceConfig(id="d", sources=[a, b]))
    assert one != device_wire_identity(DeviceConfig(id="d", sources=[off, b]))
    assert one != device_wire_identity(DeviceConfig(id="d", sources=[b, a]))
    assert one == device_wire_identity(DeviceConfig(id="d", sources=[_src("a"), _src("b")]))


# ── FC16-WRAP-1 ──────────────────────────────────────────────────────────────

def test_fc6_is_refused_through_the_client_a_device_really_has(tmp_path):
    drv = {"a": _Drv("a:502", fc16_only=True)}
    _a, web, _d = _app(tmp_path, [_src("a", "ta")], {"ta": ([HHMM], {})}, drv)
    r = _write(web, value=555, prefer_fc6=True)
    assert r.status_code == 422 and "FC16" in r.text, r.text
    assert drv["a"].connection.writes == []
    assert _write(web, value=555).status_code == 200


# ── what the second review found ─────────────────────────────────────────────

ROW = {"name": "slot", "data_type": "uint16", "writable": True}
TWO_MAPS = {"ta": ([{**ROW, "address": 250}], {"commands": _set("slot", safe={"value": 0}, skip_if_set=True)}),
            "tb": ([{**ROW, "address": 900}], {"commands": _set("slot", safe={"value": 0})})}


def test_sources_that_exchange_their_templates_end_the_leases_first(tmp_path):
    """WRITE-SRC-2: same wires, same list of templates; the safe value went to the other map's address."""
    import copy

    from multibus.api.safe_return import ending
    from multibus.control.command_transport import writes_elsewhere
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    app, web, dev = _app(tmp_path, [_src("a", "ta"), _src("b", "tb")], TWO_MAPS, drv, commands=["set"])
    assert web.post("/api/devices/ctrl/commands/set", json={"value": 1, "lease_s": 60}).json()["lease_armed"] is True
    new = copy.deepcopy(dev)
    new.sources[0].template, new.sources[1].template = "tb", "ta"
    assert ending([dev], [new]) == ["ctrl"] and ending([dev], [copy.deepcopy(dev)]) == []
    # and should one still come after the change: never the new map through the client that was kept
    app.state.registry.replace("ctrl", new)
    _i, cfg, cl = app.state.registry.find("ctrl")
    got = app.state.run_command(cfg, cl, "set", {"value": 0}, who="lease", ip="-", via="lease-revert",
                                is_current=lambda: True)
    assert got[0] == 409 and "earlier template" in got[1]["reason"], got
    assert drv["a"].connection.writes == [(250, [1])] and drv["b"].connection.writes == []
    # a raw write's return has its own address
    assert writes_elsewhere(new, cl, app.state.applied_wire, True, own_address=True) is None


@pytest.mark.parametrize("several", [True, False])
def test_another_sources_reading_does_not_end_a_return_to_safe(tmp_path, several):
    """SKIP-SRC-1: b reports 0 at the address where a still holds 1. a's own reading counts."""
    import time
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    srcs = [_src("a", "ta")] + ([_src("b", "tb")] if several else [])
    app, web, _d = _app(tmp_path, srcs, TWO_MAPS, drv, commands=["set"])
    assert web.post("/api/devices/ctrl/commands/set", json={"value": 1, "lease_s": 60}).status_code == 200
    app.state.registry.store_for("ctrl")[250] = {"name": "other", "value": 0, "mono": time.monotonic(), "ts": time.time(),
                                                 "interval": 60}
    _i, cfg, cl = app.state.registry.find("ctrl")
    code, res = app.state.run_command(cfg, cl, "set", {"value": 0}, who="lease", ip="-", via="lease-revert",
                                      is_current=lambda: True)
    assert code == 200, res
    assert drv["a"].connection.writes == [(250, [1])] + ([(250, [0])] if several else [])
    if several:
        app.state.registry.store_for("ctrl")[250].update(name="slot", source="a", value=0, mono=time.monotonic())
        code, res = app.state.run_command(cfg, cl, "set", {"value": 0}, who="x", ip="-", via="api")
        assert code == 200 and res.get("already_set") is True and len(drv["a"].connection.writes) == 2


def test_the_live_store_says_which_source_read_a_value(tmp_path):
    drv = {"a": _Drv("a:502"), "b": _Drv("b:502")}
    app, _w, _d = _app(tmp_path, [_src("a", "ta"), _src("b", "tb")], TWO_MAPS, drv)
    _i, _c, cl = app.state.registry.find("ctrl")
    for sid, drv_ in (("a", drv["a"]), ("b", drv["b"])):
        drv_.publish_callback("normal", {250: {"value": 1, "ts": 1.0, "mono": 1.0, "register": _sel(f"of_{sid}")}})
        assert app.state.registry.store_for("ctrl")[250]["source"] == sid


def test_a_raw_write_goes_through_the_driver_a_command_uses(tmp_path):
    """WRITE-SRC-3: the first source that merely has a write_value is not the writer."""
    drv = {"m": _Drv("m"), "a": _Drv("a:502")}
    _a, web, _d = _app(tmp_path, [_src("m", "tb", protocol="mqtt"), _src("a", "ta")],
                       {"ta": ([HHMM], {}), "tb": ([READ_ONLY], {})}, drv)
    r = _write(web, value=555)
    assert r.status_code == 200 and r.json()["verified"] is True, r.text
    assert drv["a"].connection.writes == [(250, [555])] and drv["m"].connection.writes == []


def _ha(tmp_path, rows_a, rows_b, a_on=False, read_first=None):
    """A unit of two sources with what each has selected; (what is announced, the handler, drivers)."""
    from unittest.mock import MagicMock

    from tests.outputs.test_ha_write_entities import _pub
    drv, mqtt, out = {"a": _Drv("a:502"), "b": _Drv("b:502")}, MagicMock(), []
    mqtt.connected = True
    app, _w, dev = _app(tmp_path, [_src("a", "ta", enabled=a_on), _src("b", "tb")] if not a_on else
                        [_src("b", "tb"), _src("a", "ta")],
                        {"ta": ([{**ROW, "address": 250, "name": "lamp"}], {}),
                         "tb": ([{**ROW, "address": 250, "name": "contactor", "write_min": 0, "write_max": 1}], {})},
                        drv, mqtt=mqtt, cfg_out=out)
    cfg = out[0]
    dev.mqtt_topic_prefix = "t/ctrl"
    for sid, rows in (("a", rows_a), ("b", rows_b)):
        cfg.save_device_registers("ctrl", [{"address": 250, "name": n, "label": n, "unit": "", "data_type": "uint16",
                                            "register_type": "holding", "poll_group": "normal", **kw} for n, kw in rows],
                                  source_id=sid)
    if read_first is not None:                       # the rows as the source of the first rank has them
        cfg.unit_registers = lambda _d: [read_first]
    mqtt.publish_device_discovery.reset_mock()
    for hook in list(mqtt.discovery_hooks):
        hook()
    said = [c for c in mqtt.publish_device_discovery.call_args_list if c.args[0] == "ctrl"][-1]
    pub = _pub(allow_write_entities=True)
    pub.publish_device_discovery(*said.args, **said.kwargs)
    handler = mqtt.set_command_write_handler.call_args[0][0]

    def send(reg, payload):
        handler("ctrl", reg, payload)
        app.state.command_dispatch.drain(5)
    return pub, send, drv


@pytest.mark.parametrize("a_on", [False, True])
def test_home_assistant_writes_only_rows_of_the_source_that_writes(tmp_path, a_on):
    """HA-SRC-1: "lamp" of source a and "contactor" of source b share address 250; b writes."""
    pub, send, drv = _ha(tmp_path, [("lamp", {})], [("contactor", {})], a_on)
    assert list(pub._command_map) == ["t/ctrl/contactor/set"]
    send(_sel("lamp"), "1")
    assert drv["a"].connection.writes == drv["b"].connection.writes == []
    send(pub._command_map["t/ctrl/contactor/set"][1], "1")
    assert drv["b"].connection.writes == [(250, [1])]


def test_a_row_the_writer_did_not_select_is_no_entity(tmp_path):
    pub, send, drv = _ha(tmp_path, [("contactor", {})], [])
    assert pub._command_map == {}
    send(_sel("contactor"), "1")
    assert drv["b"].connection.writes == []


def test_a_row_both_sources_have_is_announced_with_the_writers_options(tmp_path):
    pub, _send, _drv = _ha(tmp_path, [("contactor", {"enum": {"1": "Off", "0": "On"}})],
                           [("contactor", {"enum": {"0": "Off", "1": "On"}})])
    assert pub._command_map["t/ctrl/contactor/set"][1].enum == {"0": "Off", "1": "On"}


def test_such_a_row_keeps_the_topic_its_value_is_published_on(tmp_path):
    first = _sel("contactor")
    first.mqtt_topic = "own/place"
    pub, _send, _drv = _ha(tmp_path, [("contactor", {})], [("contactor", {"enum": {"0": "Off", "1": "On"}})], True, first)
    assert list(pub._command_map) == ["t/ctrl/own/place/set"]
    assert pub._command_map["t/ctrl/own/place/set"][1].enum == {"0": "Off", "1": "On"}


def _sel(name):
    from multibus.core.config import SelectedRegister
    return SelectedRegister(address=250, name=name, label=name, unit="", data_type="uint16", poll_group="normal")


@pytest.mark.parametrize("flat", [False, True, "inherited"])
def test_an_installations_safe_value_is_judged_by_the_map_its_units_write_by(tmp_path, flat):
    """EP-SAFE-1: the first source inherits its template, so its bounds count, not the second one's."""
    def bounds(top):
        return {"commands": {"set": {"params": {"value": {"min": 0, "max": top, "required": True}},
                                     "writes": [{"register": "slot", "value": "${value}"}]}}}
    rows = [{**ROW, "address": 250}]
    _a, web, _d = _app(tmp_path, [_src("a", "ta")], {"ta": (rows, bounds(50)), "tb": (rows, bounds(100))}, {"a": _Drv("a")})
    one = {"sources": [{"id": "one", "protocol": "tcp", "host": "192.0.2.1"},
                       {"id": "two", "protocol": "tcp", "host": "192.0.2.2", "template": "tb"}],
           "commands": [{"name": "set", "enabled": True, "safe": {"value": 80}}]}
    if flat == "inherited":                          # the installation's bindings, for a group that names none
        bindings = one.pop("commands")
        body = {"id": "pl", "name": "pl", "commands": bindings,
                "groups": [{"id": "g", "template": "ta", "units": [{"unit_id": 1}], **one}]}
    elif flat:
        # here the endpoint names tb and its first source ta
        one["sources"][0]["template"] = "ta"
        body = {"id": "pl", "name": "pl", "template": "tb", "connection": {"protocol": "tcp", "host": "192.0.2.1"},
                "units": [{"unit_id": 1}], **one}
    else:
        body = {"id": "pl", "name": "pl", "groups": [{"id": "g", "template": "ta", "units": [{"unit_id": 1}], **one}]}
    r = web.post("/api/endpoints", json=body)
    assert r.status_code == 422 and "safe" in r.text, r.text


@pytest.mark.parametrize("change", ["new group", "other map", "no change"])
def test_a_stored_safe_value_is_judged_again_for_another_map(tmp_path, change):
    """EP-SAFE-2: 80 was accepted for the map that takes 100; the one that takes 50 never could return to it."""
    def bounds(top):
        return {"commands": {"set": {"params": {"value": {"min": 0, "max": top, "required": True}},
                                     "writes": [{"register": "slot", "value": "${value}"}]}}}
    rows = [{**ROW, "address": 250}]
    _a, web, _d = _app(tmp_path, [_src("a", "ta")], {"ta": (rows, bounds(50)), "tb": (rows, bounds(100))}, {"a": _Drv("a")})

    def group(gid, tpl, unit):
        return {"id": gid, "template": tpl, "units": [{"unit_id": unit}], "connection": {"protocol": "tcp", "host": f"192.0.2.{unit}"}}
    body = {"id": "pl", "name": "pl", "commands": [{"name": "set", "enabled": True, "safe": {"value": 80}}],
            "groups": [group("g", "tb", 1)]}
    r = web.post("/api/endpoints", json=body)
    assert r.status_code == 200, r.text
    if change == "new group":
        body["groups"].append(group("h", "ta", 2))
    elif change == "other map":
        body["groups"] = [group("g", "ta", 1)]
    else:
        body["name"] = "renamed"
    r = web.put("/api/endpoints/pl", json=body)
    assert (r.status_code == 200) if change == "no change" else (r.status_code == 422 and "safe" in r.text), r.text
