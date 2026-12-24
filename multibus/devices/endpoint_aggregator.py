# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Endpoint-level aggregates — an endpoint is a real entity, so it publishes its own
output like any device.

For every enabled endpoint, its units' values are combined by canonical-name rule
and published:

- MQTT under ``mbg/endpoints/<endpoint_id>/<canonical topic>`` (the entity-typed
  namespace next to ``mbg/devices/…``), plus ``units_online`` / ``units_total``
  / ``status``;
- InfluxDB into the endpoint's bucket, SAME canonical measurements/fields as the
  units, tagged ``device=<endpoint_id>`` + ``aggregate=endpoint`` — a dashboard reads
  endpoint totals exactly like it reads a device, filtered by tag.

Three rules, because three kinds of quantity behave differently:

* **instantaneous SUM** — ``power_*`` (bar power factor) and ``current_*``.
  Freshness-gated: a unit contributes only values younger than 4× their poll
  cadence (60 s floor). A stalled unit silently drops out instead of freezing
  the total; its production genuinely IS unknown, and ``units_online`` says how
  many are contributing so a consumer can tell a partial total apart.
* **instantaneous AVG** — ``voltage_*``, ``frequency``, ``temperature_*``. Same
  freshness gate, and only over units that are online; a unit reporting 0 V /
  0 Hz (asleep, starting) is left out of the voltage/frequency average, and
  when no unit is left the field is not emitted at all (AGG-AVG-1).
* **COUNTERS** — ``energy_*``. Last-known value at ANY age, and published only
  when EVERY expected unit has one. A sleeping inverter still holds its lifetime
  energy: dropping it from the sum makes the endpoint counter jump BACKWARDS, which
  poisons every ``increase()`` / derivative downstream (an evening of 4 units
  reporting 178 MWh became 113 MWh the moment three of them went dark). An
  incomplete sum is a lie, so a missing unit withholds the leaf entirely and the
  retained topic keeps the last COMPLETE total.

``power_factor_total`` is never an average of ratios — averaging would weight a
1 kW inverter like a 20 kW one. It is derived as Σ active / Σ apparent, the only
definition that survives units of different size. (Until the Fronius templates
normalize PF to a fraction, a unit's own ``power_factor/total`` is still the raw
SunSpec ±100 while the endpoint's is a true ±1 — see
the Fronius migration plan (operator notes), phase P3.)

**Asleep, not missing** (docs/attributes.md). An inverter that is silent while
the sun at its installation is below ``ASLEEP_BELOW_DEG`` is asleep, provided
it went quiet with the sun already that low (or it is night, under −1°):
- its power and current count as 0, and so does every total that sums them
  (a template's or the operator's);
- it is counted in ``units_asleep`` and does not make the installation
  ``partial``.

An inverter that stopped at 14:00 stays missing until night, even when dusk
comes. At night, with every inverter asleep, the power reads 0 and
``status`` is ``asleep``. Only units whose group role is ``inverter``, and
only where the installation (or the plant) has a location; without one,
nothing changes.

``units_online`` / ``units_total`` / ``status`` publish on EVERY cycle,
including the one where nothing is fresh: an endpoint that never says ``offline``
leaves its consumers unable to tell a dark endpoint from a dead gateway.

Opt-out per endpoint with ``aggregates: false`` in the ``endpoints:`` entry.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from multibus.core import role as gateway_role
from multibus.core import sun as _sun
from multibus.catalog.canonical_fields import mqtt_topic_for
from multibus.catalog.device_types import role_is

logger = logging.getLogger(__name__)

# Monotonic counters — combined from last-known values, never freshness-gated.
_COUNTER_PREFIXES = ("energy_",)
ASLEEP_BELOW_DEG = _sun.ASLEEP_BELOW_DEG
NIGHT_BELOW_DEG = _sun.NIGHT_BELOW_DEG
_sun_elevation = None        # (endpoint id) -> the sun's elevation there, or None
_last_fresh_elev: Dict[str, float] = {}     # unit → the sun's elevation when it last answered
# which units the last computation of an endpoint counted asleep, keyed by
# (endpoint, group): the status page names them, the totals only count them
_asleep_ids: Dict[Tuple[str, Optional[str]], frozenset] = {}


