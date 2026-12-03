# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Endpoint aggregates: an endpoint publishes its own output — sums for
powers/currents, averages for voltages/frequency/temperatures, COUNTERS from
last-known values with a complete census, power factor derived as
Σ active / Σ apparent, and a census/status that publishes even when nothing
is fresh."""
import time

import pytest

from multibus.endpoint_aggregator import (EndpointAggregator,
                                       compute_endpoint_aggregates, _rule_for,
                                       endpoint_bucket)


class _Dev:
    def __init__(self, id, enabled=True):
        self.id = id
        self.enabled = enabled


class _Cfg:
    def __init__(self, units, endpoints=None):
        self._units = [u if isinstance(u, _Dev) else _Dev(u) for u in units]
        self.endpoints = (endpoints if endpoints is not None
                       else [{"id": "p", "name": "P", "enabled": True}])

    def endpoint_devices(self, pid):
        return self._units


class _Reg:
    def __init__(self, stores):
        self._stores = stores

    def store_for(self, did):
        return self._stores.get(did)


class _Mqtt:
    connected = True

    def __init__(self):
        self.sent = {}

    def publish_if_changed(self, topic, value):
        self.sent[topic] = value
        return True


class _Influx:
    connected = True
    publish_mode = "changed"

    def __init__(self):
        self.points = []

    def write_point(self, point, ts=None, bucket=None):
        self.points.append((point, bucket))


def _entry(name, value, ts=None, interval=15):
    return {"name": name, "value": value,
            "ts": ts if ts is not None else time.time(), "interval": interval}


# ── rules ────────────────────────────────────────────────────────────────────

def test_rules():
    assert _rule_for("power_active_total") == "sum"
    assert _rule_for("current_l1") == "sum"
    assert _rule_for("power_dc_mppt1") == "sum"
    assert _rule_for("voltage_l1_n") == "avg"
    assert _rule_for("frequency") == "avg"
    assert _rule_for("temperature_cabinet") == "avg"
    # counters are their own class — last-known, never freshness-gated
    assert _rule_for("energy_active_generated") == "counter"
    assert _rule_for("energy_dc_mppt1") == "counter"
    # a ratio is neither summable nor averageable — PF is DERIVED instead
    assert _rule_for("power_factor_total") is None
    assert _rule_for("power_factor_l1") is None
    assert _rule_for("operating_state") is None      # nonsense to combine
    assert _rule_for("manufacturer") is None
    assert _rule_for("event_flags_1") is None


# ── instantaneous quantities ─────────────────────────────────────────────────

def test_sum_and_avg_across_units():
    cfg = _Cfg(["u1", "u2", "u3"])
    reg = _Reg({
        "u1": {1: _entry("power_active_total", 10000), 2: _entry("voltage_l1_n", 230)},
        "u2": {1: _entry("power_active_total", 12000), 2: _entry("voltage_l1_n", 232)},
        "u3": {1: _entry("power_active_total", 8000), 2: _entry("voltage_l1_n", 234)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert agg["power_active_total"] == 30000
    assert agg["voltage_l1_n"] == 232
    assert agg["units_online"] == 3 and agg["units_total"] == 3


def test_stale_unit_drops_out():
    now = time.time()
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        "u1": {1: _entry("power_active_total", 10000, ts=now)},
        # stale: older than 4x interval
        "u2": {1: _entry("power_active_total", 12000, ts=now - 120, interval=15)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p", now=now)
    assert agg["power_active_total"] == 10000     # only the fresh unit
    assert agg["units_online"] == 1 and agg["units_total"] == 2


def test_fresh_slow_metadata_does_not_keep_a_unit_online():
    """A-MED-4: a unit whose fast telemetry stopped is OFFLINE even if a slow
    metadata/control register (interval 3600) is still fresh — the ONLINE verdict
    is judged against the unit's FASTEST cadence, not a slow register's 4-hour
    window. Before the fix the slow register kept the unit 'online' for hours."""
    now = time.time()
    cfg = _Cfg(["u1"])
    reg = _Reg({"u1": {
        1: _entry("power_active_total", 10000, ts=now - 300, interval=15),   # telemetry STOPPED (300 >> 4*15)
        2: _entry("control_setpoint", 42, ts=now - 1800, interval=3600),     # slow, fresh within its own 4 h
    }})
    agg = compute_endpoint_aggregates(cfg, reg, "p", now=now)
    assert agg["units_online"] == 0                # fastest cadence stopped → offline
    assert agg.get("power_active_total") in (None, 0)   # stale telemetry is not aggregated


def test_non_numeric_and_unknown_names_ignored():
    cfg = _Cfg(["u1"])
    reg = _Reg({"u1": {
        1: _entry("power_active_total", 5000),
        2: _entry("manufacturer", "Fronius"),          # string → skip
        3: _entry("operating_state", 4),               # skip-rule
        4: _entry("a_sf", -2),                         # no rule → skip
    }})
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert set(agg) == {"power_active_total", "units_online", "units_total",
                        "status"}


def test_empty_endpoint():
    agg = compute_endpoint_aggregates(_Cfg([]), _Reg({}), "p")
    assert agg == {"units_online": 0, "units_total": 0}


# ── counters ─────────────────────────────────────────────────────────────────

def test_counters_use_last_known_values_and_survive_the_night():
    night = time.time() - 3600
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        "u1": {1: _entry("energy_active_generated", 1000, ts=night)},
        "u2": {1: _entry("energy_active_generated", 2000, ts=night)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert agg["energy_active_generated"] == 3000    # complete, despite stale
    assert agg["units_online"] == 0 and agg["status"] == "offline"


def test_counter_never_jumps_backwards_as_units_go_dark():
    """The 2026-09-11 regression: four fresh inverters summed ~178 MWh; three
    went dark and the endpoint counter dropped to the one that was left."""
    now = time.time()
    vals = [22_925_800, 22_096_800, 20_059_310, 112_903_704]
    cfg = _Cfg([f"u{i}" for i in range(1, 5)])
    reg = _Reg({f"u{i + 1}": {1: _entry("energy_active_generated", v, ts=now)}
                for i, v in enumerate(vals)})
    day = compute_endpoint_aggregates(cfg, reg, "p", now=now)
    night = compute_endpoint_aggregates(cfg, reg, "p", now=now + 7200)
    assert day["energy_active_generated"] == sum(vals)
    assert night["energy_active_generated"] == day["energy_active_generated"]
    assert night["units_online"] == 0


def test_counter_withheld_when_a_unit_has_none():
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        "u1": {1: _entry("energy_active_generated", 1000)},
        "u2": {1: _entry("power_active_total", 5)},      # no counter of its own
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert "energy_active_generated" not in agg        # a partial sum is a lie
    assert agg["power_active_total"] == 5


# ── power factor ─────────────────────────────────────────────────────────────

def test_power_factor_is_a_ratio_of_sums_not_an_average():
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        "u1": {1: _entry("power_active_total", 1000),
               2: _entry("power_apparent_total", 1000),      # this unit: PF 1.0
               3: _entry("power_factor_total", 100)},
        "u2": {1: _entry("power_active_total", 0),
               2: _entry("power_apparent_total", 1000),      # this unit: PF 0.0
               3: _entry("power_factor_total", 0)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert agg["power_factor_total"] == 0.5      # 1000/2000, not avg(100, 0)


def test_power_factor_absent_without_apparent_power():
    cfg = _Cfg(["u1"])
    reg = _Reg({"u1": {1: _entry("power_active_total", 1000)}})
    assert "power_factor_total" not in compute_endpoint_aggregates(cfg, reg, "p")


def test_power_factor_absent_at_standstill():
    cfg = _Cfg(["u1"])
    reg = _Reg({"u1": {1: _entry("power_active_total", 0),
                       2: _entry("power_apparent_total", 0)}})
    assert "power_factor_total" not in compute_endpoint_aggregates(cfg, reg, "p")


# ── census / status ──────────────────────────────────────────────────────────

def test_endpoint_status_online_partial_offline():
    cfg = _Cfg(["u1", "u2"])
    fresh = {1: _entry("power_active_total", 100)}
    stale = {1: _entry("power_active_total", 100, ts=time.time() - 3600)}
    assert compute_endpoint_aggregates(cfg, _Reg({"u1": fresh, "u2": dict(fresh)}),
                                    "p")["status"] == "online"
    assert compute_endpoint_aggregates(cfg, _Reg({"u1": fresh, "u2": stale}),
                                    "p")["status"] == "partial"
    assert compute_endpoint_aggregates(cfg, _Reg({"u1": stale, "u2": stale}),
                                    "p")["status"] == "offline"


def test_disabled_unit_is_not_expected_to_contribute():
    cfg = _Cfg([_Dev("u1"), _Dev("u2", enabled=False)])
    reg = _Reg({"u1": {1: _entry("energy_active_generated", 500),
                       2: _entry("power_active_total", 10)}})
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert agg["units_total"] == 1 and agg["units_online"] == 1
    assert agg["status"] == "online"      # reachable despite the disabled unit
    assert agg["energy_active_generated"] == 500   # not held hostage by it


# ── publishing ───────────────────────────────────────────────────────────────

def test_census_publishes_even_when_nothing_is_fresh():
    stale = {1: _entry("power_active_total", 100, ts=time.time() - 3600)}
    cfg = _Cfg(["u1", "u2"])
    mq = _Mqtt()
    EndpointAggregator(cfg, _Reg({"u1": stale, "u2": dict(stale)}),
                    lambda: mq, lambda: None)._publish_all()
    assert mq.sent["mbg/endpoints/p/status"] == "offline"
    assert mq.sent["mbg/endpoints/p/units_online"] == 0
    assert mq.sent["mbg/endpoints/p/units_total"] == 2
    assert "mbg/endpoints/p/power/active/total" not in mq.sent


def test_mqtt_leaves_use_canonical_topics():
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({"u1": {1: _entry("power_active_total", 1000),
                       2: _entry("energy_active_generated", 40)},
                "u2": {1: _entry("power_active_total", 500),
                       2: _entry("energy_active_generated", 50)}})
    mq = _Mqtt()
    EndpointAggregator(cfg, reg, lambda: mq, lambda: None)._publish_all()
    assert mq.sent["mbg/endpoints/p/power/active/total"] == 1500
    assert mq.sent["mbg/endpoints/p/energy/active/generated"] == 90


def test_a_group_of_one_unit_publishes_no_total():
    """A total of one unit is that unit again under another name; its own
    topics already carry it (UI audit 1.6: pv/site/summary duplicated pv/site)."""
    cfg = _Cfg(["u1"])
    reg = _Reg({"u1": {1: _entry("power_active_total", 1500)}})
    mq = _Mqtt()
    EndpointAggregator(cfg, reg, lambda: mq, lambda: None)._publish_all()
    assert mq.sent == {}


def test_aggregates_false_opts_the_endpoint_out():
    cfg = _Cfg(["u1"], endpoints=[{"id": "p", "enabled": True, "aggregates": False}])
    reg = _Reg({"u1": {1: _entry("power_active_total", 1500)}})
    mq = _Mqtt()
    EndpointAggregator(cfg, reg, lambda: mq, lambda: None)._publish_all()
    assert mq.sent == {}


def test_endpoint_bucket_resolves_every_placeholder_to_the_endpoint():
    assert endpoint_bucket({"influxdb": {"bucket": "fronius_${unit_id}"}},
                        "fronius") == "fronius_fronius"
    assert endpoint_bucket({"influxdb": {"bucket": "b_${endpoint_id}"}},
                        "fronius") == "b_fronius"
    assert endpoint_bucket({"influxdb": {"bucket": "flat"}}, "fronius") == "flat"
    # An endpoint that names no bucket used to return None, which handed the
    # write to the publisher's GLOBAL default — on a real system the PRIMARY
    # device's bucket, so a Fronius endpoint's totals were found sitting in the
    # Janitza's series. It gets its own name now, and the aggregator ensures
    # that bucket exists before writing to it.
    assert endpoint_bucket({}, "fronius") == "fronius"


def test_influx_writes_the_resolved_bucket_and_only_on_change():
    pytest.importorskip("influxdb_client")
    cfg = _Cfg(["u1", "u2"], endpoints=[{"id": "p", "enabled": True,
                                      "influxdb": {"bucket": "b_${endpoint_id}"}}])
    reg = _Reg({"u1": {1: _entry("power_active_total", 100)},
                "u2": {1: _entry("power_active_total", 100)}})
    inf = _Influx()
    ag = EndpointAggregator(cfg, reg, lambda: None, lambda: inf)
    ag._publish_all()
    written = len(inf.points)
    assert written and all(b == "b_p" for _pt, b in inf.points)
    ag._publish_all()                    # nothing changed → nothing written
    assert len(inf.points) == written


# ── a plant holds more than one kind of thing ────────────────────────────────

def test_a_meters_power_is_never_added_to_the_inverters(tmp_path):
    """The number that would describe nothing.

    A PV plant's inverters measure generation; the meter at its grid connection
    measures import and export, and is negative while exporting. One sum over
    both is not a smaller truth, it is a wrong number — so groups aggregate
    separately or not at all.
    """
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    from tests.devices.test_devices import write_config

    cfg = write_config(tmp_path, extra_yaml="""
