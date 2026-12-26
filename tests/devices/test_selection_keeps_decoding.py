# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""A saved selection never changes how a value is read by leaving something out (AUD-UI-2, H-4)."""
import json

from tests.config.test_measurements_save import _app, _device
from tests.devices.test_devices_api import needs_tc

URL = "/api/registers/selected?device=hp"


def _sent(row):
    """What the page sends for a row ticked in All available: no decoding at all."""
    return {"address": row["address"], "name": row["name"], "label": row.get("label", ""), "unit": row.get("unit", ""),
            "poll_group": "normal"}


def _template(name):
    from pathlib import Path
    import multibus
    d = json.loads((Path(multibus.__file__).parent / "device_templates" / f"{name}.json").read_text())
    return {r["name"]: r for r in d.get("device_template", d)["registers"]}


def _save(client, f, rows):
    r = client.post(URL, json=rows)
    assert r.status_code == 200, r.text
    return {x["name"]: x for x in json.loads(f.read_text())["registers"]}


@needs_tc
def test_a_ticked_row_stores_the_scale_factor_of_the_map(tmp_path):
    cfg, _pub, client = _app(tmp_path)
    f = _device(cfg, client, tmp_path, "fronius_sunspec_inverter")
    t = _template("fronius_sunspec_inverter")["current_l1"]
    row = _save(client, f, [_sent(t)])["current_l1"]
    assert row["scale_from"] == "a_sf" and row["data_type"] == "uint16" and row["nan"] is True


@needs_tc
def test_a_ticked_row_stores_the_offset_of_the_map(tmp_path):
    cfg, _pub, client = _app(tmp_path)
    f = _device(cfg, client, tmp_path, "deye_hybrid_1p")
    t = _template("deye_hybrid_1p")["temperature_heatsink"]
    row = _save(client, f, [_sent(t)])["temperature_heatsink"]
    assert (row["scale"], row["offset"]) == (10, -100)


@needs_tc
def test_a_save_that_omits_the_scale_keeps_the_stored_one(tmp_path):
    cfg, _pub, client = _app(tmp_path)
    f = _device(cfg, client, tmp_path)
    stored = {"address": 7, "name": "tank", "label": "Tank", "unit": "°C", "data_type": "int16",
              "register_type": "input", "poll_group": "normal", "scale": 10, "offset": -100,
              "device_class": "temperature", "mqtt": {"enabled": True, "topic": ""},
              "influxdb": {"enabled": True, "measurement": "", "tags": {}}, "ui": {}}
    f.write_text(json.dumps({"version": "1.0", "registers": [stored], "poll_groups": {}}))
    sent = {**_sent(stored), "label": "Tank, top"}
    row = _save(client, f, [sent])["tank"]
    assert row["label"] == "Tank, top"
    assert {k: row.get(k) for k in ("data_type", "register_type", "scale", "offset", "device_class")} == {
        "data_type": "int16", "register_type": "input", "scale": 10, "offset": -100, "device_class": "temperature"}
    # what is sent is what is stored: a scale of 1 is an answer, not an omission
    assert _save(client, f, [{**sent, "scale": 1}])["tank"].get("scale", 1) == 1


@needs_tc
def test_reading_the_selection_and_saving_it_changes_nothing(tmp_path):
    cfg, _pub, client = _app(tmp_path)
    f = _device(cfg, client, tmp_path)
    client.post(URL, json=client.get(URL).json()["registers"])
    once = json.loads(f.read_text())["registers"]
    client.post(URL, json=client.get(URL).json()["registers"])
    assert json.loads(f.read_text())["registers"] == once
    assert [r.get("scale") for r in once][0] == 10


@needs_tc
def test_a_tick_beside_an_untick_of_the_same_word_takes_its_own_bits(tmp_path):
    """A custom field unticked and the map's field at the same address ticked, in one save: the
    map's field took the mask and the scale of the custom one."""
    cfg, _pub, client = _app(tmp_path)
    of_map = {"address": 5, "name": "field_b", "data_type": "uint16", "register_type": "holding",
              "mask": 240, "shift": 4, "scale": 10}
    r = client.post("/api/device-templates", json={"device_template": {
        "schema_version": 1, "id": "one-word", "name": "One word", "registers": [of_map]}})
    assert r.status_code in (200, 201), r.text
    f = _device(cfg, client, tmp_path, "one-word")
    own = {"address": 5, "name": "field_a", "label": "A", "unit": "", "data_type": "uint16", "register_type": "holding",
           "poll_group": "normal", "mask": 15, "shift": 0, "scale": 2, "mqtt": {"enabled": True, "topic": ""},
           "influxdb": {"enabled": True, "measurement": "", "tags": {}}, "ui": {}}
    f.write_text(json.dumps({"version": "1.0", "registers": [own], "poll_groups": {}}))
    b = _save(client, f, [_sent(of_map)])["field_b"]
    assert (b["mask"], b["shift"], b["scale"]) == (240, 4, 10)