# each installation's last totals (its first group), for formulas and rules
# that read `battery-bank.pack_average_soc`: (totals, wall, monotonic, interval)
_latest_totals: Dict[str, Tuple[Dict[str, Any], float, float, float]] = {}


def latest_totals(endpoint_id: str):
    """An installation's totals as the aggregator last computed them, or None."""
    return _latest_totals.get(endpoint_id)


def asleep_units(endpoint_id: str, group_id: Optional[str] = None) -> frozenset:
    """The ids of the units the last computation counted asleep."""
    return _asleep_ids.get((endpoint_id, group_id), frozenset())


def set_sun_provider(fn) -> None:
    """How the aggregator learns the sun's height at an installation (the
    asset attributes' location). None: no asleep handling."""
    global _sun_elevation
    _sun_elevation = fn
    _sun.set_place_provider(fn)        # the device alerts read the same place (sun_sleep)



def sun_at(place: str) -> Optional[float]:
    """The sun's height at a device or an installation, or None (no location)."""
    try:
        return _sun_elevation(place) if _sun_elevation is not None else None
    except Exception:  # noqa: BLE001 — no place, no sun
        return None


_SUM_PREFIXES = ("power_", "current_")
# Site ratios (autonomy, self-consumption) are averaged rather than summed: two
# installations that are each 100 % autonomous are not 200 % autonomous. A site
# group holds ONE unit, where averaging is simply passthrough — but the rule has
# to be right for the day someone groups two sites together, and "no rule at
# all" silently dropped them, which is how they went missing the first time.
_AVG_PREFIXES = ("voltage_", "frequency", "temperature_",
                 "autonomy", "self_consumption")
# AGG-AVG-1: grid quantities a unit reports as 0 when it is asleep, starting
# or disconnected — 0 V / 0 Hz is "not measuring", never a value to average
# (one inverter at 234 V with three at 0 V read 58.6 V at dawn). Such members
# are left out of the average; all of them out → no value at all, not 0.
# (0 °C, 0 % autonomy are real values, so the rule is for these two only.)
_AVG_SKIP_ZERO_PREFIXES = ("voltage_", "frequency")
# Names that would be nonsense to combine: identity strings, status codes, event
# bitfields, plumbing — plus power factor, which is DERIVED from the summed
# powers instead (a ratio is neither summable nor meaningfully averageable).
_SKIP_PREFIXES = ("operating_state", "vendor_state", "event_", "vendor_event_",
                  "manufacturer", "model", "serial", "mppt_modules",
                  "power_factor",
                  # what an inverter is TOLD (model 123) is a setting per unit:
                  # summing two 100 % limits into "200 %" describes nothing
                  "power_limit_", "controls_")

# Census/status keys — not measurements: they bypass the canonical topic map and
# (for the text one) the InfluxDB path.
_META = ("units_online", "units_total", "units_asleep", "status")


def _rule_for(name: str) -> Optional[str]:
    """``"sum"`` | ``"avg"`` | ``"counter"`` | None (do not aggregate)."""
    n = name.lower()
    # SKIP first: power_factor_* is more specific than the power_* SUM prefix
    if n.startswith(_SKIP_PREFIXES):
        return None
    if n.startswith(_COUNTER_PREFIXES):
        return "counter"
    if n.startswith(_AVG_PREFIXES):
        return "avg"
    if n.startswith(_SUM_PREFIXES):
        return "sum"
    return None


def aggregation_rule(name: str) -> Optional[str]:
    """How a canonical field combines across an endpoint's units: ``sum`` | ``avg``
    | ``counter`` | None (not aggregated). Public because the history picker
    needs to know which of a unit's series an endpoint actually republishes."""
    return _rule_for(name)


