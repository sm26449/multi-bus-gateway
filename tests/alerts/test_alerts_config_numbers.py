# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Settings saves store what was sent, or refuse it (CX-UI-01, CX-UI-03; ADR-0064).

Zero is a value, null keeps the stored one, a wrong type is a 422 that names the
field and changes nothing — never a default put in its place.
"""
import json

import pytest

MASK = "••••••"
STORED = {"enabled": True, "min_interval_s": 120.0, "latency_ms": 700.0, "buffer_points": 50,
          "webhook_url": "http://hook.lan/x", "webhook_headers": {"X-Key": "topsecret"}}


@pytest.fixture
def gw(tmp_path):
    tc = pytest.importorskip("fastapi.testclient")
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    cfg.alerts = json.loads(json.dumps(STORED))
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    return cfg, tc.TestClient(app, raise_server_exceptions=False)


def test_zero_is_stored_as_zero(gw):
    cfg, client = gw
    assert client.post("/api/config/alerts", json={"buffer_points": 0}).status_code == 200
    assert cfg.alerts["buffer_points"] == 0
    assert client.get("/api/config/alerts").json()["buffer_points"] == 0


@pytest.mark.parametrize("field", ["min_interval_s", "latency_ms", "buffer_points"])
def test_null_keeps_the_stored_number(gw, field):
    cfg, client = gw
    assert client.post("/api/config/alerts", json={field: None}).status_code == 200
    assert cfg.alerts[field] == STORED[field]


@pytest.mark.parametrize("field,bad", [
    ("min_interval_s", 0), ("min_interval_s", -1), ("min_interval_s", "abc"), ("min_interval_s", True), ("min_interval_s", ""),
    ("latency_ms", 0), ("latency_ms", -5), ("latency_ms", [1]),
    ("buffer_points", -1), ("buffer_points", 1.5), ("buffer_points", "x"),
])
def test_a_wrong_number_is_refused_by_name_and_changes_nothing(gw, field, bad):
    cfg, client = gw
    r = client.post("/api/config/alerts", json={field: bad, "enabled": False})
    assert r.status_code == 422, r.text
    assert field in r.json()["detail"]["errors"][0]
    assert cfg.alerts == STORED


@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity"])
def test_a_number_that_is_not_finite_is_refused(gw, text):
    cfg, client = gw
    r = client.post("/api/config/alerts", content='{"min_interval_s": %s}' % text,
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert cfg.alerts == STORED


@pytest.mark.parametrize("block", ['{"bridge": {"silent_s": NaN}}', '{"vmeter": {"%s": NaN}}'])
def test_a_limit_that_is_not_a_number_is_refused(gw, block):
    from multibus.outputs.alerting.vmeter_alerts import THRESHOLD_KEYS
    cfg, client = gw
    r = client.post("/api/config/alerts", content=block.replace("%s", THRESHOLD_KEYS[0]),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert cfg.alerts == STORED


@pytest.mark.parametrize("bad", [["X-Key"], "X-Key: a", 5])
def test_headers_that_are_not_an_object_never_clear_the_stored_ones(gw, bad):
    cfg, client = gw
    r = client.post("/api/config/alerts", json={"webhook_headers": bad})
    assert r.status_code == 422, r.text
    assert cfg.alerts == STORED


def test_a_mask_under_a_new_header_name_is_not_stored_as_the_secret(gw):
    cfg, client = gw
    r = client.post("/api/config/alerts", json={"webhook_headers": {"X-Renamed": MASK}})
    assert r.status_code == 422 and "X-Renamed" in r.json()["detail"]["errors"][0]
    assert cfg.alerts == STORED


def test_the_masked_headers_round_trip_and_an_empty_object_clears(gw):
    cfg, client = gw
    assert client.post("/api/config/alerts", json={"webhook_headers": {"X-Key": MASK}}).status_code == 200
    assert cfg.alerts["webhook_headers"] == {"X-Key": "topsecret"}
    assert client.post("/api/config/alerts", json={"webhook_headers": {}}).status_code == 200
    assert cfg.alerts["webhook_headers"] == {}


def test_influx_write_interval_zero_is_kept_and_negative_refused(gw):
    cfg, client = gw
    assert client.post("/api/config/influxdb", json={"write_interval": 0}).status_code == 200
    assert client.get("/api/config/influxdb").json()["write_interval"] == 0
    assert client.post("/api/config/influxdb", json={"write_interval": -1}).status_code == 422
    assert cfg.influxdb.write_interval == 0


def test_null_headers_keep_the_stored_ones(gw):
    cfg, client = gw
    assert client.post("/api/config/alerts", json={"webhook_headers": None}).status_code == 200
    assert cfg.alerts["webhook_headers"] == {"X-Key": "topsecret"}


@pytest.mark.parametrize("path,body,look", [
    ("/api/config/alerts", {"enabled": False}, lambda c: c.alerts["enabled"]),
    ("/api/config/general", {"timezone": "Asia/Tokyo"}, lambda c: c.ui.timezone),
])
def test_a_save_that_fails_leaves_memory_as_it_was(gw, monkeypatch, path, body, look):
    cfg, client = gw
    before = look(cfg)

    def full():
        raise OSError("no space left on device")
    monkeypatch.setattr(cfg, "save_yaml_config", full)
    assert client.post(path, json=body).status_code >= 500
    assert look(cfg) == before


@pytest.mark.parametrize("path,key", [("/api/config/alerts", "webhook_url"), ("/api/config/influxdb", "url")])
def test_an_address_edited_from_its_redacted_form_never_loses_its_credentials(gw, path, key):
    cfg, client = gw
    stored = {"q": "http://hook.lan/x?token=s3cret", "u": "http://bob:pw@hook.lan/x"}

    def put(v):
        if key == "url":
            cfg.influxdb.url = v
        else:
            cfg.alerts["webhook_url"] = v

    def now():
        return cfg.influxdb.url if key == "url" else cfg.alerts["webhook_url"]
    put(stored["q"])
    shown = client.get(path).json()[key]
    assert "s3cret" not in shown
    assert client.post(path, json={key: shown}).status_code == 200 and now() == stored["q"]
    assert client.post(path, json={key: shown.replace("/x", "/y")}).status_code == 422 and now() == stored["q"]
    put(stored["u"])
    assert client.post(path, json={key: "http://hook.lan/y"}).status_code == 422 and now() == stored["u"]
    assert client.post(path, json={key: "http://other.lan/y"}).status_code == 200 and now() == "http://other.lan/y"


def test_with_an_api_key_the_page_still_cannot_drop_what_it_was_not_shown(tmp_path, monkeypatch):
    """Code review 1: the page's reads carry no key (so the address is redacted),
    its writes do — the write alone proves nothing about what was seen."""
    tc = pytest.importorskip("fastapi.testclient")
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    monkeypatch.setenv("API_KEY", "k3y")
    cfg = write_config(tmp_path)
    cfg.alerts = {**STORED, "webhook_url": "http://bob:pw@hook.lan/x"}
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    client = tc.TestClient(app, raise_server_exceptions=False)
    assert "pw" not in client.get("/api/config/alerts").json()["webhook_url"]
    assert client.post("/api/config/alerts", json={"webhook_url": "http://hook.lan/y"}).status_code == 401
    r = client.post("/api/config/alerts", json={"webhook_url": "http://hook.lan/y"}, headers={"X-API-Key": "k3y"})
    assert r.status_code == 422 and cfg.alerts["webhook_url"] == "http://bob:pw@hook.lan/x"


@pytest.mark.parametrize("bad", ["on", [1]])
def test_a_klopot_block_that_is_no_object_is_refused(gw, bad):
    cfg, client = gw
    assert client.post("/api/config/alerts", json={"alertd": bad}).status_code == 422
    assert cfg.alerts == STORED