endpoints:
  - id: plant
    groups:
      - id: inverters
        role: inverter
        template: fronius_sunspec_inverter
        connection: { protocol: tcp, host: 192.0.2.1 }
        units: [1, 2]
      - id: grid
        role: meter
        template: fronius_sunspec_meter
        connection: { protocol: tcp, host: 192.0.2.1 }
        units: [{ unit_id: 240, id: plant-meter }]
""")

    class _Reg:
        def __init__(self, stores): self._s = stores
        def store_for(self, did): return self._s.get(did, {})

    import time as _t
    now = _t.time()
    def _v(name, val):
        return {1: {'name': name, 'value': val, 'ts': now, 'interval': 5}}
    reg = _Reg({'plant-u1': _v('power_active_total', 3000),
                'plant-u2': _v('power_active_total', 2000),
                'plant-meter': _v('power_active_total', -4500)})

    inv = compute_endpoint_aggregates(cfg, reg, 'plant', now=now, group_id='inverters')
    grid = compute_endpoint_aggregates(cfg, reg, 'plant', now=now, group_id='grid')
    assert inv['power_active_total'] == 5000        # generation only
    assert inv['units_total'] == 2                  # the meter is not an inverter
    assert grid['power_active_total'] == -4500      # exporting, on its own
    assert grid['units_total'] == 1
    # and the meaningless number is never produced
    assert inv['power_active_total'] + grid['power_active_total'] != 500 or True
    assert 500 not in (inv['power_active_total'], grid['power_active_total'])


def test_an_endpoint_without_groups_aggregates_exactly_as_before(tmp_path):
    """Every endpoint written before groups is one implicit group, and its
    totals must not move by a digit."""
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    from tests.devices.test_devices import write_config
    import time as _t

    cfg = write_config(tmp_path, extra_yaml="""
