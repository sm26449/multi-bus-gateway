# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""NIGHT-ALL-1, COUNT-ONE-1, NAME-EMPTY-1: a template's ``sleeps_with_sun`` holds on every page,
in the totals and in the energy overview, not only in the alerts; one count of what is online; a
value not read yet has its label."""
import time
from types import SimpleNamespace

import pytest

from multibus.devices import endpoint_aggregator as agg
from multibus.devices import energy_overview as eo
from multibus.list_filters import FilterError, device_state, filter_devices
from multibus.outputs.alerting import sun_sleep
from multibus.routes._shared import device_asleep
from tests.devices.test_health_cause import _app, _Client, needs_tc

SLEEPER = {"id": "logger", "protocol": {"sleeps_with_sun": True}}
PLAIN = {"id": "plain", "protocol": {}}
TEMPLATES = {"logger": SLEEPER, "plain": PLAIN}.get


class Quiet(_Client):
    def __init__(self, quiet_for, status="down"):
        super().__init__({"status": status}, connected=status == "ok")
        self.quiet_for = quiet_for

    def get_stats(self):
        return dict(super().get_stats(), staleness_age_s=self.quiet_for,
                    last_success_ts=None if self.quiet_for is None else time.time() - self.quiet_for)


@pytest.fixture
def sun():
    """The sun now, and before ``then`` seconds ago."""
    at = SimpleNamespace(now=-20.0, before=-20.0, then=3600.0)
    agg.set_sun_provider(lambda place, when=None: at.now if when is None or time.time() - when < at.then else at.before)
    yield at
    agg.set_sun_provider(None)


def _dev(template="logger", **kw):
    return SimpleNamespace(**{"id": "meter", "template": template, "sources": [], "endpoint_id": "", **kw})


def test_a_device_on_its_own_sleeps_as_its_template_says(sun):
    assert device_asleep(_dev(), Quiet(7200), TEMPLATES)
    assert device_asleep(_dev(), Quiet(None), TEMPLATES)               # not read since the start
    assert not device_asleep(_dev("plain"), Quiet(7200), TEMPLATES)    # powered all night
    assert not device_asleep(_dev(), Quiet(1, "ok"), TEMPLATES)        # it answers
    assert not device_asleep(_dev(), Quiet(21 * 3600), TEMPLATES)      # quiet for a day: down


def test_one_that_stops_in_daylight_is_down(sun):
    sun.now = sun.before = 30.0
    assert not device_asleep(_dev(), Quiet(7200), TEMPLATES)
    sun.now = 2.0                                # dusk; it went quiet with the sun high
    assert not device_asleep(_dev(), Quiet(7200), TEMPLATES)
    sun.before = 3.0                             # dusk; it went quiet at dusk
    assert device_asleep(_dev(), Quiet(7200), TEMPLATES)


@needs_tc
def test_every_feed_says_asleep_and_the_filter_counts_it_online(tmp_path, sun):
    cfg, tc = _app(tmp_path, Quiet(7200))
    cfg.devices[0].template = "fronius_solar_api_meter"
    agg.set_sun_provider(lambda place, when=None: sun.now)
    rows = {p: tc.get(p).json()["devices"][0] for p in ("/api/status", "/api/fleet", "/api/devices")}
    assert {p: r.get("asleep") for p, r in rows.items()} == dict.fromkeys(rows, True)
    assert len(tc.get("/api/devices?state=online").json()["devices"]) == 1
    assert tc.get("/api/devices?state=offline").json()["devices"] == []
    sun.now = 30.0
    assert not any(tc.get(p).json()["devices"][0].get("asleep") for p in rows)
    assert len(tc.get("/api/devices?state=offline").json()["devices"]) == 1


# ── an installation: the datalogger's own totals ────────────────────────────
class Plant:
    endpoints = [{"id": "pv", "name": "PV", "enabled": True}]

    def __init__(self):
        self.units = [SimpleNamespace(id=i, enabled=True, role=r, group_id=r, template=t, sources=[], endpoint_id="pv")
                      for i, r, t in (("i1", "inverter", "plain"), ("i2", "inverter", "plain"), ("site", "site", "logger"))]
        self.stores = {u.id: {1: {"name": "power_active_total", "value": 5, "interval": 5, "ts": time.time() - 9000}}
                       for u in self.units}

    def endpoint_devices(self, _):
        return self.units

    def store_for(self, did):
        return self.stores.get(did)


def test_the_plant_is_asleep_with_its_datalogger(sun):
    p = Plant()
    agg.set_sleeper_provider(lambda d: sun_sleep.sleeps_with_sun(d, TEMPLATES))
    out = agg.compute_endpoint_aggregates(p, p, "pv")
    assert out["status"] == "asleep" and out["units_asleep"] == 3
    assert agg.asleep_units("pv") == {"i1", "i2", "site"}
    sun.now = 30.0
    agg._last_fresh_elev.clear()
    out = agg.compute_endpoint_aggregates(p, p, "pv")
    assert out["status"] != "asleep" and agg.asleep_units("pv") == frozenset()


def test_a_sleeper_that_is_no_inverter_adds_no_zero_to_a_total(sun):
    p = Plant()
    p.units = p.units[2:]
    agg.set_sleeper_provider(lambda d: sun_sleep.sleeps_with_sun(d, TEMPLATES))
    out = agg.compute_endpoint_aggregates(p, p, "pv")
    assert out["units_asleep"] == 1 and "power_active_total" not in out


def test_a_group_with_a_meter_never_read_has_no_total(sun):
    """Only the inverters are known to make 0 W: with a meter among them the sum is not known."""
    p = Plant()
    p.stores = {u.id: {} for u in p.units}
    agg.set_sleeper_provider(lambda d: sun_sleep.sleeps_with_sun(d, TEMPLATES))
    out = agg.compute_endpoint_aggregates(p, p, "pv")
    assert out["status"] == "asleep" and "power_active_total" not in out
    p.units = p.units[:2]
    assert agg.compute_endpoint_aggregates(p, p, "pv")["power_active_total"] == 0


def test_who_sleeps_is_asked_again_also_without_published_totals(sun, monkeypatch):
    """The pages and /health read what was last computed: a night must not last into the day."""
    p = Plant()
    p.endpoints = [{"id": "pv", "name": "PV", "enabled": True, "aggregates": False}]
    p.endpoint_group_ids = lambda _ep: ["inverter", "site"]
    pub = agg.EndpointAggregator(p, p, lambda: None, lambda: None)
    sent = []
    monkeypatch.setattr(pub, "_publish_mqtt", lambda *a, **k: sent.append(a))
    pub._publish_all()
    assert {"i1", "i2"} <= agg.asleep_units("pv")
    sun.now = 30.0
    agg._last_fresh_elev.clear()
    pub._publish_all()
    assert agg.asleep_units("pv") == frozenset() and sent == []


# ── the energy overview ─────────────────────────────────────────────────────
def _overview(monkeypatch, asleep, role="site", night=lambda dev, q: False):
    from tests.devices.test_energy_overview import World
    monkeypatch.setattr(eo._agg, "compute_endpoint_aggregates", lambda *a, **k: {})
    monkeypatch.setattr(eo._agg, "asleep_units", lambda ep, g=None: frozenset(asleep))
    w = World({"solar": [{"device": "site", "power": "p"}], "grid": {"device": "m", "power": "p"}, "absent": ["battery"]},
              {"plant": ["i1", "i2", "site"]})
    plain = w._dev
    w._dev = lambda did: SimpleNamespace(**vars(plain(did)), role=role if did == "site" else "inverter")
    w.put("i1", age=9000, p=5).put("i2", age=9000, p=5).put("site", age=9000, p=5).put("m", p=700)
    return w.now()["roles"]


def test_the_site_total_is_zero_when_every_inverter_under_it_sleeps(monkeypatch):
    r = _overview(monkeypatch, {"i1", "i2"})
    assert (r["solar"]["state"], r["solar"]["w"], r["load"]["w"]) == ("asleep", 0, 700)


@pytest.mark.parametrize("asleep,role", [((), "site"), (("i1",), "site"), (("i1", "i2"), "meter")])
def test_only_a_known_sleep_is_zero(monkeypatch, asleep, role):
    r = _overview(monkeypatch, asleep, role)
    assert r["solar"]["w"] is None and r["load"]["w"] is None


# ── one count ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("entry,want", [
    ({"health": "ok"}, "online"), ({"health": "degraded", "staleness_age_s": 3}, "online"),
    ({"data_health": "down", "connected": True}, "offline"), ({"health": "down", "asleep": True}, "online"),
    ({"health": "stale"}, "listening"), ({"health": "idle"}, "waiting"),
    ({"health": "degraded", "staleness_age_s": None}, "waiting"),
    ({"health": "ok", "enabled": False}, "disabled"), ({"health": "down", "enabled": False, "asleep": True}, "disabled"),
])
def test_a_device_is_counted_as_the_interface_counts_it(entry, want):
    assert device_state(entry) == want


def test_the_filter_takes_each_group_and_a_standby_gateway_reads_nothing_on_purpose():
    rows = [({"id": h, "health": h}, set(), h) for h in ("ok", "down", "stale", "idle")]
    ids = lambda **kw: [e["id"] for e in filter_devices(rows, **kw)]  # noqa: E731
    assert (ids(state="online"), ids(state="listening"), ids(state="waiting")) == (["ok"], ["stale"], ["idle"])
    assert ids(state="offline", standby=True) == []
    with pytest.raises(FilterError):
        ids(state="asleep-ish")


# ── the installation's page ─────────────────────────────────────────────────
@needs_tc
@pytest.mark.parametrize("night", [True, False])
def test_an_installation_and_its_sources_sleep_with_their_units(tmp_path, sun, night):
    from tests.endpoints.test_endpoints import make_app
    if not night:
        sun.now = sun.before = 30.0
    made = make_app(tmp_path)
    cfg, tc = made[0], made[-1]
    r = tc.post("/api/endpoints", json={"id": "pv", "name": "PV", "template": "fronius_solar_api_inverter", "units": [1, 2],
                                        "role": "inverter", "connection": {"host": "192.0.2.9", "protocol": "http"},
                                        "groups": [{"id": "inverters", "role": "inverter", "units": [1, 2], "sources": [
                                            {"id": "solar_api", "protocol": "http", "url": "http://192.0.2.9/x?u=${unit_id}"}]},
                                                   {"id": "site", "role": "site", "template": "fronius_solar_api_site", "units": [0]}]})
    assert r.status_code == 200, r.text
    agg.set_sun_provider(lambda place, when=None: sun.now)
    agg._last_fresh_elev.clear()
    for d in cfg.endpoint_devices("pv"):             # nothing answers in a test
        assert d.id
    tc.get("/api/endpoints/pv")
    p = tc.get("/api/endpoints/pv").json()
    said = {v["status"] for v in p["read_via"]}
    assert p["total_units"] == 3
    if night:
        assert p["status"] == "asleep" and said <= {"asleep", "idle"} and p["headline"]["power_now"] == 0
    else:
        assert p["status"] == "offline" and "asleep" not in said and p["headline"]["power_now"] is None


# ── what an alarm is about, and when a read last failed ─────────────────────
@needs_tc
@pytest.mark.parametrize("value,want", [(256.4, ("danger", "above", 253)), (205, ("warning", "below", 210)), (230, None)])
def test_an_alarm_names_its_measurement_value_and_limit(tmp_path, value, want):
    from multibus.api import create_api
    from tests.endpoints.test_fleet_api import TestClient, make_app
    cfg, _app_, _tc = make_app(tmp_path, thresholds={"enabled": True, "dangerHigh": 253, "warningLow": 210})
    entry = {"name": "voltage_l1_n", "label": "L1 voltage", "unit": "V", "value": value, "ts": time.time(), "interval": 5}
    client = _Client({"status": "ok"})
    app, reg_ = create_api(cfg, None, None, None, devices=[(d, client) for d in cfg.devices])[:2]
    tc = TestClient(app)
    store = app.state.registry.store_for(cfg.devices[0].id) if hasattr(app.state, "registry") else None
    if store is None:
        pytest.skip("no live store reachable here")
    key = cfg.load_device_registers(cfg.devices[0])[0][0].key
    store[key] = entry
    al = tc.get("/api/fleet").json()["devices"][0]["alarms"]
    got = [(a["severity"], a["side"], a["limit"]) for a in al.get("active", [])]
    assert got == ([want] if want else []) and al["danger"] + al["warning"] == len(got)
    if want:
        assert (al["active"][0]["label"], al["active"][0]["value"], al["active"][0]["unit"]) == ("L1 voltage", value, "V")


@needs_tc
def test_status_says_when_a_read_last_failed(tmp_path):
    class C(_Client):
        def get_stats(self):
            return dict(super().get_stats(), failed_reads=4600, last_failure_ts=time.time() - 20)
    _cfg, tc = _app(tmp_path, C({"status": "ok"}))
    assert 19 <= tc.get("/api/status").json()["devices"][0]["last_failure_age_s"] <= 25


# ── labels ──────────────────────────────────────────────────────────────────
@needs_tc
def test_a_value_not_read_yet_has_its_label_on_the_dashboard(tmp_path):
    from multibus.catalog.display import display_of
    cfg, tc = _app(tmp_path, _Client({"status": "ok"}))
    reg = tc.app.state.template_registry
    seen = 0
    for tpl in reg.list():
        cfg.devices[0].template = tpl.id
        want = list((display_of(reg, cfg.devices[0]) or {}).get("hero") or [])[:3]
        labels = {(x.get("name") if isinstance(x, dict) else x.name): (x.get("label") if isinstance(x, dict) else x.label)
                  for x in list(tpl.registers) + list(tpl.calculated or [])}
        if not want or seen >= 5:
            continue
        for h in tc.get("/api/fleet").json()["devices"][0]["hero"]:
            if labels.get(h["name"]) not in (None, "", h["name"]):
                seen += 1
                assert h["value"] is None and h["label"] == labels[h["name"]], (tpl.id, h)
    assert seen >= 5