def _derive_power_factor(out: Dict[str, Any]) -> Optional[float]:
    """An endpoint's power factor is Σ active / Σ apparent. None when the endpoint has
    no apparent power (register not selected) or stands still (Σ apparent 0)."""
    p, s = out.get("power_active_total"), out.get("power_apparent_total")
    if not isinstance(p, (int, float)) or isinstance(p, bool):
        return None
    if not isinstance(s, (int, float)) or isinstance(s, bool) or not s:
        return None
    return round(max(-1.0, min(1.0, p / s)), 4)


_OPS = ("sum", "avg", "min", "max", "spread", "mode")
# ops that take numbers; ``mode`` (the most common value) also takes text — a
# bank's one-word status is the packs' majority status


def _mode(vals):
    counts: Dict[Any, int] = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    # most common; a tie goes to the value seen first (stable, no flapping by order)
    return max(counts.items(), key=lambda kv: (kv[1], -vals.index(kv[0])))[0]


def endpoint_totals(config, endpoint_id: str) -> Dict[str, Dict[str, Any]]:
    """The endpoint's operator-defined totals, normalized:
    ``{name: {"op": op, "from": [field, ...]}}``. Malformed entries are skipped
    (the API refuses them; a hand edit must not take the publisher down)."""
    getraw = getattr(config, "get_raw_endpoint", None)
    raw = (getraw(endpoint_id) if callable(getraw) else None) or next(
        (p for p in (getattr(config, "endpoints", None) or [])
         if isinstance(p, dict) and p.get("id") == endpoint_id), None) or {}
    out: Dict[str, Dict[str, Any]] = {}
    for name, t in (raw.get("totals") or {}).items():
        if not isinstance(t, dict) or t.get("op") not in _OPS:
            continue
        src = [str(x) for x in (t.get("from") or []) if str(x).strip()]
        if src:
            out[str(name)] = {"op": t["op"], "from": src}
    return out


