# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""DEV-STATE-4/6 (ADR-0054): a ``degraded`` verdict says why — slow, partial or
reconnecting — and every device feed carries it as ``health_cause``; the fleet
knows a unit asleep at night; a rule says which devices it reads."""
import json

import pytest

from multibus.devices.device_registry import client_health, client_verdict, health_verdict

try:
    from fastapi.testclient import TestClient
    _HAS_TC = True
except Exception:  # noqa: BLE001
    _HAS_TC = False

needs_tc = pytest.mark.skipif(not _HAS_TC, reason="TestClient not installed")


# ── the verdict and its cause ────────────────────────────────────────────────
@pytest.mark.parametrize("hv,connected,want", [
    ({"status": "ok"}, True, ("ok", None)),
    ({"status": "ok"}, False, ("degraded", "reconnecting")),       # the connection gate
    ({"status": "degraded"}, False, ("degraded", "reconnecting")),
    # some of its poll groups stopped, not all: partial
    ({"status": "degraded", "stale_groups": [{"group": "slow"}], "groups_running": 2}, True,
     ("degraded", "partial")),
    # every group late: the whole device is late, not partial (review)
    ({"status": "degraded", "stale_groups": [{"group": "a"}, {"group": "b"}], "groups_running": 2}, True,
     ("degraded", "slow")),
    # an older client that does not say how many groups poll
    ({"status": "degraded", "stale_groups": [{"group": "slow"}]}, True, ("degraded", "partial")),
    # multi_source / meter_only: sources are WORDS (review: a dict was assumed)
    ({"status": "degraded", "sources": {"a": "ok", "b": "down"}}, True, ("degraded", "partial")),
    ({"status": "degraded", "sources": {"a": "ok", "b": "stale"}}, True, ("degraded", "partial")),
    # one fine, one degraded (its session lost): part of it is collected (review 2)
    ({"status": "degraded", "sources": {"http": "ok", "modbus": "degraded"}}, True, ("degraded", "partial")),
    # every source degraded: the best one's own answer decides
    ({"status": "degraded", "sources": {"a": "degraded", "b": "degraded"}}, True, ("degraded", "slow")),
    ({"status": "degraded", "stale_groups": []}, True, ("degraded", "slow")),
    ({"status": "down"}, False, ("down", None)),
    ({"status": "stale"}, True, ("stale", None)),
    ({"status": "idle"}, False, ("idle", None)),
    ({}, True, ("idle", None)),
])
def test_the_verdict_and_its_cause(hv, connected, want):
    assert health_verdict(hv, connected) == want


def test_a_degraded_unit_whose_sources_are_all_ok_is_not_partial():
    # a multi-source unit degraded by its own gate, its sources fine: not "partial"
    hv = {"status": "degraded", "sources": {"a": "ok", "b": "idle"}}
    assert health_verdict(hv, True) == ("degraded", "slow")


class _Client:
    def __init__(self, hv, connected=True):
        self.hv, self.connected, self.calls = hv, connected, 0

    def data_health(self, stale_threshold_s=None):
        self.calls += 1
        return dict(self.hv)

    def get_stats(self):
        return {"connected": self.connected, "staleness_age_s": 21.0, "successful_reads": 1,
                "failed_reads": 0, "poll_rate": 1.0, "last_success_ts": 1.0}


class _Broken:
    connected = True

    def data_health(self, stale_threshold_s=None):
        raise RuntimeError("no")


def test_client_verdict_asks_once_and_never_raises():
    c = _Client({"status": "degraded", "stale_groups": [{"group": "g"}]})
    word, cause, hv = client_verdict(c)
    assert (word, cause) == ("degraded", "partial") and hv == c.hv and c.calls == 1
    assert client_verdict(None)[:2] == ("idle", None)
    assert client_verdict(_Broken())[:2] == ("ok", None)
    assert client_health(_Broken()) == "ok"                       # unchanged behaviour


# ── the feeds carry it ──────────────────────────────────────────────────────
def _app(tmp_path, client):
    from multibus.api import create_api
    from multibus.config import Config
    (tmp_path / "config.yaml").write_text("""
modbus:
  host: 192.168.1.207
  port: 502
  unit_id: 1
mqtt:
  enabled: false
influxdb:
  enabled: false
