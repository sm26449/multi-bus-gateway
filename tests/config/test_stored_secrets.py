# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The settings say whether a broker password or an InfluxDB token is stored, never
what it is; left out it stays, and an empty text removes it."""
import pytest

try:
    from fastapi.testclient import TestClient  # noqa: F401
    from tests.devices.test_devices_api import make_app
    _HAS_TC = True
except Exception:  # noqa: BLE001
    _HAS_TC = False

pytestmark = pytest.mark.skipif(not _HAS_TC, reason="fastapi TestClient not installed")

SECRET = "s3cret-value-xyz"  # leak-check: ok, made up for this test


@pytest.mark.parametrize("url, field, flag, other", [
    ("/api/config/mqtt", "password", "password_set", {"username": "someone"}),
    ("/api/config/influxdb", "token", "token_set", {"org": "home"}),
])
def test_a_secret_is_said_kept_and_removed(tmp_path, url, field, flag, other):
    _cfg, client = make_app(tmp_path)
    client.post(url, json={field: ""})
    assert client.get(url).json()[flag] is False
    assert client.post(url, json={field: SECRET}).status_code == 200
    got = client.get(url)
    assert got.json()[flag] is True and SECRET not in got.text
    assert client.post(url, json=other).status_code == 200
    assert client.get(url).json()[flag] is True
    assert client.post(url, json={field: ""}).status_code == 200
    assert client.get(url).json()[flag] is False