def compute_endpoint_aggregates(config, registry, endpoint_id: str,
                             now: Optional[float] = None,
                             group_id: Optional[str] = None) -> Dict[str, Any]:
    """Pure computation: ``{name: value}`` for one endpoint from its units' live
    stores, plus ``units_online`` / ``units_total`` / ``status``. Shared by the
    publisher thread and the ``/api/endpoints`` endpoint.

    ``units_total`` counts the units EXPECTED to contribute (the enabled ones) —
    the denominator of "how many are producing", not the configuration census
    the UI lists. A disabled unit is excluded everywhere: it must not hold the
    endpoint's counters hostage, nor make ``status`` unreachable from ``online``.

    ``group_id`` restricts the sum to ONE group of the endpoint, and it must be
    used whenever an endpoint holds more than one kind of thing. A PV plant
    holds inverters and the meter at its grid connection: their active powers
    have opposite meanings — generation against import/export — and adding them
    would produce a number that describes nothing. Groups aggregate separately
    or not at all.
    """
    now = now if now is not None else time.time()
    now_mono = time.monotonic()
    expected = [d for d in config.endpoint_devices(endpoint_id)
                if getattr(d, "enabled", True)
                and (group_id is None
                     or (getattr(d, "group_id", "") or "units") == group_id)]
    fresh: Dict[str, List[float]] = {}
    counters: Dict[str, List[float]] = {}
    # template-declared fan-out: {output_name: (op, [unit values])} — how a
    # vendor's fields combine across a bank/farm (soc -> pack_average_soc avg,
    # pack_min_soc min, ... all at once). Ops: sum|avg|min|max|spread.
    declared: Dict[str, Tuple[str, List[Any]]] = {}
    # The operator's own totals (endpoint ``totals:``) — {name: {op, from}}.
    # A total named here REPLACES the template's declaration of the same name
    # (what a bank's max temperature is made of is the operator's call), and
    # may be built from any of the units' fields.
    totals = endpoint_totals(config, endpoint_id)
    feeds: Dict[str, List[Tuple[str, str]]] = {}
    for out_name, t in totals.items():
        for src in t["from"]:
            feeds.setdefault(src, []).append((out_name, t["op"]))
    online = 0
    asleep = 0
    asleep_ids = []
    elev = None
    if _sun_elevation is not None and any(role_is(d, 'inverter') for d in expected):
        try:
            elev = _sun_elevation(endpoint_id)
        except Exception:  # noqa: BLE001 — no sun, no asleep handling
            elev = None
    for dev in expected:
        store = registry.store_for(dev.id) or {}
        producing_any = False
        # The ONLINE verdict (A-MED-4) is judged against the unit's FASTEST declared
        # cadence — what "currently producing" means for it — not against each
        # register's own interval. A slow metadata/control register (manufacturer,
        # serial, a setpoint at interval 3600) stays "fresh" for up to 4 h and used
        # to keep a unit whose telemetry had stopped looking online. Per-register
        # freshness (is_fresh) still governs which VALUES are aggregated below.
        _ivals = [float(e.get("interval") or 30) for e in store.values()
                  if (isinstance(e.get("value"), (int, float)) and not isinstance(e.get("value"), bool))
                  or (isinstance(e.get("value"), str) and (e.get("value") or "").strip())]
        _producing_window = max(4 * (min(_ivals) if _ivals else 30.0), 60.0)
        unit_avg: List[Tuple[str, float]] = []   # merged only if the unit is online
        for entry in list(store.values()):
            name = entry.get("name") or ""
            val = entry.get("value")
            ts = entry.get("ts")
            numeric = isinstance(val, (int, float)) and not isinstance(val, bool)
            text = isinstance(val, str) and val.strip() != ""
            if not name or not (numeric or text):
                continue
            interval = entry.get("interval") or 30
            # freshness on the store's monotonic stamp when it has one — an
            # NTP step must not mark every unit offline for an interval
            # (F-58, 3.83.0); the wall-clock stamp is the fallback
            mono = entry.get("mono")
            age = (now_mono - mono) if isinstance(mono, (int, float)) else (
                (now - ts) if ts is not None else None)
            is_fresh = age is not None and age <= max(4 * float(interval), 60.0)
            # producing (→ online) = fresh against the unit's FASTEST cadence, not
            # this register's own (possibly slow) interval (A-MED-4). is_fresh still
            # governs which VALUES aggregate below.
            producing_any = producing_any or (age is not None and age <= _producing_window)
            decl = entry.get("aggregates")
            # a field whose template declares how it combines is combined that
            # way ONLY — the name rules would add a second, unasked total
            # (energy_remaining summed as a lifetime counter, without freshness)
            rule = _rule_for(name) if numeric and not decl else None
            if rule == "counter":
                counters.setdefault(name, []).append(float(val))
            elif rule == "avg" and is_fresh:
                if not (val <= 0 and name.lower().startswith(_AVG_SKIP_ZERO_PREFIXES)):
                    unit_avg.append((name, float(val)))
            elif rule and is_fresh:
                fresh.setdefault(name, []).append(float(val))
            if isinstance(decl, dict) and is_fresh:
                for out_name, op in decl.items():
                    if op in _OPS and str(out_name) not in totals and (numeric or op == "mode"):
                        declared.setdefault(str(out_name), (op, []))[1].append(
                            float(val) if numeric else val)
            if is_fresh:
                for out_name, op in feeds.get(name, ()):
                    if numeric or op == "mode":
                        declared.setdefault(out_name, (op, []))[1].append(
                            float(val) if numeric else val)
        if producing_any:
            online += 1
            for name, v in unit_avg:
                fresh.setdefault(name, []).append(v)
            if elev is not None:
                _last_fresh_elev[dev.id] = elev
        elif (elev is not None and elev < ASLEEP_BELOW_DEG
              and role_is(dev, 'inverter')
              and (elev < NIGHT_BELOW_DEG
                   or _last_fresh_elev.get(dev.id, 90.0) < ASLEEP_BELOW_DEG)):
            # asleep: what it sums is 0, not unknown — the same paths the
            # fresh loop takes, so a declared or operator total gets its 0 too
            asleep += 1
            asleep_ids.append(dev.id)
            for entry in list(store.values()):
                name = entry.get("name") or ""
                val = entry.get("value")
                if not name or isinstance(val, bool) or not isinstance(val, (int, float)):
                    continue
                decl = entry.get("aggregates")
                if isinstance(decl, dict):
                    for out_name, op in decl.items():
                        if op == "sum" and str(out_name) not in totals:
                            declared.setdefault(str(out_name), (op, []))[1].append(0.0)
                elif _rule_for(name) == "sum":
                    fresh.setdefault(name, []).append(0.0)
                for out_name, op in feeds.get(name, ()):
                    if op == "sum":
                        declared.setdefault(out_name, (op, []))[1].append(0.0)

    out: Dict[str, Any] = {}
    for name, vals in fresh.items():
        out[name] = round(sum(vals) if _rule_for(name) == "sum"
                          else sum(vals) / len(vals), 3)
    for out_name, (op, vals) in declared.items():
        if not vals:
            continue
        if op == "mode":
            out[out_name] = _mode(vals)
            continue
        vals = [v for v in vals if isinstance(v, float)]
        if not vals:
            continue
        out[out_name] = round(
            sum(vals) if op == "sum"
            else sum(vals) / len(vals) if op == "avg"
            else min(vals) if op == "min"
            else max(vals) if op == "max"
            else max(vals) - min(vals), 3)        # spread
    n_expected = len(expected)
    for name, vals in counters.items():
        if n_expected and len(vals) == n_expected:
            out[name] = round(sum(vals), 3)
        # else: withheld on purpose — see the module docstring
    pf = _derive_power_factor(out)
    if pf is not None:
        out["power_factor_total"] = pf
    if expected and asleep == n_expected:
        # all asleep, some never read since a restart: still 0 W, not unknown
        out.setdefault("power_active_total", 0.0)
    _asleep_ids[(endpoint_id, group_id)] = frozenset(asleep_ids)
    out["units_online"] = online
    out["units_total"] = n_expected
    if elev is not None:
        out["units_asleep"] = asleep
    if expected:
        out["status"] = ("online" if online == n_expected else
                         "asleep" if online == 0 and asleep == n_expected else
                         "online" if online + asleep == n_expected else
                         "offline" if online == 0 else "partial")
    return out


