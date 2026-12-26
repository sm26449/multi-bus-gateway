# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""DEV-STATE-7: /metrics and OPC UA say the word the pages say (ADR-0054). A device that is not connected is
not healthy, though its client, which has polled nothing yet, answers "ok"."""
from types import SimpleNamespace

import pytest

from multibus.devices.device_registry import client_verdict
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import needs_tc


@needs_tc
@pytest.mark.parametrize("connected,word,number", [(True, "ok", "1"), (False, "degraded", "0.5")])
def test_metrics_and_opcua_say_what_the_pages_say(tmp_path, connected, word, number):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path)
    client = SimpleNamespace(publish_callback=None, connected=connected, get_stats=lambda: {"connected": connected},
                             data_health=lambda *a: {"status": "ok"})
    app, _ = create_api(cfg, client, None, None, devices=[(d, client) for d in cfg.devices])
    did = cfg.devices[0].id
    assert client_verdict(client)[0] == word
    body = TestClient(app, client=("127.0.0.1", 50000)).get("/metrics").text
    assert f'gateway_device_health{{device="{did}"}} {number}\n' in body
    cfg.devices[0].opcua_enabled = True
    assert {i[0]: i[3] for i in app.state.opcua._devices()}[did] == word
