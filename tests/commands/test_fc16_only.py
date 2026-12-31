# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""protocol.fc16_only (DEYE-W1): a device that hangs on FC6 gets every holding
write as FC16, whoever asks, and a raw write that insists on FC6 is refused."""
import json
from pathlib import Path

import pytest

from multibus.catalog.device_template import validate_template
from multibus.core.config import ModbusConfig
from multibus.transports.modbus.modbus_client import ModbusClient

from tests.commands.test_single_register_writes import _Wire
from tests.commands.test_write_envelope import _envelope_app, _wr_tpl

BUNDLED = Path(__file__).resolve().parents[2] / 'multibus' / 'device_templates'


def _client(monkeypatch, **kw):
    monkeypatch.setattr("multibus.modbus_client.bus_trace.trace.commit", lambda *a, **k: None)
    cli = ModbusClient(ModbusConfig(host="127.0.0.1", port=1, unit_id=1), [], {}, **kw)
    monkeypatch.setattr(cli.connection, "_ensure_connected", lambda: True)
    cli.connection.client = _Wire()
    return cli


def test_the_transport_never_sends_fc6(monkeypatch):
    cli = _client(monkeypatch, fc16_only=True)
    assert cli.write_value(210, "holding", "uint16", 90, prefer_fc6=True)[0]
    assert cli.connection.write(244, values=[1], prefer_fc6=True) == (True, None)
    assert cli.connection.client.calls == [("fc16", 210, [90]), ("fc16", 244, [1])]


def test_it_wins_over_a_file_that_asks_for_both(monkeypatch):
    cli = _client(monkeypatch, fc16_only=True, single_writes=True)
    assert cli.connection.write(250, values=[555, 1000])[0]
    assert cli.connection.client.calls == [("fc16", 250, [555, 1000])]


def test_it_survives_a_reconnect(monkeypatch):
    cli = _client(monkeypatch, fc16_only=True)
    first = cli.connection
    monkeypatch.setattr("multibus.modbus_client.ModbusConnection.connect", lambda self: False)
    cli._reconnect_locked()
    assert cli.connection is not first and cli.connection.fc16_only is True


def test_the_bundled_flag_reaches_the_connection(tmp_path):
    from types import SimpleNamespace

    from multibus.catalog.device_template import TemplateRegistry
    from multibus.devices.device_runtime import driver_for
    src = SimpleNamespace(id='main', protocol='tcp', template='deye_hybrid_1p',
                          connection=ModbusConfig(host="127.0.0.1", port=1, unit_id=1))
    dev = SimpleNamespace(id='inv', template='deye_hybrid_1p', sources=[src])
    cli = driver_for(None, TemplateRegistry(user_dir=tmp_path), dev, src, [], {}, False)
    assert cli.connection.fc16_only is True


@pytest.mark.parametrize("path", sorted(BUNDLED.glob('deye_*.json')), ids=lambda p: p.stem)
def test_every_deye_map_that_writes_says_it(path):
    t = json.loads(path.read_text())['device_template']
    if t.get('commands') or any(r.get('writable') for r in t['registers']):
        assert t['protocol'].get('fc16_only') is True


def test_the_two_flags_exclude_each_other():
    def errs(**proto):
        d = _wr_tpl()
        d['device_template']['protocol'] = proto
        return [e for e in validate_template(d) if 'fc16_only' in e]
    assert not errs(fc16_only=True)
    assert not errs(fc16_only=False, single_register_writes=True)
    assert errs(fc16_only="yes")
    assert 'exclude' in errs(fc16_only=True, single_register_writes=True)[0]


@pytest.mark.parametrize("extra", [{}, {"unguarded": True}])
def test_a_raw_write_that_asks_for_fc6_is_refused(tmp_path, extra):
    client, fake = _envelope_app(tmp_path)
    body = {"address": 100 if not extra else 900, "value": 5, **extra}
    fake.fc16_only = True
    r = client.post("/api/devices/ctrl/write", json={**body, "prefer_fc6": True})
    assert r.status_code == 422 and 'FC16' in r.json()['detail']['errors'][0]
    assert fake.reg == {}
    assert client.post("/api/devices/ctrl/write", json=body).status_code == 200
    fake.fc16_only = False
    assert client.post("/api/devices/ctrl/write", json={**body, "prefer_fc6": True}).status_code == 200
