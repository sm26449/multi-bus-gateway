# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Saved & applied, and InfluxDB takes a write (live audit A, M12): /ping asks
for no token, so a connect without one looked like success."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from multibus.core.config.models import InfluxDBConfig
from multibus.outputs.influxdb_publisher import InfluxDBPublisher
from tests.devices.test_devices_api import make_app, needs_tc


@pytest.fixture()
def influx():
    """Answers as InfluxDB 2.7 does (checked against it): the token, then the bucket, then the points."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _say(self, code):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):  # noqa: N802
            self._say(204)

        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append((self.path, body))
            if self.headers.get("Authorization") != "Token good":
                return self._say(401)
            return self._say(204 if "bucket=b1" in self.path else 404)

    srv = HTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()
    srv.server_close()
    th.join(5)


def _pub(url, **k):
    c = InfluxDBConfig()
    c.enabled = False                    # no monitor thread: the check stands alone
    c.url, c.org, c.bucket, c.token = url, "o", "b1", "good"
    for a, v in k.items():
        setattr(c, a, v)
    return InfluxDBPublisher(c, [])


def test_the_check_tells_why_a_write_is_not_taken(influx):
    url, seen = influx
    assert _pub(url).write_check() is None
    p = _pub(url, token="")
    assert p.write_check() == "token_missing" and p.auth_failed
    assert _pub(url, token="bad").write_check() == "refused"
    assert _pub(url, bucket="nope").write_check() == "not_found"
    p = _pub("http://127.0.0.1:1")
    assert p.write_check() == "unreachable" and not p.auth_failed
    assert all(b.lstrip().startswith(b"#") for path, b in seen if "write" in path), "a point was sent"


@needs_tc
def test_apply_says_it_is_not_taken_without_a_token(tmp_path, influx):
    url, _seen = influx
    cfg, client = make_app(tmp_path)
    r = client.post("/api/config/influxdb", json={"enabled": True, "url": url, "org": "o", "bucket": "b1", "token": ""})
    assert r.status_code == 200, r.text
    d = client.post("/api/config/apply").json()
    assert d["results"]["influxdb"] is False and d["reasons"] == {"influxdb": "token_missing"}
    assert client.post("/api/config/influxdb", json={"token": "good"}).status_code == 200
    d = client.post("/api/config/apply").json()
    assert d["results"]["influxdb"] is True and d["reasons"] == {}
    cfg.influxdb.enabled = False
    client.post("/api/config/apply")                          # its monitor thread stops


# ── why it is not connected, for the alarm (never a credential) ─────────────

def _closed_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_the_stats_say_why_it_is_not_connected_without_the_login():
    port = _closed_port()
    p = _pub(f"http://admin:hunter2@127.0.0.1:{port}", token="s3cr3t")
    p._setup_client()
    said = p.get_stats()["last_error"]
    assert f"127.0.0.1:{port}" in said and "refused" in said
    assert not any(x in said for x in ("hunter2", "admin", "s3cr3t"))


def test_a_refused_token_is_the_reason_and_a_connect_clears_it(influx):
    url, _seen = influx
    p = _pub(url)
    p.connected = True
    err = Exception("nope")
    err.status = 401
    p._handle_write_error(err)
    assert "refused the login" in p.get_stats()["last_error"]
    p._setup_client()
    try:
        assert p.connected and p.get_stats()["last_error"] == ""
    finally:
        p.close()