def aggregate_topic(endpoint: Dict, endpoint_id: str, group_id: str = "",
                    first: bool = False) -> str:
    """Where one group's totals are published.

    The default keeps every topic that exists today byte-identical:
    ``mbg/endpoints/<id>`` for the first group, with later groups under their own
    name. An installation may override the root — one gateway can front several
    SITES, and `pv/` on two of them would be two installations writing the same
    topics. ``${endpoint_id}`` and ``${group_id}`` substitute, so one pattern can
    serve them all.

    A trailing slash is trimmed and an empty override falls back, because a root
    of "" would publish to a topic starting with "/" that no broker layout wants.
    """
    mqtt = (endpoint.get('mqtt') or {})
    pat = str(mqtt.get('aggregate_prefix', '') or '').strip().strip('/')
    if not pat:
        # Default only: the first group keeps the bare path so every topic that
        # predates groups is byte-identical. That rule exists to protect
        # EXISTING consumers — it must not silently rewrite a pattern the
        # operator wrote themselves, which is how `pv/${group_id}` published the
        # inverters' totals to a bare `pv/`.
        base = f"mbg/endpoints/{endpoint_id}"
        return f"{base}/{group_id}" if group_id and not first else base
    out = (pat.replace('${endpoint_id}', endpoint_id)
              .replace('${group_id}', group_id or '')
              .replace('${id}', endpoint_id))
    if '${group_id}' not in pat and group_id and not first:
        out = f"{out}/{group_id}"
    # The first group has no name, so a pattern that places ${group_id} mid-path
    # collapses to an empty segment. "pv//summary" is a DIFFERENT topic from
    # "pv/summary" to a broker, and subscribers to the latter would never see it.
    return '/'.join(seg for seg in out.split('/') if seg)


def _safe_bucket(name: str) -> str:
    """A bucket name that cannot collide with another device's by accident."""
    out = "".join(c if (c.isalnum() or c in "-_") else "_" for c in str(name))
    return out or "mbg"


