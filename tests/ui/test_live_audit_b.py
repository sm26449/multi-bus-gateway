# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""What the live audit of the interface found (2026-12), where a test without a
browser can hold it; the rest is tools/e2e/live_audit_e2e.mjs."""
import json
from pathlib import Path
from types import SimpleNamespace

from multibus.catalog.csv_import import parse_csv

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "ui" / "js"


def _js(name):
    return (JS / name).read_text(encoding="utf-8")


def test_a_question_about_a_connection_is_in_plain_words():
    """M4: the server's sentence names an API field; the page has its own, and one button."""
    src = _js("app-preview.js")
    assert "_pvAskText(det)" in src and "ConfirmOpen\">" in src
    assert 'type="checkbox" id="${px}ConfirmOpen"' not in src
    assert "this._pvAskText(det)" in _js("app-bridges.js")
    for lang in ("en", "ro"):
        d = json.loads((ROOT / "ui/languages" / f"{lang}.json").read_text(encoding="utf-8"))
        for k in ("pv.ask.network", "pv.ask.serial", "pv.ref.readAnyway", "pv.openedAnyway"):
            assert "confirm_open" not in d[k]


def test_a_refused_command_says_why_on_its_card():
    src = _js("app-devices.js")                                          # M8
    assert "c.last.status !== 'success'" in src and "${this._esc(c.last.reason)}" in src


def test_a_calculated_change_does_not_mark_the_selection():
    """M7: Save wrote the whole selection for a formula, and failed where the first device is no primary."""
    src = _js("app-calculated.js")
    assert "this._regStage()" not in src and src.count("this._regStage({ selection: false })") == 2


def test_every_quality_of_a_preview_has_a_word():
    assert "not_asked: t('pv.q.not_asked'" in _js("app-preview.js")      # L1


def test_a_vendor_table_with_a_parameter_column_imports():
    r = parse_csv("Address,Parameter,Unit,Type\n0,Phase 1 voltage,V,float\n6,Phase 1 current,A,float\n")
    assert not r["errors"], r["errors"]                                  # L10
    assert [x["name"] for x in r["registers"]] == ["phase_1_voltage", "phase_1_current"]
    assert r["registers"][0]["label"] == "Phase 1 voltage"
    assert any("Parameter" in w for w in r["warnings"])


def test_a_broker_that_refuses_is_said():
    from multibus.outputs.mqtt_publisher import MQTTPublisher            # L11
    p = MQTTPublisher.__new__(MQTTPublisher)
    p.config = SimpleNamespace(broker="127.0.0.1", port=1)
    p.connected = False

    def refuse(*_a, **_k):
        raise ConnectionRefusedError(111, "Connection refused")
    p.client = SimpleNamespace(connect=refuse)
    p._configured_broker = lambda: ("127.0.0.1", 1)
    assert p._try_connect() is False
    assert "refused" in p.last_error


def test_the_sign_in_page_gets_its_words_and_nothing_else(tmp_path):
    """L1 (second audit): the login page asked for its language before the login, and got a 401."""
    import yaml
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from multibus.core.config import Config
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"modbus": {"host": "127.0.0.1", "port": 1}}))
    cfg = Config(str(path))
    cfg.ui.auth_enabled = True
    cfg.ui.auth_username = "admin"
    cfg.ui.auth_password = "secret"
    app, _ = create_api(cfg, None, None, None)
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/languages").status_code == 200
    assert client.get("/api/languages/ro").json()["login.firstStart"]
    for path in ("/api/devices", "/api/config", "/api/registers", "/api/languages_x"):
        assert client.get(path).status_code == 401, path


def test_hidden_is_hidden_and_the_phone_menu_does_not_rely_on_it():
    """M8: a class's display won over the hidden attribute."""
    css = (ROOT / "ui/css/base.css").read_text(encoding="utf-8")
    assert '[hidden]:not([hidden="until-found"]) { display: none !important; }' in css
    html = (ROOT / "ui/templates/index.html").read_text(encoding="utf-8")
    button = html[html.index('id="navDisclosure"'):]
    assert " hidden" not in button[:button.index(">")]


def test_shipped_templates_speak_english():
    """L34: the template of the first device had four labels in Romanian."""
    for f in (ROOT / "multibus/device_templates").glob("*.json"):
        text = f.read_text(encoding="utf-8")
        assert "Tensiune" not in text and '"THD Curent"' not in text, f.name