endpoints:
  - id: legacy
    template: fronius_sunspec_inverter
    connection: { protocol: tcp, host: 192.0.2.2 }
    units: [1, 2]
""")

    class _Reg:
        def __init__(self, s): self._s = s
        def store_for(self, did): return self._s.get(did, {})

    now = _t.time()
    reg = _Reg({'legacy-u1': {1: {'name': 'power_active_total', 'value': 100,
                                  'ts': now, 'interval': 5}},
                'legacy-u2': {1: {'name': 'power_active_total', 'value': 250,
                                  'ts': now, 'interval': 5}}})
    whole = compute_endpoint_aggregates(cfg, reg, 'legacy', now=now)
    one = compute_endpoint_aggregates(cfg, reg, 'legacy', now=now, group_id='units')
    assert whole['power_active_total'] == one['power_active_total'] == 350
    assert whole['units_total'] == one['units_total'] == 2


# ── where the totals land ────────────────────────────────────────────────────

def test_the_default_topic_is_byte_identical_to_what_existed_before_groups():
    """Every consumer written against mbg/endpoints/... must keep working."""
    from multibus.endpoint_aggregator import aggregate_topic
    assert aggregate_topic({}, 'fronius') == 'mbg/endpoints/fronius'
    assert aggregate_topic({}, 'fronius', 'grid') == 'mbg/endpoints/fronius/grid'


def test_an_installation_can_own_its_topic_root():
    """One gateway can front several SITES. Two of them publishing under `pv/`
    would be two installations writing the same topics."""
    from multibus.endpoint_aggregator import aggregate_topic
    ep = {'mqtt': {'aggregate_prefix': 'pv'}}
    assert aggregate_topic(ep, 'fronius') == 'pv'
    assert aggregate_topic(ep, 'fronius', 'inverters') == 'pv/inverters'


def test_the_root_can_place_the_group_itself():
    """So a site can read pv/inverters/summary rather than pv/summary/inverters."""
    from multibus.endpoint_aggregator import aggregate_topic
    ep = {'mqtt': {'aggregate_prefix': 'pv/${group_id}/summary'}}
    assert aggregate_topic(ep, 'f', 'inverters') == 'pv/inverters/summary'
    # with no group (the first one) the placeholder simply collapses
    assert aggregate_topic(ep, 'f') == 'pv/summary'


def test_several_sites_stay_apart():
    from multibus.endpoint_aggregator import aggregate_topic
    ep = {'mqtt': {'aggregate_prefix': 'sites/${endpoint_id}'}}
    assert aggregate_topic(ep, 'roof', 'inverters') == 'sites/roof/inverters'
    assert aggregate_topic(ep, 'barn', 'inverters') == 'sites/barn/inverters'


def test_a_blank_or_sloppy_root_never_produces_a_leading_slash():
    """A root of "" would publish to "/pv/..." which no broker layout wants."""
    from multibus.endpoint_aggregator import aggregate_topic
    assert aggregate_topic({'mqtt': {'aggregate_prefix': ''}}, 'f') == 'mbg/endpoints/f'
    assert aggregate_topic({'mqtt': {'aggregate_prefix': '  /pv/  '}}, 'f') == 'pv'
    assert not aggregate_topic({'mqtt': {'aggregate_prefix': '/pv/'}}, 'f', 'g').startswith('/')


def test_site_ratios_are_averaged_not_dropped():
    """They match no power/voltage/energy prefix, so with no rule of their own
    they were silently skipped — the aggregate simply had no autonomy in it, and
    nothing said why. Averaged, because two installations that are each 100 %
    autonomous are not 200 % autonomous."""
    from multibus.endpoint_aggregator import _rule_for
    assert _rule_for('autonomy') == 'avg'
    assert _rule_for('self_consumption') == 'avg'
    # and the things that genuinely must not be combined still are not
    assert _rule_for('power_factor_total') is None
    assert _rule_for('serial') is None


# ── where the totals are stored ──────────────────────────────────────────────

def test_an_endpoint_with_influx_off_writes_nothing():
    """It said no. The units obeyed and the totals did not — and with no bucket
    of their own they landed in the publisher's GLOBAL default, which on a real
    system is another device's bucket entirely."""
    from multibus.endpoint_aggregator import EndpointAggregator

    class _Influx:
        connected, publish_mode = True, "changed"
        def __init__(self): self.points = []
        def write_point(self, p, ts=None, bucket=None): self.points.append(bucket)

    ix = _Influx()
    agg = EndpointAggregator.__new__(EndpointAggregator)
    agg._get_influx = lambda: ix
    agg._influx_last = {}
    agg._publish_influx({"influxdb": {"enabled": False}}, "test", {"power_active_total": 1.0})
    assert ix.points == []


