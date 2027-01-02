# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the second live audit found (2026-12), where a test without a browser
can hold it: the server's part, and the shape of the page's."""
import csv
import io
from pathlib import Path
from types import SimpleNamespace

from multibus.core import clock
from multibus.core.identity import pattern_error
from tests.devices.test_devices_api import make_app, needs_tc

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "ui" / "js"


def _js(name):
    return (JS / name).read_text(encoding="utf-8")


def test_an_unknown_placeholder_is_no_default_pattern():
    assert "{nope}" in pattern_error("qa/{nope}", "gw")                    # L23
    assert pattern_error("qa/{device", "gw") and pattern_error("qa/device}", "gw")
    for ok in ("mbg/devices/{device}", "a/{device_id}", "mbg/{gateway}/devices/{device}", "plain"):
        assert pattern_error(ok, "gw") is None, ok


@needs_tc
def test_the_default_topic_with_an_unknown_placeholder_is_refused(tmp_path):
    cfg, client = make_app(tmp_path)
    was = cfg.mqtt.default_topic_pattern
    r = client.post("/api/config/mqtt", json={"default_topic_pattern": "qa/{nope}"})
    assert r.status_code == 422 and "{nope}" in r.json()["detail"]["fields"]["default_topic_pattern"]
    assert cfg.mqtt.default_topic_pattern == was


@needs_tc
def test_a_device_on_an_address_already_read_is_said(tmp_path):
    _cfg, client = make_app(tmp_path)                                      # L12
    body = {"id": "one", "name": "One", "template": "eastron_sdm630", "enabled": False,
            "connection": {"protocol": "tcp", "host": "192.0.2.77", "port": 502, "unit_id": 3}}
    assert "same_address" not in client.post("/api/devices?dry_run=true", json=body).json()
    assert client.post("/api/devices", json=body).status_code == 200
    two = client.post("/api/devices?dry_run=true", json={**body, "id": "two", "name": "Two"})
    assert two.status_code == 200 and two.json()["same_address"] == ["one"]
    other = {**body, "id": "two", "connection": {**body["connection"], "unit_id": 4}}
    assert "same_address" not in client.post("/api/devices?dry_run=true", json=other).json()


@needs_tc
def test_the_audit_csv_is_in_the_gateways_own_time(tmp_path):
    _cfg, client = make_app(tmp_path)                                      # L28
    client.app.state.audit_log = getattr(client.app.state, "audit_log", None)
    assert client.post("/api/config/general", json={"timezone": "Asia/Tokyo"}).status_code == 200
    try:
        rows = list(csv.DictReader(io.StringIO(client.get("/api/audit/export.csv?stream=all").text)))
        assert rows and all(r["time"].endswith("+09:00") for r in rows), rows[:2]
    finally:
        clock.set_timezone("")


def test_a_virtual_meter_says_the_units_of_what_it_serves():
    from multibus.outputs.virtual_meter_manager import VirtualMeterManager  # L18
    m = VirtualMeterManager.__new__(VirtualMeterManager)
    own = {1: {"name": "voltage", "unit": "V"}, 2: {"name": "a.b", "unit": "A"}}
    m.current_values, m.device_values, m.primary_device_id = {1: {"name": "power", "unit": "W"}}, {"em": own}, "main"
    m._store_for = lambda inst: own
    inst = SimpleNamespace()
    assert [m._unit_of(inst, n) for n in ("voltage", "em.voltage", "main.power", "a.b", "gone")] == ["V", "V", "W", "A", ""]


def test_the_page_says_it():
    s = _js("app-settings.js")
    assert "mode === 'listen_only' && !await this.confirmAction" in s                 # L26
    assert "if (!dr.ok) throw new Error(this._respError(dr, dd));" in s               # L29: before the questions
    assert "if (await this._askRestart(data" in s and "snap.downloadSecrets" in s          # L30
    assert "this._cfgServiceUp(section)" in s                                         # L23
    html = (ROOT / "ui/templates/index.html").read_text(encoding="utf-8")
    at = html.index('id="backupSecrets"')
    assert "data-admin" in html[html.rindex("<label", 0, at):at]                      # L31
    assert "POST /api" not in _py("multibus/control/raw_writes.py").split("def _conflict_text")[1][:700]   # L32


def _py(name):
    return (ROOT / name).read_text(encoding="utf-8")
