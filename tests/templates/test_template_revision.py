# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Two editors of one device template (live audit A, M3)."""
import copy

from tests.devices.test_devices_api import make_app, needs_tc

TPL = {"device_template": {
    "schema_version": 1, "id": "rev-tpl", "name": "Rev", "vendor": "T", "model": "R", "version": "1.0.0",
    "protocol": {"transports": ["tcp"], "default_unit_id": 1, "functions": [3], "byte_order": "big",
                 "max_registers_per_read": 60},
    "poll_groups": {"normal": {"interval": 5}}, "categories": {"basic": {"label": "Basic", "order": 1}},
    "registers": [{"address": 0, "name": "voltage", "label": "Voltage", "unit": "V", "data_type": "float",
                   "access": "RD", "category": "basic", "poll_group": "normal"}]}}


def _named(name):
    t = copy.deepcopy(TPL)
    t["device_template"]["name"] = name
    return t


@needs_tc
def test_a_stale_template_save_is_refused(tmp_path):
    _cfg, client = make_app(tmp_path)
    r = client.post("/api/device-templates", json=TPL)
    assert r.status_code == 200, r.text
    tag = client.get("/api/device-templates/rev-tpl").headers["ETag"]
    assert r.headers["ETag"] == tag
    one = client.post("/api/device-templates", json=_named("one"), headers={"If-Match": tag})
    assert one.status_code == 200, one.text
    two = client.post("/api/device-templates", json=_named("two"), headers={"If-Match": tag})
    assert two.status_code == 412
    d = two.json()["detail"]
    assert d["current"]["device_template"]["name"] == "one" and d["etag"] == one.headers["ETag"]
    assert client.get("/api/device-templates/rev-tpl").json()["device_template"]["name"] == "one"
    assert client.delete("/api/device-templates/rev-tpl", headers={"If-Match": tag}).status_code == 412
    assert client.delete("/api/device-templates/rev-tpl").status_code == 200
    # deleted meanwhile: the save does not bring it back unsaid
    assert client.post("/api/device-templates", json=_named("two"), headers={"If-Match": d["etag"]}).status_code == 412


@needs_tc
def test_what_is_inside_every_template_can_be_searched(tmp_path):
    _cfg, client = make_app(tmp_path)
    assert client.post("/api/device-templates", json=TPL).status_code == 200
    got = client.get("/api/device-templates-contents").json()["contents"]
    assert got["rev-tpl"] == [["voltage", "Voltage", 0]]
    assert set(got) == {t["id"] for t in client.get("/api/device-templates").json()["templates"]}
    gx = got["victron_gx_mqtt"]
    assert any(isinstance(where, str) and where for _n, _l, where in gx)       # a topic, not a made-up address
    dvm = client.get("/api/device-templates/samsung_dvm_s").json()["device_template"] if "samsung_dvm_s" in got else None
    if dvm:
        assert set(dvm["commands"]) <= {row[0] for row in got["samsung_dvm_s"]}