""", encoding="utf-8")
    (tmp_path / "selected_registers.json").write_text(json.dumps({
        "version": "1.0",
        "registers": [{"address": 19000, "name": "voltage_l1_n", "unit": "V",
                       "data_type": "float", "poll_group": "realtime"}],
        "poll_groups": {"realtime": {"interval": 1}},
    }), encoding="utf-8")
    cfg = Config(str(tmp_path / "config.yaml"))
    app, _ = create_api(cfg, None, None, None, devices=[(d, client) for d in cfg.devices])
    return cfg, TestClient(app, raise_server_exceptions=False)


@needs_tc
def test_status_devices_and_fleet_carry_the_cause(tmp_path):
    c = _Client({"status": "degraded", "stale_groups": [{"group": "slow"}], "groups_running": 3,
                 "reason": "group slow late"}, connected=True)
    _cfg, tc = _app(tmp_path, c)
    st = tc.get("/api/status").json()["devices"][0]
    assert st["health"] == "degraded" and st["health_cause"] == "partial"
    assert st["health_reason"] == "group slow late"
    fl = tc.get("/api/fleet").json()["devices"][0]
    assert fl["health"] == "degraded" and fl["health_cause"] == "partial"
    dv = tc.get("/api/devices").json()
    dv = dv.get("devices", dv) if isinstance(dv, dict) else dv
    assert dv[0]["data_health"] == "degraded" and dv[0]["health_cause"] == "partial"


@needs_tc
def test_the_fleet_gates_on_the_connection_like_every_other_page(tmp_path):
    """Before: /api/fleet showed the raw word — green for a socket that is down."""
    c = _Client({"status": "ok"}, connected=False)
    _cfg, tc = _app(tmp_path, c)
    fl = tc.get("/api/fleet").json()["devices"][0]
    assert fl["health"] == "degraded" and fl["health_cause"] == "reconnecting"


@needs_tc
def test_the_fleet_asks_each_device_once(tmp_path):
    c = _Client({"status": "ok"})
    _cfg, tc = _app(tmp_path, c)
    c.calls = 0                         # building the app may ask once; the request, once
    tc.get("/api/fleet")
    assert c.calls == 1


@needs_tc
def test_the_fleet_knows_a_unit_asleep(tmp_path, monkeypatch):
    """DEV-STATE-6: the Status page said asleep, the dashboard said 'No answer'."""
    from multibus.devices import endpoint_aggregator
    c = _Client({"status": "down"}, connected=False)
    cfg, tc = _app(tmp_path, c)
    dev = cfg.devices[0]
    monkeypatch.setattr(dev, "endpoint_id", "pv", raising=False)
    monkeypatch.setattr(endpoint_aggregator, "asleep_units",
                        lambda pid, group_id=None: frozenset({dev.id}) if pid == "pv" else frozenset())
    fl = tc.get("/api/fleet").json()["devices"][0]
    assert fl.get("asleep") is True
    dv = tc.get("/api/devices").json()
    dv = (dv.get("devices", dv) if isinstance(dv, dict) else dv)[0]
    # review 2: the Devices page, Find and the device page read /api/devices
    assert dv.get("asleep") is True


# ── a rule says which devices it reads ───────────────────────────────────────
@needs_tc
def test_a_rule_lists_the_devices_it_reads(tmp_path):
    from tests.commands.test_commands import _Inverter
    from tests.rules.test_rules_api import _rule_app
    _cfg, _app_, client, _clock, _rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    r = client.get("/api/rules").json()['rules'][0]
    assert r['reads'] == ['pv-u1']
    assert client.get("/api/rules/ov-inv1").json()['reads'] == ['pv-u1']



class _Drv:
    def __init__(self, status, connected=True):
        self.status, self.connected = status, connected

    def data_health(self, *a, **kw):
        return {"status": self.status}


def _multi(*drivers):
    from types import SimpleNamespace
    from multibus.devices.multi_source import MultiSourceClient
    c = MultiSourceClient.__new__(MultiSourceClient)
    c.parts = [(SimpleNamespace(id=f"s{i}"), d) for i, d in enumerate(drivers)]
    return c


def test_real_multi_source_and_meter_only_answers_are_judged():
    """Review HIGH: the real clients' answers (sources are words), not hand-made dicts."""
    from multibus.devices.meter_only import MeterOnlyClient
    m = MeterOnlyClient.__new__(MeterOnlyClient)
    m._meter_states = lambda: {"m1": True, "m2": False}
    m._meter_last_seen = lambda live: 1.0
    assert client_verdict(m)[:2] == ("degraded", "partial")
    assert client_verdict(_multi(_Drv("ok"), _Drv("down", connected=False)))[:2] == ("degraded", "partial")
    assert client_verdict(_multi(_Drv("degraded"), _Drv("degraded")))[:2] == ("degraded", "slow")
    assert client_verdict(_multi(_Drv("ok"), _Drv("ok")))[:2] == ("ok", None)