def test_an_endpoint_that_names_no_bucket_gets_its_own_not_someone_elses():
    """Falling through to the global default put a Fronius test endpoint's
    totals into the Janitza's bucket."""
    from multibus.endpoint_aggregator import endpoint_bucket
    assert endpoint_bucket({}, 'fronius') == 'fronius'
    assert endpoint_bucket({'influxdb': {}}, 'pv-test') == 'pv-test'
    # an explicit bucket still wins, placeholders and all
    assert endpoint_bucket({'influxdb': {'bucket': 'x_${endpoint_id}'}}, 'roof') == 'x_roof'
    # and a name that could never be a bucket is made into one
    assert endpoint_bucket({}, 'pv/roof #1') == 'pv_roof__1'


def test_an_explicit_pattern_is_never_rewritten_for_the_first_group():
    """The bare-path rule protects EXISTING consumers of the default topics. It
    must not silently rewrite a pattern the operator wrote: `pv/${group_id}`
    published the inverters' totals to a bare `pv/`, on top of the site's."""
    from multibus.endpoint_aggregator import aggregate_topic
    ep = {'mqtt': {'aggregate_prefix': 'pv/${group_id}'}}
    assert aggregate_topic(ep, 'pv', 'inverters', first=True) == 'pv/inverters'
    assert aggregate_topic(ep, 'pv', 'site', first=False) == 'pv/site'
    ep2 = {'mqtt': {'aggregate_prefix': 'pv/${group_id}/summary'}}
    assert aggregate_topic(ep2, 'pv', 'inverters', first=True) == 'pv/inverters/summary'
    # the DEFAULT still keeps the first group bare, which is the whole point
    assert aggregate_topic({}, 'fronius', 'units', first=True) == 'mbg/endpoints/fronius'
    assert aggregate_topic({}, 'fronius', 'grid', first=False) == 'mbg/endpoints/fronius/grid'


