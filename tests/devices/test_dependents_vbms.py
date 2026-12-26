# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A Virtual BMS counts as a user of its packs (live audit A, M2): armed, an
inverter charges by them — a delete is refused; not armed, it is said."""
from types import SimpleNamespace

from tests.devices.test_dependents import EM, _blocking, _plant, needs_tc


def _bank(cfg, app, *, armed, **more):
    cfg.virtual_bms = [{"id": "bank", "name": "Bank", "packs": ["em-hall"], **more}]
    inst = SimpleNamespace(armed=armed, running=armed, field_map={"soc": "battery_soc"}, packs=["em-hall"])
    app.state.vbms_manager = SimpleNamespace(instances={"bank": inst}, reconcile=lambda *_a, **_k: None)


@needs_tc
def test_an_armed_virtual_bms_holds_back_the_delete_of_its_pack(tmp_path):
    cfg, app, client = _plant(tmp_path, rule=False)
    assert client.post("/api/devices", json=EM).status_code == 200
    _bank(cfg, app, armed=True)
    assert _blocking(client.delete("/api/devices/em-hall")) == [("virtual_bms", "bank", "packs")]
    assert cfg.get_raw_device("em-hall") is not None
    d = client.get("/api/devices/em-hall/dependents").json()
    assert d["blocking"][0]["ref"]["type"] == "virtual_bms" and d["warnings"] == []
    assert client.get("/api/dependents").json()["counts"]["em-hall"] == 1


@needs_tc
def test_one_that_is_not_armed_is_said_and_holds_back_nothing(tmp_path):
    cfg, app, client = _plant(tmp_path, rule=False)
    assert client.post("/api/devices", json=EM).status_code == 200
    _bank(cfg, app, armed=False)
    d = client.delete("/api/devices/em-hall?dry_run=true")
    assert d.status_code == 200, d.text
    w = d.json()["dependents"]["warnings"]
    assert [(x["type"], x["id"], x["where"]) for x in w] == [("virtual_bms", "bank", "packs")]
    assert client.delete("/api/devices/em-hall").status_code == 200


@needs_tc
def test_the_inverter_it_compares_with_is_a_warning_even_when_armed(tmp_path):
    cfg, app, client = _plant(tmp_path, rule=False)
    _bank(cfg, app, armed=True, inverter="pv-u1")
    cfg.virtual_bms[0]["packs"] = []
    d = client.get("/api/endpoints/pv/dependents").json()
    assert d["blocking"] == [] and [x["where"] for x in d["warnings"]] == ["inverter"]