def endpoint_bucket(endpoint: Dict, endpoint_id: str) -> Optional[str]:
    """The InfluxDB bucket for an endpoint's OWN points. The endpoint's units resolve
    ``${unit_id}`` / ``${device_id}`` per unit; the aggregate belongs to no unit,
    so every placeholder resolves to the endpoint itself — a legal, findable bucket
    name instead of a literal ``fronius_${unit_id}`` on the wire."""
    bucket = (endpoint.get("influxdb") or {}).get("bucket") or None
    if not bucket:
        # No bucket declared. Returning None hands the write to the publisher's
        # global default, which is whatever the PRIMARY device uses — so an
        # installation that forgot to name a bucket would pour its totals into
        # an unrelated device's series. Name it after the installation instead:
        # findable, obviously separate, and wrong in a way nobody can miss.
        return _safe_bucket(endpoint_id)
    return (str(bucket).replace("${endpoint_id}", endpoint_id)
                       .replace("${device_id}", endpoint_id)
                       .replace("${unit_id}", endpoint_id))


class EndpointAggregator(threading.Thread):
    """Periodic publisher of endpoint aggregates (daemon thread, one per app)."""

    def __init__(self, config, registry, get_mqtt, get_influx,
                 interval_s: float = 10.0):
        super().__init__(daemon=True, name="Endpoint-Aggregator")
        self._config = config
        self._registry = registry
        self._get_mqtt = get_mqtt
        self._get_influx = get_influx
        self._interval = interval_s
        self._stop_evt = threading.Event()   # not `_stop`: Thread._stop() is a method join() calls
        # per-endpoint {name: last written value} — InfluxDB honours the same
        # change-detection contract as every other sink, so an endpoint standing
        # still overnight does not write 8 640 identical points per field
        self._influx_last: Dict[str, Dict[str, Any]] = {}
        # ADR-0029: when each total / output was last written (monotonic), so a
        # total standing still (0 W all night) is rewritten every heartbeat
        self._influx_at: Dict[str, Dict[str, float]] = {}
        self._influx_out_at: Dict[str, float] = {}
        self._ensured: set = set()

    def _heartbeat(self, endpoint: Dict) -> int:
        """The installation's influxdb.heartbeat_interval when it sets a valid
        one, else the gateway's (Settings → InfluxDB)."""
        from multibus.core.config import heartbeat_seconds
        own = heartbeat_seconds((endpoint.get("influxdb") or {}).get("heartbeat_interval"))
        if own is not None:
            return own
        gw = getattr(getattr(self._config, "influxdb", None), "heartbeat_interval", 0)
        return heartbeat_seconds(gw) or 0

    @staticmethod
    def _quiet(at: Optional[float], hb: int, now: float) -> bool:
        """An unchanged value stays unwritten until it has been quiet hb s."""
        return not (hb > 0 and at is not None and now - at >= hb)

    def stop(self):
        self._stop_evt.set()

    def run(self):
        logger.info("endpoint aggregator started (interval %.0fs)", self._interval)
        # small startup delay so the first cycle sees warmed-up stores
        self._stop_evt.wait(self._interval)
        n = 0
        while not self._stop_evt.is_set():
            try:
                if gateway_role.is_active():            # a standby publishes no totals
                    self._publish_all(log=(n % 60 == 0))
            except Exception as e:  # noqa: BLE001 — the loop must survive anything
                logger.warning("endpoint aggregator cycle failed: %s", e, exc_info=True)
            n += 1
            self._stop_evt.wait(self._interval)

    def _publish_all(self, log: bool = False):
        for p in self._config.endpoints:
            pid = p.get("id")
            if not pid or not bool(p.get("enabled", True)):
                continue
            if not bool(p.get("aggregates", True)):
                continue
            # One total per GROUP. A plant's inverters and the meter at its
            # grid connection measure opposite things — generation against
            # import/export — so one sum over both would describe nothing.
            # A config stub in a test (or an older one) may not know about
            # groups; one implicit group is the right answer for it, and the
            # same answer groups-unaware endpoints get anyway.
            _gids = getattr(self._config, 'endpoint_group_ids', None)
            groups = (_gids(pid) if callable(_gids) else None) or ['units']
            for gi, gid in enumerate(groups):
                agg = compute_endpoint_aggregates(self._config, self._registry,
                                                  pid, group_id=gid)
                if gi == 0:
                    _latest_totals[pid] = (dict(agg), time.time(), time.monotonic(),
                                           float(self._interval))
                # The FIRST group keeps the bare endpoint path, so every topic
                # and Influx series that existed before groups is byte-identical.
                # The real group id always travels; whether the FIRST group is
                # published bare is a property of the default pattern, decided
                # inside aggregate_topic, not guessed here.
                sub, first = gid, (gi == 0)
                if int(agg.get("units_total") or 0) < 2:
                    # A total of one unit is that unit, published twice under
                    # another name. The unit's own topics already carry it.
                    continue
                if log:
                    fields = sum(1 for k in agg if k not in _META)
                    energy = sum(1 for k in agg if k.startswith("energy_"))
                    logger.info("endpoint %s/%s aggregates: %s online=%s/%s "
                                "fields=%d energy_leaves=%d "
                                "(power_active_total=%s)", pid, gid,
                                agg.get("status", "—"), agg.get("units_online"),
                                agg.get("units_total"), fields, energy,
                                agg.get("power_active_total"))
                # Publishes UNCONDITIONALLY, including a cycle with nothing
                # fresh: that cycle still carries status=offline and
                # units_online=0, which is precisely what a consumer needs at
                # nightfall.
                self._publish_mqtt(pid, agg, sub, p, first)
                self._publish_influx(p, pid, agg, sub if not first else '')
                self._publish_influx_outputs(p, pid, agg, gid, first)

    def _publish_mqtt(self, pid: str, agg: Dict[str, Any], sub: str = "",
                      endpoint: Optional[Dict] = None, first: bool = False):
        mqtt = self._get_mqtt()
        if mqtt is None or not getattr(mqtt, "connected", False):
            return
        base = aggregate_topic(endpoint or {}, pid, sub, first)
        for name, val in agg.items():
            leaf = name if name in _META else (mqtt_topic_for(name) or name)
            # publish_if_changed keeps the change-detection semantics every
            # other topic has (heartbeat republish included)
            mqtt.publish_if_changed(f"{base}/{leaf}", val)

    def _ensure_once(self, influx, bucket: str) -> None:
        if bucket and bucket not in self._ensured and getattr(influx, "connected", False):
            try:
                fn = getattr(influx, 'ensure_bucket', None)
                if callable(fn):
                    fn(bucket)
            except Exception as e:  # noqa: BLE001 — a totals write must not
                logger.debug("ensure_bucket(%s): %s", bucket, e)
            self._ensured.add(bucket)

    def _publish_influx_outputs(self, endpoint: Dict, pid: str, agg: Dict[str, Any],
                                gid: str, first: bool) -> None:
        """The operator's own InfluxDB outputs of an endpoint's totals
        (``influxdb.outputs``): each names its bucket, measurement, static tags
        and a field map ``name <- aggregate x scale``, and is written as ONE
        point per cycle. Nothing here knows a vendor — this is how a consumer
        that reads a measurement of its own keeps reading it after the source
        behind it changed. An output without ``group`` follows the first group."""
        ix = endpoint.get("influxdb") or {}
        outs = ix.get("outputs") or []
        if not outs or not bool(ix.get("enabled", True)):
            return
        influx = self._get_influx()
        if influx is None:
            return
        try:
            from influxdb_client import Point, WritePrecision
        except Exception:  # noqa: BLE001 — influx client optional in tests
            return
        default_bucket = endpoint_bucket(endpoint, pid)
        hb = self._heartbeat(endpoint)
        changed_only_default = getattr(influx, "publish_mode", "changed") == "changed"
        for out in outs:
            if not isinstance(out, dict) or not bool(out.get("enabled", True)):
                continue
            want = str(out.get("group") or "")
            if (want and want != gid) or (not want and not first):
                continue
            fields = {}
            for f in out.get("fields") or []:
                val = agg.get(str(f.get("source", "")))
                if not isinstance(val, (int, float)) or isinstance(val, bool):
                    continue                  # absent this cycle: not written
                fields[str(f.get("name"))] = float(val) * float(f.get("scale", 1) or 1)
            if not fields:
                continue
            oid = str(out.get("id") or out.get("measurement"))
            mode = str(out.get("mode") or ("changed" if changed_only_default else "every"))
            key = f"{pid}/@{oid}"
            now = time.monotonic()
            if (mode == "changed" and self._influx_last.get(key) == fields
                    and self._quiet(self._influx_out_at.get(key), hb, now)):
                continue
            sub = lambda v: str(v).replace("${endpoint_id}", pid)  # noqa: E731
            bucket = sub(out.get("bucket") or "") or default_bucket
            self._ensure_once(influx, bucket)
            ts = time.time()
            point = Point(sub(out.get("measurement"))).time(int(ts * 1e9), WritePrecision.NS)
            for k, v in (out.get("tags") or {}).items():
                point = point.tag(str(k), sub(v))
            for k, v in fields.items():
                point = point.field(k, v)
            influx.write_point(point, ts=ts, bucket=bucket)
            self._influx_last[key] = fields
            self._influx_out_at[key] = now

    def _publish_influx(self, endpoint: Dict, pid: str, agg: Dict[str, Any],
                        sub: str = ""):
        influx = self._get_influx()
        if influx is None:
            return
        # Deliberately NO `connected` gate: write_point routes through the
        # replay buffer precisely so points survive an InfluxDB outage. The
        # old gate dropped the endpoint's own series on the floor while every
        # unit's series was buffered and replayed — the installation total had
        # a permanent hole after each outage (audit 2026-10-01).
        ix = endpoint.get("influxdb") or {}
        # An installation that has switched InfluxDB off means it: the units
        # stopped writing, and its totals must stop too. They did not, and with
        # no bucket of their own they landed in the GLOBAL default — which on
        # this system is the Janitza's bucket, so a Fronius test endpoint was
        # quietly writing into the grid meter's series.
        if not bool(ix.get("enabled", True)):
            return
        from multibus.catalog.canonical_fields import measurement_for
        try:
            from influxdb_client import Point, WritePrecision
        except Exception:  # noqa: BLE001 — influx client optional in tests
            return
        bucket = endpoint_bucket(endpoint, pid)
        # A derived name may be a bucket nobody has created, and a write to a
        # missing bucket is simply lost. Ensure it once, then remember — this
        # runs on every aggregate cycle.
        # only while connected — offline, the attempt can't succeed; the write
        # below still buffers, and the bucket is ensured on a later cycle once
        # the connection is back (a derived bucket created mid-outage can lose
        # the replay that races the ensure — the steady state self-heals)
        self._ensure_once(influx, bucket)
        changed_only = getattr(influx, "publish_mode", "changed") == "changed"
        # change detection is per GROUP: two groups carry the same field names
        # and one shared memo would hide the second group's every value
        memo = f"{pid}/{sub}" if sub else pid
        last = self._influx_last.setdefault(memo, {})
        at = self._influx_at.setdefault(memo, {})
        hb = self._heartbeat(endpoint)
        ts, now = time.time(), time.monotonic()
        for name, val in agg.items():
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                continue                     # status text is MQTT-only
            if changed_only and last.get(name) == val and self._quiet(at.get(name), hb, now):
                continue
            meas = "endpoint" if name in _META else (measurement_for(name) or "endpoint")
            point = (Point(meas)
                     .tag("device", pid).tag("aggregate", "endpoint")
                     .field(name, float(val))
                     .time(int(ts * 1e9), WritePrecision.NS))
            # A tag CHANGES series identity, so the first group must not gain
            # one: its series has to stay byte-identical to what it wrote
            # before groups existed. Later groups are tagged, which is also what
            # keeps a plant's meter from overwriting its inverters' totals.
            if sub:
                point = point.tag("group", sub)
            influx.write_point(point, ts=ts, bucket=bucket)
            last[name] = val
            at[name] = now