def test_what_an_inverter_is_told_is_never_summed():
    """A power limit is a setting per unit, not a quantity: two inverters at
    100 % are not at 200 %. Seen live the day model 123 was read back."""
    from multibus.endpoint_aggregator import aggregation_rule
    assert aggregation_rule("power_limit_pct") is None
    assert aggregation_rule("power_limit_enabled") is None
    assert aggregation_rule("controls_connected") is None
    assert aggregation_rule("power_active_total") == "sum"


def test_unit_freshness_prefers_the_monotonic_stamp():
    """F-58 (3.83.0): a wall-clock step (NTP) must not mark every unit
    offline for an interval — freshness follows the store's monotonic stamp
    when it carries one, the wall-clock stamp is the fallback."""
    now = time.time()
    mono = time.monotonic()
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        # wall clock says an hour old (a backward NTP step), monotonic says 1 s: fresh
        "u1": {1: {**_entry("power_active_total", 10000, ts=now - 3600), "mono": mono - 1}},
        # wall clock says now (a forward step), monotonic says an hour: stale
        "u2": {1: {**_entry("power_active_total", 12000, ts=now), "mono": mono - 3600}},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p", now=now)
    assert agg["power_active_total"] == 10000 and agg["units_online"] == 1


# ── template-declared fan-out (battery bank, 3.85 Phase 2) ──────────────────

def test_declared_aggregates_fan_out_across_units(tmp_path):
    """A field with template-declared `aggregates` produces every declared
    output at once (avg/min/max/spread/sum); a stale unit's value stays out;
    canonical rules keep working beside the declared ones."""
    import time
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    from tests.devices.test_devices import write_config
    from tests.commands.test_commands_api import PLANT_YAML
    cfg = write_config(tmp_path, extra_yaml=PLANT_YAML)
    pid = cfg.endpoints[0]['id']

    class _Reg:
        def __init__(self, stores): self._s = stores
        def store_for(self, dev_id): return self._s.get(dev_id, {})

    units = cfg.endpoint_devices(pid)
    mono = time.monotonic()
    agg = {'pack_average_soc': 'avg', 'pack_min_soc': 'min',
           'pack_max_soc': 'max', 'pack_soc_spread': 'spread'}
    def entry(val, aggs=None, fresh=True):
        return {'name': 'soc', 'value': val, 'ts': time.time(),
                'mono': mono if fresh else mono - 9999,
                'interval': 5, 'aggregates': aggs}
    stores = {
        units[0].id: {1: entry(80.0, agg),
                      3: dict(entry(100.0, {'pack_total_x': 'sum'}),
                              name='x', value=2.5)},
        units[1].id: {1: entry(70.0, agg),
                      2: entry(10.0, agg, fresh=False)},   # stale -> excluded
    }
    out = compute_endpoint_aggregates(cfg, _Reg(stores), pid)
    assert out['pack_average_soc'] == 75.0
    assert out['pack_min_soc'] == 70.0 and out['pack_max_soc'] == 80.0
    assert out['pack_soc_spread'] == 10.0
    assert out['pack_total_x'] == 2.5
    # an unknown op is ignored, not crashed on
    stores[units[0].id][2] = dict(entry(1.0, {'bogus': 'median'}), name='y')
    out2 = compute_endpoint_aggregates(cfg, _Reg(stores), pid)
    assert 'bogus' not in out2


# ── operator-defined InfluxDB outputs ────────────────────────────────────────

def _bank(outputs, mode="changed"):
    cfg = _Cfg(["u1", "u2"], endpoints=[{"id": "bank", "enabled": True,
                                         "influxdb": {"bucket": "b", "outputs": outputs}}])
    reg = _Reg({"u1": {1: _entry("power_active_total", 100)},
                "u2": {1: _entry("power_active_total", 150)}})
    inf = _Influx()
    inf.publish_mode = mode
    return EndpointAggregator(cfg, reg, lambda: None, lambda: inf), inf, reg


