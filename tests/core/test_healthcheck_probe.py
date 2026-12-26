# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The container's probe: plain, over TLS, on the port the gateway really has (AUD-CFG-9)."""
import http.server
import shutil
import ssl
import subprocess
import threading

import pytest

from multibus import healthcheck as hc


@pytest.fixture
def server(tmp_path):
    up = []

    def start(status=200, tls=False):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status if self.path == '/health' else 404)
                self.end_headers()

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        s.handle_error = lambda *a: None
        if tls:
            if not shutil.which('openssl'):
                pytest.skip('no openssl here')
            key, crt = tmp_path / 'k.pem', tmp_path / 'c.pem'
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key), '-out',
                            str(crt), '-days', '1', '-subj', '/CN=other.example'], check=True, capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(crt, key)
            s.socket = ctx.wrap_socket(s.socket, server_side=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        up.append(s)
        return str(s.server_address[1])
    yield start
    for s in up:
        s.shutdown()
        s.server_close()


@pytest.mark.parametrize('tls', [False, True])
def test_a_gateway_that_answers_is_healthy(server, tls):
    assert hc.healthy(server(tls=tls)) is True


@pytest.mark.parametrize('tls', [False, True])
def test_a_virtual_meter_down_is_unhealthy(server, tls):
    assert hc.healthy(server(status=503, tls=tls)) is False


def test_nobody_there_is_unhealthy():
    assert hc.healthy('9', timeout=1) is False


@pytest.mark.parametrize('env,text,want', [
    ('9000', 'ui: {port: 8088}', '9000'), ('', 'ui: {port: 8088}', '8088'), ('8080x', 'ui: {port: 8088}', '8088'),
    (None, 'modbus: {}', '8080'), (None, '[broken', '8080'), (None, None, '8080')])
def test_the_port_is_the_one_the_gateway_took(tmp_path, monkeypatch, env, text, want):
    monkeypatch.delenv('UI_PORT', raising=False)
    if env is not None:
        monkeypatch.setenv('UI_PORT', env)
    p = tmp_path / 'config.yaml'
    if text is not None:
        p.write_text(text)
    assert hc.port(str(p)) == want
