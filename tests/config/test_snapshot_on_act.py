# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""SNAP-CMD-1: running a command is something a device DOES, not a change to
what it IS. Each run took a full configuration snapshot (75 KB on production,
2026-11-24); with 50 kept, fifty runs from the UI or an EMS pushed every real
restore point out. A change to a command (its binding, enabled) still is one."""
import pytest

from multibus.api.middleware import takes_snapshot
from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _app
from tests.endpoints.test_endpoints import needs_tc


@pytest.mark.parametrize("method,path,want", [
    ("POST", "/api/devices/{device_id}/commands/{name}", False),          # a run
    ("POST", "/api/devices/{device_id}/commands/{name}/dry-run", False),  # a dry run
    ("POST", "/api/devices/{device_id}/actions/power_limit", False),           # the legacy run route
    ("PUT", "/api/devices/{device_id}/commands/{name}", True),            # its binding
    ("PUT", "/api/devices/{device_id}/commands/{name}/enabled", True),    # enabled on the device
    ("POST", "/api/devices/{device_id}/write-lock", True),                     # the device's lock
    ("PUT", "/api/devices/{device_id}", True),
    ("POST", "/api/devices", True),
    ("POST", "/api/devices/{device_id}/write", False),                         # a raw write (as before)
    ("GET", "/api/devices/{device_id}", False),
    ("POST", "/api/rules/{rule_id}/mode", True),                         # arming is stored in rules.yaml (ADR-0056)
])
def test_what_takes_a_snapshot(method, path, want):
    assert takes_snapshot(method, path) is want


def test_a_dry_run_query_never_does():
    assert takes_snapshot("PUT", "/api/devices/{device_id}", dry_run=True) is False


@needs_tc
def test_running_a_command_takes_no_snapshot_and_locking_the_device_does(tmp_path, monkeypatch):
    cfg, app, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    got = []
    monkeypatch.setattr(app.state.snapshot_store, "schedule", lambda *a, **k: got.append(a[0]))
    assert client.post("/api/devices/pv-u1/commands/power_limit", json={"value": 60}).status_code == 200
    assert client.post("/api/devices/pv-u1/commands/power_limit/dry-run", json={"value": 50}).status_code == 200
    assert got == []
    # the device's write lock is configuration (SNAP-CMD-2: the "/write"
    # substring skipped it too)
    r = client.post("/api/devices/pv-u1/write-lock", json={"locked": True})
    assert r.status_code == 200, r.text
    assert got and got[-1].endswith("/write-lock")
