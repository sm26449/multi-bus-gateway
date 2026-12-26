# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""The security findings of the final audit (AUD-SEC-1..10): what each one let through."""
import io
import json
import threading
import zipfile
from types import SimpleNamespace

import pytest

from multibus import auth
from multibus.payload import number
from multibus.transports.serial.bus_claims import serial_path_error
from tests.devices.test_devices_api import make_app, needs_tc
from tests.security.test_operator_role import _build_clients


@pytest.fixture
def clients(tmp_path):
    return _build_clients(tmp_path)


# ── AUD-SEC-1: a serial path is a port of this machine ─────────────────────
@pytest.mark.parametrize("path,bad", [
    ("/dev/ttyUSB0", False), ("COM3", False), ("", False), (None, False),
    ("spy:///dev/ttyUSB0?file=/tmp/x", True), ("socket://10.0.0.1:4001", True), ("rfc2217://h:1", True)])
def test_a_serial_path_is_not_a_url(path, bad):
    assert bool(serial_path_error(path)) is bad


@needs_tc
def test_a_connection_test_does_not_open_a_serial_url(tmp_path):
    _cfg, c = make_app(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_text("whole")
    url = f"spy:///dev/null?file={victim}"
    r = c.post("/api/devices/test", json={"connection": {"protocol": "rtu", "serial_port": url, "baudrate": 9600}})
    assert r.status_code == 422 or r.json().get("ok") is False
    assert victim.read_text() == "whole"
    r = c.post("/api/devices", json={"id": "ser", "enabled": False,
                                     "connection": {"protocol": "rtu", "serial_port": url, "baudrate": 9600}})
    assert r.status_code == 422, r.text


# ── AUD-SEC-2: credentials in the alert settings ───────────────────────────
def _alerts(cfg):
    cfg.alerts = {"enabled": False, "webhook_url": "http://192.168.1.9/x",
                  "webhook_body": {"text": "{message}", "user": "sms-user", "pin": "s3cret-pin"}}


@needs_tc
def test_a_viewer_does_not_read_the_webhook_body(clients):
    _alerts(clients.cfg)
    assert "s3cret-pin" not in clients.viewer.get("/api/config/alerts").text
    assert clients.admin.get("/api/config/alerts").json()["webhook_body"]["pin"] == "s3cret-pin"


@needs_tc
def test_the_masked_body_sent_back_keeps_the_stored_one(clients):
    _alerts(clients.cfg)
    masked = clients.viewer.get("/api/config/alerts").json()["webhook_body"]
    r = clients.admin.post("/api/config/alerts", json={"webhook_body": masked})
    assert r.status_code == 200, r.text
    assert clients.cfg.alerts["webhook_body"]["pin"] == "s3cret-pin"
    # half of a mask is refused, never stored
    half = {**masked, "text": "new {message}"}
    assert clients.admin.post("/api/config/alerts", json={"webhook_body": half}).status_code == 422
    assert clients.cfg.alerts["webhook_body"]["pin"] == "s3cret-pin"


def _add_to_yaml(cfg, section):
    import yaml
    data = yaml.safe_load(cfg.config_path.read_text())
    data.update(section)
    cfg.config_path.write_text(yaml.safe_dump(data))


@needs_tc
def test_the_export_without_secrets_leaves_the_webhook_body_out(clients):
    _add_to_yaml(clients.cfg, {"alerts": {"enabled": False, "webhook_body": {"pin": "s3cret-pin"}}})
    r = clients.viewer.get("/api/config/export")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        text = z.read("config.yaml").decode()
    assert "alerts" in text and "s3cret-pin" not in text


def test_a_snapshot_diff_does_not_show_the_webhook_body():
    from multibus.lifecycle.snapshots import _diff_values
    for a, b in (({"alerts": {"webhook_body": {"pin": "old-pin"}}}, {"alerts": {"webhook_body": {"pin": "new-pin"}}}),
                 ({}, {"alerts": {"webhook_body": {"pin": "new-pin"}}}),
                 ({"alerts": {}}, {"alerts": {"webhook_body": {"pin": "new-pin"}}})):
        out = []
        _diff_values(a, b, "", out)
        assert out and "-pin" not in json.dumps(out)


# ── AUD-SEC-3, 4, 5: roles ─────────────────────────────────────────────────
@needs_tc
def test_fronius_discovery_is_for_who_may_commission(clients, monkeypatch):
    assert clients.viewer.get("/api/fronius/discover?host=127.0.0.1&port=9").status_code == 403
    assert clients.op.get("/api/fronius/discover?host=127.0.0.1&port=9").status_code != 403
    tok = clients.admin.post("/api/auth/service-tokens", json={"name": "ha1", "role": "ha"})
    assert tok.status_code == 200, tok.text
    from fastapi.testclient import TestClient
    ha = TestClient(clients.app, raise_server_exceptions=False)
    r = ha.get("/api/fronius/discover?host=127.0.0.1&port=9", headers={"Authorization": "Bearer " + tok.json()["token"]})
    assert r.status_code == 403


@needs_tc
def test_an_operator_tests_a_connection_but_does_not_edit_a_device_named_test(clients):
    assert clients.op.post("/api/devices/test", json={"connection": {}}).status_code != 403
    for m in ("put", "patch", "delete"):
        assert getattr(clients.op, m)("/api/devices/test").status_code == 403, m
    r = clients.admin.post("/api/devices", json={"id": "test", "enabled": False,
                                                 "connection": {"protocol": "tcp", "host": "192.168.1.9"}})
    assert r.status_code == 422, r.text


# ── AUD-SEC-6: the lockout counts before the slow check ────────────────────
def _state(**kw):
    ui = SimpleNamespace(auth_enabled=True, auth_username="boss", auth_password=auth.hash_password("pw"),
                         viewer_username="", viewer_password="", operator_username="", operator_password="",
                         lockout_threshold=3, lockout_minutes=5)
    for k, v in kw.items():
        setattr(ui, k, v)
    return auth.AuthState(ui)


def test_parallel_guesses_do_not_pass_the_limit():
    st = _state()
    n, hashed, refused = 12, [], []
    start, held = threading.Barrier(n), threading.Event()

    def slow(user, password):
        hashed.append(password)
        held.wait(5)                       # every guess is still being hashed
        return None
    st.authenticate = slow

    def guess(i):
        start.wait(5)
        try:
            st.login("192.0.2.7", "boss", f"g{i}")
        except PermissionError:
            refused.append(i)
            if len(refused) >= n - 3:
                held.set()
    ts = [threading.Thread(target=guess, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert len(hashed) == 3 and len(refused) == n - 3


def test_the_right_password_on_the_last_attempt_logs_in_and_clears_the_count():
    st = _state()
    for _ in range(2):
        assert st.login("192.0.2.7", "boss", "no") == (None, None)
    assert st.login("192.0.2.7", "boss", "pw")[1] == "admin"
    assert st.is_locked("192.0.2.7") is None
    assert st.login("192.0.2.7", "boss", "no") == (None, None)      # the streak began again


def test_an_ipv6_client_is_its_64():
    st = _state()
    for i in range(3):
        st.login(f"2001:db8:1:2::{i + 1}", "boss", "no")
    with pytest.raises(PermissionError):
        st.login("2001:db8:1:2:ffff::9", "boss", "pw")
    assert st.login("2001:db8:1:3::1", "boss", "pw")[1] == "admin"


# ── AUD-SEC-7: numbers ─────────────────────────────────────────────────────
@pytest.mark.parametrize("v", ["ten", "nan", "inf", float("inf"), True, [], {}, 0, 11, 2.5])
def test_number_refuses(v):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        number({"n": v}, "n", 5, low=1, high=10, whole=True)
    assert e.value.status_code == 422 and "n" in e.value.detail["fields"]


@pytest.mark.parametrize("v,want", [("7", 7), (7.0, 7), (None, 5), ("", 5), (1, 1), (10, 10)])
def test_number_takes(v, want):
    got = number({"n": v}, "n", 5, low=1, high=10, whole=True)
    assert got == want and isinstance(got, int)


@needs_tc
@pytest.mark.parametrize("path,body", [
    ("/api/diagnostics/probe", {"device": "umg512", "address": "1e999"}),
    ("/api/devices/test", {"connection": {"protocol": "tcp", "host": "192.168.1.9", "port": "x"}}),
    ("/api/query/register", {"address": "x", "data_type": "uint16"}),
])
def test_a_bad_number_is_an_answer_not_a_500(tmp_path, path, body):
    _cfg, c = make_app(tmp_path)
    assert 400 <= c.post(path, json=body).status_code < 500


@needs_tc
def test_an_infinite_number_is_an_answer_not_a_500(tmp_path):
    _cfg, c = make_app(tmp_path)
    H = {"Content-Type": "application/json"}
    for path, body in (("/api/diagnostics/probe", '{"device": "umg512", "address": 1e999}'),
                       ("/api/devices", '{"id": "d1", "enabled": false, "connection": '
                                        '{"protocol": "tcp", "host": "192.168.1.9", "port": 1e999}}')):
        r = c.post(path, content=body, headers=H)
        assert 400 <= r.status_code < 500, f"{path}: {r.status_code} {r.text}"


# ── AUD-SEC-8: a CA path says nothing about the files here ─────────────────
@needs_tc
def test_a_ca_file_test_does_not_tell_which_files_exist(tmp_path):
    _cfg, c = make_app(tmp_path)
    here = tmp_path / "not-a-cert"
    here.write_text("x")
    said = set()
    for ca in (str(here), str(tmp_path / "absent")):
        r = c.post("/api/devices/test", json={"connection": {
            "protocol": "mqtt", "broker": "127.0.0.1", "port": 9, "topic": "t", "tls": True, "tls_ca": ca}})
        said.add(json.dumps(r.json(), sort_keys=True))
    assert len(said) == 1 and "CA file cannot be used" in said.pop()


# ── the allowlist question of the page ─────────────────────────────────────
@needs_tc
def test_an_allowlist_dry_run_says_if_it_covers_you_and_stores_nothing(tmp_path):
    from fastapi.testclient import TestClient
    cfg, c = make_app(tmp_path)
    c = TestClient(c.app, raise_server_exceptions=False, client=("192.0.2.50", 1234))
    before = cfg.config_path.read_text()

    def ask(lst):
        r = c.post("/api/config/security", json={"allowlist": lst, "allow_writes": True, "dry_run": True})
        assert r.status_code == 200, r.text
        return r.json()
    assert ask(["198.51.100.0/24"]) == {"status": "dry_run", "your_ip": "192.0.2.50", "covers_you": False}
    assert ask(["192.0.2.0/24"])["covers_you"] is True
    assert ask([])["covers_you"] is True
    assert c.post("/api/config/security", json={"allowlist": ["x"], "dry_run": True}).status_code == 422
    assert c.post("/api/config/security", json={"allowlist": [], "dry_run": "false"}).status_code == 422
    assert not cfg.security.allowlist and cfg.security.allow_writes is False
    assert cfg.config_path.read_text() == before
