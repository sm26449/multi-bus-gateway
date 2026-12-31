# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""`format: hhmm` (DEYE-FMT-1): hour * 100 + minute is shown as a time of day,
and stays the number it was for whoever counts with it."""
import copy
import json
import time
from types import SimpleNamespace

import pytest

from multibus.catalog.device_template import TemplateRegistry, parse_template, validate_template
from multibus.codec.value_decode import apply_corrections, decode_hhmm, numeric_value, parse_hhmm
from multibus.core.config import SelectedRegister

ROW = {"address": 250, "name": "tou_time_1", "data_type": "uint16", "format": "hhmm",
       "writable": True, "write_min": 0, "write_max": 2359}


def _reg(**kw):
    return SelectedRegister(**{**dict(address=250, name="tou_time_1", label="T", unit="", data_type="uint16",
                                      poll_group="settings", format="hhmm"), **kw})


def _tpl(**kw):
    return {"device_template": {"id": "x_fmt", "name": "X", "protocol": {}, "registers": [{**ROW, **kw}]}}


@pytest.mark.parametrize("raw,text", [(555, "05:55"), (100, "01:00"), (0, "00:00"), (2359, "23:59"),
                                      (2400, "24:00"), (1290, "1290"), (2401, "2401"), (65535, "65535"),
                                      (555.0, "05:55")])
def test_what_is_shown(raw, text):
    got = apply_corrections(raw, _reg())
    assert got == text and isinstance(got, str) and numeric_value(got) == raw
    assert json.dumps(got) == json.dumps(text)
    assert numeric_value(copy.deepcopy(got)) == raw


def test_a_sentinel_is_still_missing():
    assert apply_corrections(65535, _reg(nan=True)) is None


@pytest.mark.parametrize("given,want", [("05:55", 555), ("5:55", 555), ("24:00", 2400), ("24:01", "24:01"),
                                        ("12:60", "12:60"), (555, 555), ("555", "555"), (None, None)])
def test_what_a_write_takes(given, want):
    assert parse_hhmm(given) == want


# ── who counts keeps the number ──────────────────────────────────────────────

def _store(raw=555):
    return {250: {"name": "tou_time_1", "value": decode_hhmm(raw), "mono": time.monotonic(), "ts": time.time(),
                  "timestamp": "t", "interval": 5}}


def test_influxdb_keeps_its_number():
    pytest.importorskip("influxdb_client")
    from multibus.outputs.influxdb_publisher import build_point
    now = build_point(_reg(), decode_hhmm(555), 1.0).to_line_protocol()
    assert now == build_point(_reg(format=None), 555, 1.0).to_line_protocol()
    assert "tou_time_1=555" in now


def test_a_formula_and_a_rule_read_the_number():
    from multibus.core import expressions
    from multibus.devices.calc_engine import CalcEngine
    eng = CalcEngine.__new__(CalcEngine)
    eng._store_for = lambda dev: _store() if dev == "inv" else None
    assert expressions.evaluate("tou_time_1 + 1", eng.resolver(_store())) == 556
    assert expressions.evaluate("inv.tou_time_1 > 500", eng.resolver({}))


def test_a_save_that_reads_it_is_not_refused_as_text():
    from multibus.devices.text_inputs import text_fields
    cfg = SimpleNamespace(get_device=lambda i: SimpleNamespace(id=i, connection=None), load_calculated=lambda i: [],
                          unit_registers=lambda d, shared=False: [_reg(), _reg(name="mode", format=None, enum={0: "Off"})])
    assert text_fields(cfg, "inv") == {"mode"}


def test_a_virtual_meter_and_a_threshold_get_the_number():
    from multibus.outputs.alerting.threshold_engine import _num
    from multibus.outputs.virtual_meter_manager import make_provider
    assert make_provider(_store())("tou_time_1")[0] == 555
    assert _num(decode_hhmm(555)) == 555


# ── Home Assistant ───────────────────────────────────────────────────────────

def test_home_assistant_gets_a_text_not_a_number():
    from multibus.outputs.mqtt_publisher import MQTTPublisher, apply_ha_typing
    cfg = {}
    apply_ha_typing(cfg, _reg())
    assert "state_class" not in cfg
    pub = SimpleNamespace(_command_map={}, client=None)
    cfg = {}
    assert MQTTPublisher._write_entity_config(pub, cfg, _reg(), SimpleNamespace(write_min=0, write_max=2359), "t/set", "inv") == "text"
    assert "min" not in cfg and cfg["command_topic"] == "t/set"


# ── commands and raw writes ──────────────────────────────────────────────────

def test_a_command_takes_the_time_and_verifies_it():
    from multibus.control.commands import _check, parse_command_def, parse_payload, normalize_params
    cmd = parse_command_def("set", {"params": {"value": {"min": 0, "max": 2359, "format": "hhmm", "required": True}},
                                    "writes": [{"register": "tou_time_1", "value": "${value}"}]})
    assert normalize_params(cmd, parse_payload(cmd, "05:55")) == {"value": 555}
    assert normalize_params(cmd, {"value": 555}) == {"value": 555}
    with pytest.raises(ValueError):
        normalize_params(cmd, {"value": "25:00"})
    got = decode_hhmm(555)
    assert _check({"read": "t", "expect": "${v}"}, got, {"v": 555}, _reg()) is None
    assert _check({"read": "t", "expect": "${v}"}, got, {"v": 600}, _reg())
    assert _check({"read": "t", "in": [100, 555]}, got, {}, _reg()) is None
    assert _check({"read": "t", "min": 500, "max": 600}, got, {}, _reg()) is None


@pytest.mark.parametrize("sent,status", [("05:55", 200), (555, 200), ("24:00", 422), ("25:61", 422)])
def test_a_raw_write_takes_both(tmp_path, monkeypatch, sent, status):
    from tests.commands import test_write_envelope as we
    monkeypatch.setattr(we, "_wr_tpl", lambda: {"device_template": {
        "schema_version": 1, "id": "wr_test", "name": "WR", "protocol": {}, "registers": [dict(ROW)]}})
    client, fake = we._envelope_app(tmp_path)
    r = client.post("/api/devices/ctrl/write", json={"address": 250, "value": sent})
    assert r.status_code == status, r.text
    assert fake.reg == ({250: 555} if status == 200 else {})


# ── it survives every way in and out ─────────────────────────────────────────

def test_the_template_round_trip(tmp_path):
    assert validate_template(_tpl(), extras=True) == []
    reg = TemplateRegistry(builtin_dir=tmp_path / "b", user_dir=tmp_path / "u")
    reg.save_user(_tpl())
    row = TemplateRegistry(builtin_dir=tmp_path / "b", user_dir=tmp_path / "u").get("x_fmt").registers[0]
    assert row.format == "hhmm" and row.to_dict()["format"] == "hhmm"


@pytest.mark.parametrize("bad", [{"format": "hms"}, {"enum": {"0": "Off"}}, {"scale": 10}, {"monotonic": True},
                                 {"data_type": "string:4"}, {"register_type": "coil"}])
def test_what_a_save_refuses(bad):
    assert any("format" in e for e in validate_template(_tpl(**bad), extras=True))


def test_a_device_gets_it_from_its_template():
    from multibus.catalog.template_refresh import REGISTER_KEYS, _apply_row
    from multibus.core.config.io_registers import RegisterIoMixin
    from multibus.devices.device_seed import seed_row
    t = parse_template(_tpl()).registers[0]
    assert seed_row(t)["format"] == "hhmm"
    old = {k: v for k, v in seed_row(t).items() if k != "format"}
    _apply_row(old, t, REGISTER_KEYS)
    assert old["format"] == "hhmm"
    assert RegisterIoMixin._parse_selected_payload({"registers": [old]})[0].format == "hhmm"


def test_csv_and_yaml_import_carry_it():
    from multibus.catalog.csv_import import parse_csv
    from multibus.catalog.yaml_import import parse_yaml
    row = parse_csv("address,name,type,format\n250,tou_time_1,uint16,hhmm\n251,b,int16,\n")["registers"]
    assert (row[0]["data_type"], row[0]["format"]) == ("uint16", "hhmm")
    assert row[1]["data_type"] == "int16" and "format" not in row[1]
    assert parse_csv("address,name,format\n1,a,uint32\n")["registers"][0]["data_type"] == "uint32"
    got = parse_yaml("registers:\n- {address: 250, name: t, type: uint16, format: hhmm}\n- {address: 1, name: a, format: uint32}\n")
    assert got["registers"][0]["format"] == "hhmm" and got["registers"][0]["data_type"] == "uint16"
    assert got["registers"][1]["data_type"] == "uint32" and "format" not in got["registers"][1]


def test_the_deye_slot_times_have_it():
    regs = {r.name: r for r in TemplateRegistry().get("deye_hybrid_1p").registers}
    assert {regs[f"tou_time_{i}"].format for i in range(1, 7)} == {"hhmm"}


# ── what the review of 3.120.0 found (HHMM-1..5) ─────────────────────────────

SLOT = {"name": "tou_time_1", "address": 250, "label": "T", "unit": "", "data_type": "uint16", "poll_group": "settings"}


def test_a_command_leaves_its_read_back_time_in_the_store(tmp_path):
    """HHMM-1: the verified value is a time already; formatted again it was no value at all."""
    from tests.commands import test_writing_source as ws
    drv = ws._Drv("a:502")
    app, web, _d = ws._app(tmp_path, [ws._src("a", "ta")], {"ta": ([dict(ROW)], ws._tpl_cmd(
        "tou_time_1", verify=[{"read": "tou_time_1", "expect": "${value}"}], readback_group="settings"))},
        {"a": drv}, commands=["set"])
    store = app.state.registry.store_for("ctrl")
    store.update(_store(100))
    r = web.post("/api/devices/ctrl/commands/set", json={"value": 555})
    assert r.status_code == 200 and r.json()["status"] == "success", r.text
    assert store[250]["value"] == "05:55" and numeric_value(store[250]["value"]) == 555
    assert drv.swept == ["settings"]                    # and its group is read again at once
    assert web.post("/api/devices/ctrl/write", json={"address": 250, "value": "06:00"}).status_code in (403, 422)


def test_a_time_outside_its_valid_range_is_missing():
    """HHMM-2: the range was checked for numbers only."""
    info = {}
    assert apply_corrections(65535, _reg(valid_max=2400), info=info) is None and info["stage"] == "implausible"
    assert apply_corrections(50, _reg(valid_min=100)) is None
    assert apply_corrections(2400, _reg(valid_min=0, valid_max=2400)) == "24:00"
    assert apply_corrections(7, _reg(format=None, enum={7: "On"}, valid_max=5)) == "On"      # a code has no range


@pytest.mark.parametrize("mine", [{"scale": 100}, {"offset": 5}, {"scale_from": "sf"}, {"monotonic": True}])
def test_a_refresh_keeps_a_conversion_the_format_would_silence(tmp_path, mine):
    """HHMM-3: 555 read as 5.55 became 555 for formulas and history, and nobody was asked."""
    from multibus.catalog.template_refresh import plan_file, refresh_file
    tpl, p = parse_template(_tpl()), tmp_path / "selected_registers.json"
    p.write_text(json.dumps({"registers": [{**SLOT, **mine}]}))
    plan = plan_file(p, tpl)
    assert "format" not in {c["key"] for c in plan["changes"]}
    refresh_file(p, tpl)
    row = json.loads(p.read_text())["registers"][0]
    assert "format" not in row and {k: row[k] for k in mine} == mine
    if "monotonic" in mine:                             # a choice, not a reading: the format waits for it
        assert plan["reading"] == []
        return
    # read as the template reads it, asked for: the format comes with it, and the plan had said so
    said = [(c["key"], c["after"]) for c in plan["reading"]]
    assert ("format", "hhmm") in said and len(said) == 2
    refresh_file(p, tpl, read=["tou_time_1"])
    row = json.loads(p.read_text())["registers"][0]
    assert row["format"] == "hhmm" and apply_corrections(555, _reg(**{k: row[k] for k in mine})) == "05:55"
    assert plan_file(p, tpl)["reading"] == plan_file(p, tpl)["changes"] == []


def test_a_refresh_still_gives_the_format_to_a_plain_row(tmp_path):
    from multibus.catalog.template_refresh import plan_file, refresh_file
    tpl, p = parse_template(_tpl()), tmp_path / "selected_registers.json"
    p.write_text(json.dumps({"registers": [{**SLOT, "scale": 1.0, "offset": 0.0, "enum": {"0": "Off"}}]}))
    assert "format" in {c["key"] for c in plan_file(p, tpl)["changes"]} and plan_file(p, tpl)["reading"] == []
    refresh_file(p, tpl)
    assert json.loads(p.read_text())["registers"][0]["format"] == "hhmm"


# ── the number goes to the browser beside the text (HHMM-5) ──────────────────

def _live_app(tmp_path, value):
    from tests.endpoints.test_fleet_api import make_app
    cfg, app, web = make_app(tmp_path, thresholds={"enabled": True, "warningHigh": 2000})
    app.state.current_values[19000] = {"name": "voltage_l1_n", "label": "L1", "unit": "", "value": value, "ts": time.time(),
                                       "mono": time.monotonic(), "timestamp": "t", "interval": 5}
    return cfg, app, web


def test_the_dashboard_gets_the_number_of_a_time_and_its_limit_counts(tmp_path):
    _c, _a, web = _live_app(tmp_path, decode_hhmm(2215))
    row = web.get("/api/fleet").json()["devices"][0]
    assert row["alarms"]["warning"] == 1                # "22:15" was no number: no limit was ever judged
    assert (row["alarms"]["active"][0]["value"], row["alarms"]["active"][0]["num"]) == ("22:15", 2215)
    assert (row["hero"][0]["value"], row["hero"][0]["num"]) == ("22:15", 2215)
    assert web.get("/api/values").json()["values"]["19000"]["num"] == 2215
    assert web.get("/api/values/19000").json()["num"] == 2215
    with web.websocket_connect("/ws") as ws:
        got = ws.receive_json()
        assert (got["values"]["19000"]["value"], got["values"]["19000"]["num"]) == ("22:15", 2215)


def test_a_plain_number_has_no_second_one(tmp_path):
    _c, app, web = _live_app(tmp_path, 230.5)
    assert "num" not in web.get("/api/values").json()["values"]["19000"]
    assert "num" not in web.get("/api/values/19000").json()
    assert "num" not in web.get("/api/fleet").json()["devices"][0]["hero"][0]
    assert "num" not in app.state.current_values[19000]


def test_a_live_update_carries_the_number(tmp_path):
    from multibus.api import create_api
    from tests.endpoints.test_fleet_api import TestClient, make_app
    cfg, _a, _w = make_app(tmp_path)
    poller = SimpleNamespace(publish_callback=None, connected=True, registers=[], get_stats=lambda: {"connected": True},
                             disconnect=lambda: None, connect=lambda: True, start_polling=lambda: None)
    app, _ = create_api(cfg, poller, None, None, devices=[(d, poller) for d in cfg.devices])
    with TestClient(app) as web, web.websocket_connect("/ws") as ws:
        ws.receive_json()
        poller.publish_callback("settings", {250: {"value": decode_hhmm(555), "register": _reg(), "ts": 1.0, "mono": 1.0},
                                             251: {"value": 7, "register": _reg(name="n", format=None), "ts": 1.0, "mono": 1.0}})
        msg = ws.receive_json()
        while msg.get("type") != "data":
            msg = ws.receive_json()
        assert (msg["values"]["250"]["value"], msg["values"]["250"]["num"]) == ("05:55", 555)
        assert "num" not in msg["values"]["251"]