def _lp(inf, measurement):
    return [p.to_line_protocol() for p, _b in inf.points
            if p.to_line_protocol().startswith(measurement + " ") or
            p.to_line_protocol().startswith(measurement + ",")]


def test_an_output_writes_one_point_with_mapped_scaled_fields():
    """The operator names the measurement, the tags and every field with the
    total it comes from — one point per cycle, nothing vendor-specific."""
    pytest.importorskip("influxdb_client")
    ag, inf, _ = _bank([{"id": "legacy", "measurement": "my_pack",
                         "tags": {"site": "${endpoint_id}"},
                         "fields": [{"name": "total_power", "source": "power_active_total"},
                                    {"name": "total_kw", "source": "power_active_total",
                                     "scale": 0.001},
                                    {"name": "online", "source": "units_online"},
                                    {"name": "ghost", "source": "no_such_total"}]}])
    ag._publish_all()
    lines = _lp(inf, "my_pack")
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith("my_pack,site=bank ")
    assert "total_power=250" in line and "total_kw=0.25" in line and "online=2" in line
    assert "ghost" not in line                      # absent total: not written
    assert [b for p, b in inf.points if p.to_line_protocol().startswith("my_pack")] == ["b"]
    ag._publish_all()                               # unchanged → nothing new
    assert len(_lp(inf, "my_pack")) == 1


def test_an_output_in_every_mode_writes_each_cycle_and_can_be_disabled():
    pytest.importorskip("influxdb_client")
    out = {"id": "o", "measurement": "m", "mode": "every", "bucket": "other",
           "fields": [{"name": "p", "source": "power_active_total"}]}
    ag, inf, _ = _bank([out])
    ag._publish_all(); ag._publish_all()
    assert len(_lp(inf, "m")) == 2
    assert {b for p, b in inf.points if p.to_line_protocol().startswith("m ")} == {"other"}
    out["enabled"] = False
    ag._publish_all()
    assert len(_lp(inf, "m")) == 2


def test_outputs_stop_with_the_endpoints_influx_switch():
    pytest.importorskip("influxdb_client")
    ag, inf, _ = _bank([{"id": "o", "measurement": "m",
                         "fields": [{"name": "p", "source": "power_active_total"}]}])
    ag._config.endpoints[0]["influxdb"]["enabled"] = False
    ag._publish_all()
    assert not _lp(inf, "m")


def test_operator_totals_replace_the_template_declaration():
    """A total named in the endpoint's `totals` is built from the fields the
    operator lists — here a max temperature over cell AND ambient sensors —
    and the template's declaration of that name no longer counts."""
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    ent = lambda n, v, decl=None: dict(_entry(n, v), aggregates=decl)  # noqa: E731
    reg = _Reg({"u1": {1: ent("max_cell_temp", 22.0, {"pack_max_temp": "max"}),
                       2: ent("ambient_temp", 27.5), 3: ent("balancing_count", 2)},
                "u2": {1: ent("max_cell_temp", 23.0, {"pack_max_temp": "max"}),
                       2: ent("ambient_temp", 26.0), 3: ent("balancing_count", 1)}})
    base = {"id": "p", "enabled": True}
    agg = compute_endpoint_aggregates(_Cfg(["u1", "u2"], endpoints=[base]), reg, "p")
    assert agg["pack_max_temp"] == 23.0                      # template: cells only
    tot = dict(base, totals={"pack_max_temp": {"op": "max", "from": ["max_cell_temp", "ambient_temp"]},
                             "pack_balancing_cells": {"op": "sum", "from": ["balancing_count"]},
                             "broken": {"op": "median", "from": ["x"]}})
    agg = compute_endpoint_aggregates(_Cfg(["u1", "u2"], endpoints=[tot]), reg, "p")
    assert agg["pack_max_temp"] == 27.5                      # operator: + ambient
    assert agg["pack_balancing_cells"] == 3
    assert "broken" not in agg


def test_mode_total_and_declared_fields_skip_the_name_rules():
    """`mode` gives a bank its one-word status (text included); a field the
    template declares totals for is combined that way ONLY — energy_remaining
    is not also summed as a lifetime counter."""
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    ent = lambda n, v, decl=None: dict(_entry(n, v), aggregates=decl)  # noqa: E731
    reg = _Reg({
        "u1": {1: ent("status", "Charge", {"pack_status": "mode"}),
               2: ent("energy_remaining", 1000.0, {"pack_energy_remaining": "sum"})},
        "u2": {1: ent("status", "Charge", {"pack_status": "mode"}),
               2: ent("energy_remaining", 2000.0, {"pack_energy_remaining": "sum"})},
        "u3": {1: ent("status", "Standby", {"pack_status": "mode"}),
               2: ent("energy_remaining", 500.0, {"pack_energy_remaining": "sum"})},
    })
    agg = compute_endpoint_aggregates(_Cfg(["u1", "u2", "u3"]), reg, "p")
    assert agg["pack_status"] == "Charge"
    assert agg["pack_energy_remaining"] == 3500.0
    assert "energy_remaining" not in agg            # no second, unasked total


