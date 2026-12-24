# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Unit tests for the features added in v2.4.0:

- ModbusClient.data_health()      — acquisition-health classification (ok/degraded/down)
- VirtualMeterManager.update_instance() — partial edit + validation + persistence
- InfluxDBPublisher.query_history() — input validation / Flux-injection guards

All pure-logic (no network, no threads): instances are constructed and their
fields set directly, and only validation paths that return BEFORE any client is
touched are exercised for the InfluxDB read helper.
"""
import time

from multibus.config import ModbusConfig, InfluxDBConfig
from multibus.modbus_client import ModbusClient
from multibus.influxdb_publisher import InfluxDBPublisher
from multibus.virtual_meter_manager import VirtualMeterManager


# ── data_health ──────────────────────────────────────────────────────────
class _Poller:
    def __init__(self, interval, running=True, last=None, count=1, name="realtime"):
        self.interval = interval
        self.running = running
        self.last_poll_time = last
        self.poll_count = count
        self.poll_group_name = name


def _mc(pollers, connected=True, last_success=None, last_failure=None, registers=(1,)):
    mc = ModbusClient(ModbusConfig(), registers=list(registers), poll_groups={})
    # its own transport: ``connected`` reads the transport flag (ADR-0060), and
    # the default host's transport is shared with every other test's client
    from multibus.transports.modbus.modbus_client import _EndpointTransport
    mc.connection._tp = _EndpointTransport()
    mc.pollers = pollers
    mc.connection.connected = connected
    mc.connection.last_success_ts = last_success
    # staleness is judged on the monotonic clock now — mirror the wall offset
    # the test expresses (last_success = now - N) onto a monotonic stamp
    mc.connection.last_success_mono = (
        time.monotonic() - (time.time() - last_success) if last_success else None)
    mc.connection.last_failure_ts = last_failure
    return mc


def test_data_health_fresh_is_ok():
    h = _mc([_Poller(0.25)], last_success=time.time()).data_health(30)
    assert h["status"] == "ok" and h["stale"] is False


def test_data_health_degraded_then_down():
    now = time.time()
    assert _mc([_Poller(0.25)], last_success=now - 20).data_health(30)["status"] == "degraded"
    assert _mc([_Poller(0.25)], last_success=now - 40).data_health(30)["status"] == "down"


def test_data_health_cold_start_is_ok_until_a_failure():
    assert _mc([_Poller(0.25)], last_success=None, last_failure=None).data_health(30)["status"] == "ok"
    assert _mc([_Poller(0.25)], last_success=None, last_failure=1.0).data_health(30)["status"] == "down"


def test_data_health_disconnected_is_degraded():
    # this unit's own read failed after its last success: its link is down
    now = time.time()
    mc = _mc([_Poller(0.25)], connected=False, last_success=now - 1, last_failure=now)
    assert mc.data_health(30)["status"] == "degraded"
    # only the SHARED flag is down (a sibling's exception) and this unit's own
    # last read succeeded: still connected (ADR-0060 review)
    mc = _mc([_Poller(0.25)], connected=False, last_success=now)
    assert mc.data_health(30)["status"] == "ok"


def test_data_health_no_registers_is_idle():
    mc = _mc([_Poller(0.25)], registers=[], last_success=None)
    assert mc.data_health(30)["status"] == "idle"     # nothing to read → never green


def test_data_health_slow_only_group_no_false_positive():
    # only a 60s poller => effective threshold raised (>=3x interval), so 100s
    # is NOT 'down' (would be with a flat 30s threshold), but 200s is.
    now = time.time()
    assert _mc([_Poller(60)], last_success=now - 100).data_health(30)["status"] != "down"
    assert _mc([_Poller(60)], last_success=now - 220).data_health(30)["status"] == "down"


# ── update_instance ──────────────────────────────────────────────────────
def _mgr(tmp_path):
    cur = {"1": {"name": "_X", "label": "x", "unit": "W", "value": 1.0,
                 "timestamp": "2026-06-17T22:00:00"}}
    return VirtualMeterManager(cur, config_path=str(tmp_path / "vm.yaml"),
                               templates_dir=str(tmp_path / "templates"))


def _template(mgr, tid, port):
    mgr.save_template(tid, {"id": tid, "name": tid.upper(), "byte_order": "big",
                            "port": port, "unit_id": 1, "bind": "0.0.0.0",
                            "registers": [{"addr": "0x0000", "type": "int16",
                                           "source_kind": "const", "source": 1,
                                           "scale": 1, "length": 1, "note": ""}]})


def _mgr_with_instance(tmp_path):
    mgr = _mgr(tmp_path)
    _template(mgr, "m1", 1502)
    mgr.add_instance("m1", port=1502, unit_id=1, enabled=False)
    return mgr


def test_update_instance_persists_disabled(tmp_path):
    mgr = _mgr_with_instance(tmp_path)
    res = mgr.update_instance("m1", stale_after_s=20, update_interval_s=0.25)
    assert res.get("updated") and res["restarted"] is False
    assert res["stale_after_s"] == 20.0 and res["update_interval_s"] == 0.25
    inst = next(i for i in mgr._load_cfg()["instances"] if i["template"] == "m1")
    assert inst["stale_after_s"] == 20.0 and inst["update_interval_s"] == 0.25


def test_update_instance_port_range_and_uniqueness(tmp_path):
    mgr = _mgr_with_instance(tmp_path)
    assert "error" in mgr.update_instance("m1", port=9999)             # out of published range
    _template(mgr, "m2", 1503)
    mgr.add_instance("m2", port=1503, unit_id=1, enabled=False)
    r = mgr.update_instance("m1", port=1503)                            # collides with m2
    assert "error" in r and "already used" in r["error"]
    r = mgr.update_instance("m1", port=1504)                            # free, in range
    assert r.get("updated") and r["port"] == 1504


def test_update_instance_validation(tmp_path):
    mgr = _mgr_with_instance(tmp_path)
    assert "error" in mgr.update_instance("nope", unit_id=1)            # unknown instance
    assert "error" in mgr.update_instance("m1", unit_id=999)            # unit out of range
    assert "error" in mgr.update_instance("m1", stale_after_s=0)        # must be > 0
    assert "error" in mgr.update_instance("m1", update_interval_s=-1)   # must be > 0


# ── query_history input validation ───────────────────────────────────────
def _pub(enabled=True):
    cfg = InfluxDBConfig()
    cfg.enabled = False                       # construct WITHOUT a connection thread
    pub = InfluxDBPublisher(cfg, registers=[])
    pub.config.enabled = enabled              # flip on after init (no connect)
    return pub


def test_query_history_disabled():
    assert "error" in _pub(enabled=False).query_history("_TEMPERATUR")


def test_query_history_rejects_bad_fn():
    assert "fn must be" in _pub().query_history("_TEMPERATUR", fn="bogus")["error"]


def test_query_history_rejects_bad_every():
    assert "every must" in _pub().query_history("_TEMPERATUR", every="5x")["error"]


def test_query_history_rejects_empty_name():
    assert "name required" in _pub().query_history("")["error"]


def test_query_history_rejects_bad_start():
    assert "bad start" in _pub().query_history("_TEMPERATUR", start="garbage; drop")["error"]


def test_query_history_rejects_flux_injection_in_start():
    # an RFC3339-prefixed payload must be rejected (regex is end-anchored)
    bad = '2020-01-01T00:00:00Z) |> yield(name:"x")'
    assert "bad start" in _pub().query_history("_TEMPERATUR", start=bad)["error"]


def test_query_history_rejects_positive_relative_start():
    # a relative start must be negative (6h would mean 6h in the future)
    assert "bad start" in _pub().query_history("_TEMPERATUR", start="6h")["error"]


# ── optional write-auth middleware ───────────────────────────────────────
import os as _os
import pytest
from multibus.api import create_api
from multibus.config import Config

try:                                  # TestClient needs httpx (a test-only dep)
    from fastapi.testclient import TestClient
    _HAS_TESTCLIENT = True
except Exception:                     # noqa: BLE001
    _HAS_TESTCLIENT = False

_needs_tc = pytest.mark.skipif(not _HAS_TESTCLIENT, reason="httpx/TestClient not installed")


@pytest.fixture(autouse=True)
def _isolate_api_key_env():
    """External audit E8: _client() used to LEAK API_KEY into os.environ —
    every later-created app (alphabetically-later test files!) then demanded
    X-API-Key, so the suite was green only by filename ordering. Snapshot and
    restore around every test in this module."""
    saved = {k: _os.environ.get(k) for k in ("API_KEY", "JANITZA_API_KEY")}
    yield
    for k, v in saved.items():
        if v is None:
            _os.environ.pop(k, None)
        else:
            _os.environ[k] = v


@pytest.fixture(autouse=True)
def _no_real_mqtt(monkeypatch):
    """The write-guard tests EXECUTE /api/config/apply on a default Config
    (mqtt.enabled=True, broker 192.168.1.100): the apply path then builds a
    REAL MQTTPublisher and connects in a background thread — outbound network
    I/O from the test suite (external audit), a leaked MQTT-Reconnect daemon
    thread, and on an unlucky LAN an actual broker. Stub the constructor.

    The apply path lives in routes/config_apply.py since P0.8b Lot G, so the
    MQTTPublisher name it constructs is looked up there (it used to be a global
    of multibus.api) — stub it where it is now resolved."""
    import multibus.routes.config_apply as apply_mod

    class _StubPub:
        def __init__(self, *a, **k):
            self.connected = False

        def get_stats(self):
            # the alert harvester reads sink stats every 5s on a background
            # thread: the catch-all below answered `False`, and `False.get(...)`
            # blew up whichever harvester tick landed inside this test — an
            # intermittent 'event harvest error' with no bug behind it
            return {"connected": self.connected}

        def __getattr__(self, name):            # any method → inert no-op
            return lambda *a, **k: False
    monkeypatch.setattr(apply_mod, "MQTTPublisher", _StubPub)


def _client(api_key=None):
    _os.environ.pop("API_KEY", None)
    _os.environ.pop("JANITZA_API_KEY", None)
    if api_key:
        _os.environ["API_KEY"] = api_key
    # Anchor the default Config in a temp dir — create_api derives every
    # runtime path (audit/events/templates/...) from config_path.parent, and a
    # bare Config() would point that at the repo's ./config and pollute it.
    import tempfile
    cfg = Config(_os.path.join(tempfile.mkdtemp(prefix="mbg-nf-"), "config.yaml"))
    app, _ = create_api(cfg, None, None, None)   # key captured at create time
    return TestClient(app, raise_server_exceptions=False)


@_needs_tc
def test_write_guard_open_when_no_key():
    r = _client(None).post("/api/config/apply")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@_needs_tc
def test_write_guard_blocks_write_without_key():
    assert _client("secret123").post("/api/config/apply").status_code == 401


@_needs_tc
def test_write_guard_allows_write_with_key():
    r = _client("secret123").post("/api/config/apply", headers={"X-API-Key": "secret123"})
    assert r.status_code == 200 and r.json()["status"] == "ok"


@_needs_tc
def test_write_guard_get_always_open():
    c = _client("secret123")
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/api/status").json()["version"]


@_needs_tc
def test_write_guard_readonly_post_open():
    # on-demand register query is POST but read-only => allowlisted
    r = _client("secret123").post("/api/query/register", json={"address": 19000, "data_type": "float"})
    # past the guard, into the handler: there is no Modbus client here
    assert r.status_code == 503 and r.json()["detail"] == "Modbus client not available"


@_needs_tc
def test_write_guard_gates_patch_and_delete():
    c = _client("secret123")
    assert c.patch("/api/virtual-meters/em24_av53", json={"unit_id": 1}).status_code == 401
    assert c.delete("/api/virtual-meters/em24_av53").status_code == 401


# ── red-block review fixes (2.6.1) ───────────────────────────────────────
def test_env_overrides_redacts_secrets(monkeypatch):
    """GET /api/config/env-overrides must never expose token/password values."""
    monkeypatch.setenv("MODBUS_HOST", "10.0.0.5")
    monkeypatch.setenv("MQTT_PASSWORD", "supersecret")
    monkeypatch.setenv("INFLUXDB_TOKEN", "tok-abc123")
    ov = Config().get_env_overrides()
    assert ov.get("mqtt.password") == "***"
    assert ov.get("influxdb.token") == "***"
    assert "supersecret" not in ov.values()
    assert "tok-abc123" not in ov.values()
    assert ov.get("modbus.host") == "10.0.0.5"   # non-secret value still surfaced


def test_update_mqtt_none_preserves_secret():
    """A blank password (None) must not clobber a stored secret."""
    c = Config()
    c.mqtt.password = "kept-secret"  # leak-check: ok (a test value)
    c.update_mqtt(broker="new-broker", password=None)
    assert c.mqtt.broker == "new-broker"
    assert c.mqtt.password == "kept-secret"


@_needs_tc
def test_languages_list_includes_en():
    r = _client().get("/api/languages")
    assert r.status_code == 200
    body = r.json()
    assert body["default"] == "en"
    assert "en" in [l["code"] for l in body["languages"]]


@_needs_tc
def test_language_get_valid():
    r = _client().get("/api/languages/en")
    assert r.status_code == 200 and r.json().get("nav.dashboard")


@_needs_tc
def test_language_bad_code_rejected():
    c = _client()
    assert c.get("/api/languages/EN").status_code == 400      # uppercase
    assert c.get("/api/languages/e1").status_code == 400      # non-alpha
    assert c.get("/api/languages/x").status_code == 400       # too short


@_needs_tc
def test_language_unknown_is_404():
    assert _client().get("/api/languages/zz").status_code == 404


@_needs_tc
def test_history_and_energy_503_without_influx():
    c = _client()   # influxdb_publisher is None
    assert c.get("/api/history?name=_TEMP&start=-1h").status_code == 503
    assert c.get("/api/energy/monthly?year=2026&month=6").status_code == 503


# ── P2: InfluxDB unit-heuristic precedence (specific before generic) ─────────

def test_influx_unit_heuristic_precedence():
    from types import SimpleNamespace
    from multibus.influxdb_publisher import get_measurement
    def m(unit, name=""):
        r = SimpleNamespace(influxdb_measurement="", unit=unit, name=name)
        return get_measurement(r)
    assert m("VA") == "power_apparent"       # was misclassified as voltage
    assert m("kVA") == "power_apparent"
    assert m("varh") == "energy_reactive"    # was power_reactive
    assert m("var") == "power_reactive"
    assert m("kWh") == "energy_active"
    assert m("W") == "power_active"
    assert m("V") == "voltage"
    assert m("A") == "current"
    assert m("Hz") == "frequency"
    # a canonical NAME is authoritative over the unit heuristic (fixes the
    # cases the unit can't disambiguate)
    assert m("", "power_factor_total") == "power_factor"     # empty unit → would be 'janitza'
    assert m("kVAh", "energy_apparent") == "energy_apparent"  # 'va' substring → would be power_apparent
    assert m("", "serial") == "diagnostic"                    # diagnostics keep their measurement


def test_data_health_selected_but_not_running_is_not_idle():
    """Registers ARE selected but no poller runs (first connect refused, or
    the client was never started): the unit is not idle — it defers to the
    connection gate downstream, which paints it degraded, never grey."""
    mc = _mc([], last_success=None)          # registers selected, no poller
    assert mc.data_health(30)["status"] == "ok"


def test_query_history_reads_an_endpoint_total_as_a_field(monkeypatch):
    """An endpoint's totals are fields named after the total (tagged
    aggregate=endpoint), not a `name` tag over `value` — the per-register
    filter found nothing for every installation chart."""
    import influxdb_client
    seen = []

    class _QA:
        def query(self, flux, org=None):
            seen.append(flux)
            return []

    class _Client:
        def __init__(self, **kw): pass
        def query_api(self): return _QA()
        def close(self): pass
    monkeypatch.setattr(influxdb_client, "InfluxDBClient", _Client)
    _pub().query_history("pack_average_soc", bucket="seplos", device_tag="battery-bank",
                         aggregate=True)
    _pub().query_history("_TEMPERATUR")
    assert 'r["_field"] == "pack_average_soc" and r["aggregate"] == "endpoint"' in seen[0]
    assert 'r["name"] ==' not in seen[0]
    assert 'r["name"] == "_TEMPERATUR"' in seen[-1] and 'r["_field"] == "value"' in seen[-1]
    # the first group's series carry no group tag; a later group is asked by name
    assert 'not exists r["group"]' in seen[0]
    _pub().query_history("total_power", bucket="b", device_tag="plant", aggregate=True, group="meter")
    assert 'r["group"] == "meter"' in seen[-1] and 'not exists' not in seen[-1]