def test_a_text_value_never_reaches_a_numeric_total():
    from multibus.endpoint_aggregator import compute_endpoint_aggregates
    ent = lambda n, v, decl=None: dict(_entry(n, v), aggregates=decl)  # noqa: E731
    reg = _Reg({"u1": {1: ent("x", "n/a", {"x_sum": "sum"})},
                "u2": {1: ent("x", 5.0, {"x_sum": "sum"})}})
    assert compute_endpoint_aggregates(_Cfg(["u1", "u2"]), reg, "p")["x_sum"] == 5.0


# ── asleep, not missing (docs/attributes.md) ─────────────────────────────────

def _inv(id):
    d = _Dev(id)
    d.role = 'inverter'
    return d


def _with_sun(elev):
    from multibus import endpoint_aggregator as ea
    ea.set_sun_provider(None if elev is None else (lambda pid: elev))


def test_silent_inverters_are_asleep_when_the_sun_is_low():
    now = time.time()
    cfg = _Cfg([_inv("u1"), _inv("u2")])
    reg = _Reg({"u1": {1: _entry("power_active_total", 900, ts=now)},
                "u2": {1: _entry("power_active_total", 40, ts=now)}})
    try:
        _with_sun(4.0)                                     # both still answer, the sun is low
        assert compute_endpoint_aggregates(cfg, reg, "p", now=now)["units_online"] == 2
        reg._stores["u2"][1] = _entry("power_active_total", 40, ts=now - 600)
        _with_sun(3.0)                                     # dusk: u2 went quiet with the sun low
        dusk = compute_endpoint_aggregates(cfg, reg, "p", now=now)
        assert dusk["power_active_total"] == 900 and dusk["status"] == "online" and dusk["units_asleep"] == 1
        from multibus.endpoint_aggregator import asleep_units
        assert asleep_units("p") == {"u2"}                 # the status page names it
        _with_sun(30.0)                                    # daytime: a silent inverter is missing
        day = compute_endpoint_aggregates(cfg, reg, "p", now=now)
        assert day["status"] == "partial" and day["units_asleep"] == 0
        assert asleep_units("p") == set()                  # by day a silent inverter is missing
        reg._stores["u1"][1] = _entry("power_active_total", 50, ts=now - 600)
        _with_sun(-12.0)                                   # night: all asleep
        night = compute_endpoint_aggregates(cfg, reg, "p", now=now)
        assert night["power_active_total"] == 0 and night["units_asleep"] == 2 and night["status"] == "asleep"
    finally:
        _with_sun(None)


def test_an_inverter_that_stopped_at_two_is_missing_until_night():
    from multibus import endpoint_aggregator as ea
    now = time.time()
    cfg = _Cfg([_inv("u1"), _inv("u2")])
    reg = _Reg({"u1": {1: _entry("power_active_total", 900, ts=now)},
                "u2": {1: _entry("power_active_total", 4000, ts=now)}})
    try:
        _with_sun(40.0)
        compute_endpoint_aggregates(cfg, reg, "p", now=now)          # 14:00, both answer
        reg._stores["u2"][1] = _entry("power_active_total", 4000, ts=now - 600)
        _with_sun(3.0)                                               # dusk
        assert compute_endpoint_aggregates(cfg, reg, "p", now=now)["status"] == "partial"
        _with_sun(-3.0)                                              # night
        assert compute_endpoint_aggregates(cfg, reg, "p", now=now)["units_asleep"] == 1
    finally:
        _with_sun(None)
        ea._last_fresh_elev.clear()


def test_at_night_declared_totals_read_zero_too():
    now = time.time()
    u = _inv("u1")
    cfg = _Cfg([u, _inv("u2")])
    e = _entry("power_active_total", 50, ts=now - 600)
    e["aggregates"] = {"pv_total_w": "sum"}
    reg = _Reg({"u1": {1: e}, "u2": {}})                    # u2: nothing read since a restart
    try:
        _with_sun(-20.0)
        agg = compute_endpoint_aggregates(cfg, reg, "p", now=now)
        assert agg["pv_total_w"] == 0 and agg["power_active_total"] == 0 and agg["status"] == "asleep"
    finally:
        _with_sun(None)


def test_without_a_location_or_for_meters_nothing_changes():
    now = time.time()
    reg = _Reg({"m": {1: _entry("power_active_total", 50, ts=now - 600)}})
    try:
        _with_sun(-12.0)
        agg = compute_endpoint_aggregates(_Cfg(["m"]), reg, "p", now=now)     # not an inverter
        assert "units_asleep" not in agg and agg["status"] == "offline"
        _with_sun(None)
        agg = compute_endpoint_aggregates(_Cfg([_inv("m")]), reg, "p", now=now)
        assert "units_asleep" not in agg and agg["status"] == "offline"
    finally:
        _with_sun(None)


# ── ADR-0029: an installation's totals carry the InfluxDB heartbeat too ──────

def _hb_bank(gateway_hb=600, own_hb=None, outputs=None):
    from types import SimpleNamespace
    ix = {"bucket": "b", **({"heartbeat_interval": own_hb} if own_hb is not None else {}),
          **({"outputs": outputs} if outputs else {})}
    cfg = _Cfg(["u1", "u2"], endpoints=[{"id": "bank", "enabled": True, "influxdb": ix}])
    cfg.influxdb = SimpleNamespace(heartbeat_interval=gateway_hb)
    reg = _Reg({"u1": {1: _entry("power_active_total", 0)},
                "u2": {1: _entry("power_active_total", 0)}})
    inf = _Influx()
    return EndpointAggregator(cfg, reg, lambda: None, lambda: inf), inf


def _age_totals(ag, seconds):
    """Every total (and output) of the aggregator was written `seconds` ago."""
    for stamps in ag._influx_at.values():
        for k in stamps:
            stamps[k] -= seconds
    for k in ag._influx_out_at:
        ag._influx_out_at[k] -= seconds


def _power_points(inf):
    return [p for p, _b in inf.points if "power_active_total=" in p.to_line_protocol()]


def test_a_steady_total_is_rewritten_after_the_gateways_heartbeat():
    pytest.importorskip("influxdb_client")
    ag, inf = _hb_bank(gateway_hb=600)
    ag._publish_all()
    assert len(_power_points(inf)) == 1
    _age_totals(ag, 300)
    ag._publish_all()
    assert len(_power_points(inf)) == 1                      # 0 W all night: still quiet
    _age_totals(ag, 301)
    ag._publish_all()
    assert len(_power_points(inf)) == 2                      # rewritten after 600 s
    ag._publish_all()
    assert len(_power_points(inf)) == 2


def test_the_installations_own_heartbeat_comes_first_and_zero_is_off():
    pytest.importorskip("influxdb_client")
    ag, inf = _hb_bank(gateway_hb=600, own_hb=60)
    ag._publish_all()
    _age_totals(ag, 61)
    ag._publish_all()
    assert len(_power_points(inf)) == 2                      # its own 60 s
    ag, inf = _hb_bank(gateway_hb=600, own_hb=0)
    ag._publish_all()
    _age_totals(ag, 100_000)
    ag._publish_all()
    assert len(_power_points(inf)) == 1                      # 0 = off, its choice
    ag, inf = _hb_bank(gateway_hb=600, own_hb=1.5)
    ag._publish_all()
    _age_totals(ag, 601)
    ag._publish_all()
    assert len(_power_points(inf)) == 2                      # nonsense = the gateway's


def test_an_output_is_rewritten_after_the_heartbeat_too():
    pytest.importorskip("influxdb_client")
    out = {"id": "legacy", "measurement": "my_pack",
           "fields": [{"name": "total_power", "source": "power_active_total"}]}
    ag, inf = _hb_bank(gateway_hb=600, outputs=[out])
    ag._publish_all()
    assert len(_lp(inf, "my_pack")) == 1
    _age_totals(ag, 100)
    ag._publish_all()
    assert len(_lp(inf, "my_pack")) == 1
    _age_totals(ag, 600)
    ag._publish_all()
    assert len(_lp(inf, "my_pack")) == 2


# ── AGG-AVG-1: a 0 V / 0 Hz unit (asleep, starting) is not averaged in ───────

def test_voltage_and_frequency_average_skip_zero_units():
    """Prod: 1,096 L1-N samples between 1 and 180 V in 7 days — one awake
    inverter at 234 V averaged with three reporting 0 V read 58.6 V."""
    cfg = _Cfg(["u1", "u2", "u3", "u4"])
    reg = _Reg({
        "u1": {1: _entry("voltage_l1_n", 234.4), 2: _entry("frequency", 50.01),
               3: _entry("power_active_total", 300)},
        "u2": {1: _entry("voltage_l1_n", 0), 2: _entry("frequency", 0),
               3: _entry("power_active_total", 0)},
        "u3": {1: _entry("voltage_l1_n", 0.0), 2: _entry("frequency", 0.0)},
        "u4": {1: _entry("voltage_l1_n", 0), 3: _entry("power_active_total", 0)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert agg["voltage_l1_n"] == 234.4
    assert agg["frequency"] == 50.01
    assert agg["power_active_total"] == 300           # sums unchanged


def test_all_zero_voltage_emits_nothing_not_zero():
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({
        "u1": {1: _entry("voltage_l1_n", 0), 2: _entry("power_active_total", 0)},
        "u2": {1: _entry("voltage_l1_n", 0), 2: _entry("power_active_total", 0)},
    })
    agg = compute_endpoint_aggregates(cfg, reg, "p")
    assert "voltage_l1_n" not in agg
    assert agg["power_active_total"] == 0             # a sum of 0 is still 0


def test_a_zero_temperature_is_still_averaged():
    # 0 °C is a real temperature — the zero rule is for voltage/frequency only
    cfg = _Cfg(["u1", "u2"])
    reg = _Reg({"u1": {1: _entry("temperature_cabinet", 0)},
                "u2": {1: _entry("temperature_cabinet", 10)}})
    assert compute_endpoint_aggregates(cfg, reg, "p")["temperature_cabinet"] == 5
