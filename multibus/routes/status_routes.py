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
"""System status + resource footprint + container health probe.

Moved verbatim from create_api(). Publishers are read from ctx at request time
(rebindable via /api/config/apply).
"""
from __future__ import annotations

import time
from typing import Dict, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..codec.value_decode import num_field, numeric_value
from ..core import storage, why
from ..core.expressions import newest_by_name
from ..devices import endpoint_aggregator as _aggregator
from ..devices.device_registry import client_verdict
from ..devices.linked_meter import fleet_names
from ..devices.meter_links import links_of
from ..outputs.alerting import sun_sleep
from ..outputs.alerting.threshold_engine import gate_open
from ._shared import device_asleep, feeds_status


def _drift_held(rt) -> list:
    """The rules (rule:device) whose drift the channel's pace holds longer
    than DRIFT_HELD_WARN_S now — a channel written faster than its pace by
    someone else starves a rule's reassert (ADR-0022)."""
    if rt is None:
        return []
    from multibus.control.rules import DRIFT_HELD_WARN_S
    out = []
    for (rid, dev), st in list((getattr(rt, 'states', None) or {}).items()):
        held = getattr(st, 'drift_held_s', None)
        if held is not None and held >= DRIFT_HELD_WARN_S:
            out.append(f"{rid}:{dev}")
    return sorted(out)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["status"])
    config, registry = ctx.config, ctx.registry

    def _display_of(dev) -> Dict:
        from ..catalog.display import display_of
        return display_of(getattr(ctx, "template_registry", None), dev)
    modbus_client, ws_manager, last_update = ctx.modbus_client, ctx.ws_manager, ctx.last_update

    def _alone_asleep(dev, client) -> bool:
        """A device of no installation asleep with the sun (those of one: after its totals)."""
        treg = getattr(ctx, "template_registry", None)
        return (treg is not None and not getattr(dev, "endpoint_id", "")
                and device_asleep(dev, client, treg.get))

    # Connection-uptime tracking: device id -> (last health, monotonic since).
    # Sampled on each /api/status call (the page polls every few seconds) and
    # measured on the MONOTONIC clock, so an NTP step cannot fake or wipe it.
    # In-memory by design: a gateway restart legitimately resets "up for".
    # Kept by the registry, which drops a device's with the device: one made later
    # under the same id does not inherit its predecessor's time (CX-RES-04).
    _health_since: Dict[str, tuple] = registry.state_since

    def _up_since_s(dev_id: str, health: str) -> Optional[int]:
        import time as _t
        now = _t.monotonic()
        prev = _health_since.get(dev_id)
        if prev is None or prev[0] != health:
            _health_since[dev_id] = (health, now)
            return 0
        return int(now - prev[1])

    @r.get("/api/contract")
    async def get_contract():
        """What a program may rely on, and the number it can pin (ADR-0096)."""
        from .. import __version__
        from ..core import api_contract as contract
        return contract.view(__version__)

    @r.get("/api/status")
    async def get_status():
        """Get system status. Top-level modbus = device #1 (back-compat);
        ``devices`` lists every configured southbound device (Tier 2)."""
        from .. import __version__
        from ..api import ui_build
        mqtt_publisher, influxdb_publisher = ctx.mqtt_publisher, ctx.influxdb_publisher
        clock_watch = getattr(ctx.app.state, 'clock_watch', None)
        update_watch = getattr(ctx.app.state, 'update_watch', None)
        out = {
            "version": __version__,
            # what a page loaded now would run: an older open tab says "reload"
            "ui_build": ui_build(),
            "modbus": modbus_client.get_stats() if modbus_client else {},
            "mqtt": mqtt_publisher.get_stats() if mqtt_publisher else {},
            "influxdb": influxdb_publisher.get_stats() if influxdb_publisher else {},
            "websocket_clients": len(ws_manager.active_connections),
            "last_update": last_update['timestamp'],
            "config": ctx.config.config_status() if hasattr(ctx.config, "config_status") else {"healthy": True},
            "alarms": ctx.alert_mgr.alarms.counts() if hasattr(ctx.alert_mgr, "alarms") else None,
            # the grid operator's order and a stop that stands, for every page; None where no input is set up (ADR-0099)
            "drm": ctx.app.state.drm_rules.status() if hasattr(ctx.app.state, "drm_rules") else None,
            "event_log": ctx.event_log.storage() if hasattr(ctx.event_log, "storage") else {"ok": True},
            "storage": storage.look_at(ctx.config),
            # how far this clock is from the NTP server's; off without one (ADR-0080)
            "ntp": clock_watch.status() if clock_watch is not None else {"server": "", "state": "off"},
            # the newest version of our own projects, when somebody asked for it (ADR-0081)
            "updates": update_watch.status() if update_watch is not None else {"on": False, "projects": {}},
            # the devices that still read as before an import or a restore, until a restart (F20)
            "restart_devices": ctx.on_old_settings(),
            # rules whose drift the channel's pace has held longer than
            # DRIFT_HELD_WARN_S now (ADR-0022, starvation said)
            "rules_drift_held": _drift_held(getattr(ctx.app.state, 'rules_runtime', None)),
            # what a write needs before a form is typed (ADR-0032 §3): the
            # master switch, and a credential to attribute it (a login or an
            # API key) — the device menus say why a write cannot run
            "writes": {"enabled": bool(ctx.config.security.allow_writes),
                       "credential": bool(ctx.auth_state.enabled or ctx.api_key)},
        }
        out["devices"] = []                      # promised (api_contract): there also when there is none
        if registry:
            for dev_cfg, client in registry:
                entry = dev_cfg.summary()
                # summary() carries http_url raw; a status view never needs the
                # editable credential URL, so redact it for every role (userinfo
                # or a ?token= would otherwise leak to a viewer here).
                if entry.get('http_url'):
                    from ..core.redact import redact_url
                    entry['http_url'] = redact_url(entry['http_url'])
                if getattr(dev_cfg, 'endpoint_id', ''):
                    # a unit is read through its sources — the status table
                    # names their protocols and judges latency against their
                    # own timeouts, not the fallback connection's
                    entry["read_via"] = [{
                        "id": s.id, "protocol": str(s.protocol or 'tcp').lower(),
                        "timeout_s": ((s.http or {}).get('timeout') if s.protocol == 'http'
                                      else getattr(s.connection, 'timeout', None)),
                    } for s in (dev_cfg.sources or [])]
                if client:
                    stats = client.get_stats()
                    # one data_health() answer: the raw word, the page's word
                    # (gated on the connection) and why it is degraded (ADR-0054)
                    _word, _cause, _hv = client_verdict(client)
                    entry.update({
                        "connected": stats.get("connected"),
                        "successful_reads": stats.get("successful_reads"),
                        "failed_reads": stats.get("failed_reads"),
                        # a count since the start says nothing of now: this does
                        **({"last_failure_age_s": round(max(0.0, time.time() - stats["last_failure_ts"]), 1)}
                           if stats.get("last_failure_ts") else {}),
                        # per-device poll rate — its absence made the Status page
                        # show 0.00/s per device while the pipeline header said
                        # 4.2/s (two contradictory numbers on one screen).
                        # None for push-driven sources (MQTT-in has no rate).
                        "poll_rate": stats.get("poll_rate"),
                        "error_counts": stats.get("error_counts"),
                        # a listen-only tap: only its own errors — its error_counts
                        # repeat the BUS's counters, shared by every unit on it
                        # (TAP-DIAG-2); absent for every other driver
                        **({"device_error_counts": stats["device_error_counts"]}
                           if isinstance(stats.get("device_error_counts"), dict) else {}),
                        "staleness_age_s": stats.get("staleness_age_s"),
                        "last_latency_ms": stats.get("last_latency_ms"),
                        "data_health": _hv.get("status") or _word,
                        # the Devices page's word: ok + not connected reads
                        # degraded — the status page must not contradict it
                        "health": _word,
                        "health_cause": _cause,
                        # what the driver says about it (a port that will not
                        # open, a refused configuration) — shown, never judged
                        "health_reason": _hv.get("reason"),
                        "health_why": why.wire(_hv.get("reason")),
                    })
                    from ..transports.can.can_client import stats_summary as _can_summary
                    _cs = _can_summary(stats)
                    if _cs:
                        entry["can"] = _cs      # a CAN device: frames, unknown ids, listen-only
                    if _hv.get("sources_asleep"):
                        entry["sources_asleep"] = _hv["sources_asleep"]     # quiet with the sun; the rest reads
                    if _alone_asleep(dev_cfg, client):
                        entry["asleep"] = True
                    # the time in the state the page shows (health), not in
                    # the raw data_health word underneath it
                    entry["up_since_s"] = _up_since_s(
                        dev_cfg.id, str(entry.get("health") or ""))
                else:
                    entry.update({"connected": False,
                                  "data_health": "idle", "health": "idle",
                                  "note": "transport not available yet (rtu = Tier 3)"})
                out["devices"].append(entry)
        # Endpoints are entities in their own right, not just a grouping of rows:
        # a status page that lists four healthy units while the endpoint sits at
        # 2/4 producing tells the operator nothing about the ENDPOINT.
        endpoints = getattr(config, "endpoints", None) or []
        if endpoints and registry:
            from ..devices.endpoint_aggregator import asleep_units, compute_endpoint_aggregates
            out["endpoints"] = []
            for p in endpoints:
                pid = p.get("id")
                if not pid:
                    continue
                try:
                    agg = compute_endpoint_aggregates(config, registry, pid)
                except Exception:  # noqa: BLE001 — status must never 500
                    agg = {}
                if agg:          # a failed computation names no one asleep
                    for d in out.get("devices", ()):
                        if d.get("endpoint_id") == pid and d.get("id") in asleep_units(pid):
                            d["asleep"] = True
                out["endpoints"].append({
                    "id": pid, "name": p.get("name") or pid,
                    "enabled": bool(p.get("enabled", True)),
                    "status": agg.get("status", ""),
                    "units_online": agg.get("units_online", 0),
                    "units_total": agg.get("units_total", 0),
                    # None when the sun is unknown (no location, or no
                    # inverter): the status page then says how to fix a night
                    "units_asleep": agg.get("units_asleep"),
                    "inverters": any(getattr(d, "role", "") == "inverter"
                                     for d in config.endpoint_devices(pid)),
                    "power_active_total": agg.get("power_active_total"),
                    "aggregates_enabled": bool(p.get("aggregates", True)),
                })
        # a wire whose oldest waiting command is older than half its max_age_s:
        # commands there are about to expire unwritten (ADR-0018, D14)
        disp = getattr(ctx.app.state, 'command_dispatch', None)
        if disp is not None:
            out["command_lanes"] = [
                {"lane": k, **v} for k, v in disp.lanes().items()
                if v.get("pending") and v.get("max_age_s") and v["oldest_s"] > v["max_age_s"] / 2]
        return out

    # ── Fleet overview ──────────────────────────────────────────────────
    # One call serves the whole fleet grid: at 100 devices the UI must not
    # fan out 100 /api/values fetches to paint an overview.

    def _threshold_band(value, t, value_of=None) -> tuple:
        """(band, side, limit) for EXPLICIT thresholds only. The UI's implicit grid
        templates are display sugar; a fleet alarm must come from a limit
        someone actually configured."""
        none = ("", "", None)
        if not isinstance(t, dict) or not t.get("enabled"):
            return none
        try:
            v = float(numeric_value(value))          # a time of day counts as its number (HHMM-5)
        except (TypeError, ValueError):
            return none
        if not gate_open(t, value_of or (lambda _n: None)):
            return none
        def _f(key):
            x = t.get(key)
            if x is None or x == "":
                return None
            try:
                return float(x)
            except (TypeError, ValueError):
                return None
        dl, wl = _f("dangerLow"), _f("warningLow")
        wh, dh = _f("warningHigh"), _f("dangerHigh")
        for band, low, high in (("danger", dl, dh), ("warning", wl, wh)):
            if high is not None and v > high:
                return band, "above", high
            if low is not None and v < low:
                return band, "below", low
        return none

    def _hero_by_name(dev, store, names, regs) -> list:
        """Fleet-row metrics for the named values of a device's live store
        (calculated and meter-given values included); a name not in the
        store now keeps its place with no value, under the label of its
        measurement: the device's own, else its template's."""
        by_name = {e.get("name"): (addr, e) for addr, e in list(store.items())}
        said = None
        out = []
        for n in names:
            addr, e = by_name.get(n, (None, {}))
            label, unit = e.get("label") or "", e.get("unit") or ""
            if not label or label == n:
                said = _said_labels(dev, regs) if said is None else said
                label, unit = said.get(n, (label or n, unit))
            out.append({"address": e.get("address", addr), "key": addr, "name": n,
                        "label": label, "unit": e.get("unit") or unit,
                        "value": e.get("value"), **num_field(e.get("value"))})
        return out

    def _said_labels(dev, regs) -> Dict[str, tuple]:
        """name -> (label, unit) of what a device can give, whether or not it was read yet."""
        rows = []
        treg = getattr(ctx, "template_registry", None)
        for tid in sun_sleep.template_ids(dev) if treg is not None else ():
            tpl = treg.get(tid)
            rows += list(getattr(tpl, "registers", None) or []) + list(getattr(tpl, "calculated", None) or [])
        try:
            rows += config.load_calculated(dev.id)
        except Exception:  # noqa: BLE001 — a label is never worth a failed page
            pass
        out = {}
        for x in rows + list(regs):              # the device's own words last: they win
            get = x.get if isinstance(x, dict) else lambda k, _x=x: getattr(_x, k, None)
            if get("name") and get("label") and get("label") != get("name"):
                out[get("name")] = (get("label"), get("unit") or "")
        return out

    @r.get("/api/fleet")
    async def get_fleet():
        """Fleet overview: one compact row per device — health, staleness,
        explicit-threshold alarm counts, and up to three hero metrics (the
        device's first dashboard registers by dashboard_order)."""
        devices_out = []
        for dev_cfg, client in (registry or []):
            try:
                # a multi-source unit keeps every register in per-source
                # files — its root file is empty; the union is what it reads.
                # (Plain devices carry a synthetic 'default' source with no
                # file, and unit_registers falls back to the root file.)
                if any(config.source_registers_path(dev_cfg.id, s.id).exists()
                       for s in (dev_cfg.sources or [])):
                    regs = config.unit_registers(dev_cfg)
                else:
                    regs, _groups = config.load_device_registers(dev_cfg)
            except Exception:  # noqa: BLE001 — overview must never 500
                regs = []
            store = (registry.store_for(dev_cfg.id) or {}) if registry else {}
            danger = warning = 0
            active = []                # which measurement, its value and limit
            from ..catalog.display import active_alarms, alarm_fields
            _disp = _display_of(dev_cfg)
            _declared_alarms = alarm_fields(_disp)
            _now = newest_by_name(store)
            for x in regs:
                item = _now.get(x.name)
                # a field the template declares as an alarm is counted below,
                # once — not again by a threshold on it
                if item is None or getattr(x, "name", None) in _declared_alarms:
                    continue
                band, side, limit = _threshold_band(item.get("value"), x.thresholds,
                                                     lambda n: (_now.get(n) or {}).get("value"))
                if band:
                    active.append({"field": x.name, "label": x.label or item.get("label") or x.name, "severity": band,
                                   "value": item.get("value"), **num_field(item.get("value")), "unit": item.get("unit") or x.unit or "",
                                   "side": side, "limit": limit})
                if band == "danger":
                    danger += 1
                elif band == "warning":
                    warning += 1
            # plus what the device itself declares as wrong (a BMS's alarm,
            # protection and failure counts) — no threshold needed
            _decl = active_alarms(_disp, list(store.values()))
            active += _decl["active"]
            danger += _decl["danger"]
            warning += _decl["warning"]
            hero = []
            declared = (_disp.get("hero") or [])
            if declared:
                # the template says what a fleet row of this kind shows —
                # calculated fields included (a pack's power is one)
                hero = _hero_by_name(dev_cfg, store, declared[:3], regs)
            else:
                dash = sorted(
                    (x for x in regs if x.ui_show_on_dashboard),
                    key=lambda x: (x.ui_config or {}).get("dashboard_order", 999))
                # three voltages say little of a meter: with no power among the
                # first three, its total active power leads the row
                def _watts(x):
                    return (getattr(x, "unit", "") or "").strip().lower() in ("w", "kw", "mw")
                if not any(_watts(x) for x in dash[:3]):
                    pw = [x for x in dash if _watts(x)]
                    lead = next((x for x in pw if "total" in x.name or "sum" in x.name), pw[0] if pw else None)
                    if lead is not None:
                        dash = [lead] + [x for x in dash if x is not lead]
                for x in dash[:3]:
                    item = store.get(x.key) or _now.get(x.name) or {}
                    hero.append({
                        "address": x.address, "key": x.key, "name": x.name,
                        "label": getattr(x, "label", "") or x.name,
                        "unit": getattr(x, "unit", "") or "",
                        "value": item.get("value"), **num_field(item.get("value")),
                    })
            if not hero:
                # a device measured by meters (a UPS with no connection of
                # its own) reads no registers: its row shows what its meters
                # give it — the values its own page shows
                hero = [dict(h, meters=True) for h in
                        _hero_by_name(dev_cfg, store, fleet_names(links_of(dev_cfg)), regs)]
            # the word every other page shows — gated on the connection, with
            # its cause (ADR-0054); data_health() asked once
            health, cause, _hv = client_verdict(client)
            stale_s = client.get_stats().get("staleness_age_s") if client else None
            ep_id = getattr(dev_cfg, "endpoint_id", "") or ""
            devices_out.append({
                "id": dev_cfg.id, "name": dev_cfg.name,
                "enabled": dev_cfg.enabled, "protocol": dev_cfg.protocol,
                "endpoint_id": ep_id,
                "health": health, "health_cause": cause, "health_reason": _hv.get("reason"),
                "health_why": why.wire(_hv.get("reason")),
                "staleness_age_s": stale_s,
                "alarms": {"danger": danger, "warning": warning,
                           **({"active": active} if active else {})},
                "hero": hero,
                **({"asleep": True} if _alone_asleep(dev_cfg, client) else {}),
            })
        # endpoints carry their live aggregates too: the fleet header's site
        # cards (PV power now, units online) come from the same computation
        # the status page and the publisher already share
        endpoints = []
        for p in (getattr(config, "endpoints", None) or []):
            pid = p.get("id")
            if not pid:
                continue
            agg = {}
            if registry:
                try:
                    from ..devices.endpoint_aggregator import compute_endpoint_aggregates
                    agg = compute_endpoint_aggregates(config, registry, pid)
                except Exception:  # noqa: BLE001 — overview must never 500
                    agg = {}
            # the installation card's metric: the template's headline when
            # the units declare one (a battery bank's power, not "PV power")
            card = None
            udevs = config.endpoint_devices(pid) if hasattr(config, "endpoint_devices") else []
            head = (_display_of(udevs[0]).get("headline") or []) if udevs else []
            # the first headline total that exists right now
            h0 = next((h for h in head if h.get("field") in agg), None)
            if h0:
                f = h0["field"]
                src_unit = ""
                for d in udevs:
                    for e in list(((registry.store_for(d.id) if registry else None) or {}).values()):
                        if f in (e.get("aggregates") or {}):
                            src_unit = e.get("unit") or ""
                            break
                    if src_unit:
                        break
                card = {"field": f, "label": h0.get("label") or f,
                        "hint": h0.get("hint", ""), "unit": src_unit, "value": agg[f]}
            endpoints.append({
                "id": pid, "name": p.get("name") or pid,
                "enabled": bool(p.get("enabled", True)),
                "status": agg.get("status", ""),
                "units_online": agg.get("units_online", 0),
                "units_total": agg.get("units_total", 0),
                "units_asleep": agg.get("units_asleep", 0),
                "power_active_total": agg.get("power_active_total"),
                "card": card,
            })
        # the Status page's night rule, read after this request's own
        # aggregation: a unit counted asleep is not "not responding"
        # (DEV-STATE-6)
        for d in devices_out:
            if d["endpoint_id"] and d["id"] in _aggregator.asleep_units(d["endpoint_id"]):
                d["asleep"] = True
        return {"devices": devices_out, "endpoints": endpoints}
    feeds_status(ctx, "fleet", get_fleet)

    @r.get("/api/status/resources")
    async def get_status_resources():
        """Process resource footprint for the Status page (CPU%, RSS, threads,
        open FDs, established TCP connections, uptime). Read from /proc/self."""
        from ..api import _read_self_resources
        return _read_self_resources()
    feeds_status(ctx, "res", get_status_resources)

    def _device_counts() -> Dict[str, int]:
        """How the devices are, for ``/health``: those that are switched on and have something to read."""
        out = {"judged": 0, "ok": 0, "degraded": 0, "down": 0, "asleep": 0}
        for dev, client in list(registry or []):
            if client is None or not getattr(dev, "enabled", True):
                continue
            word = client_verdict(client)[0]
            if word == "idle":
                continue
            treg = getattr(ctx, "template_registry", None)
            try:
                asleep = word != "ok" and treg is not None and device_asleep(dev, client, treg.get)
            except Exception:  # noqa: BLE001 — a probe always answers
                asleep = False
            if asleep:
                out["asleep"] += 1
                continue
            out["judged"] += 1
            out[word if word in ("ok", "degraded") else "down"] += 1
        return out

    @r.get("/health")
    async def health():
        """Health for the container probe + external monitors.

        Body ``status`` = worst of (virtual-meter health, Modbus acquisition
        health of the primary device, every other device) with a ``modbus`` block
        (freshness of the upstream data) and a ``devices`` block: counts only, no
        names, as this answers without a login. Every device down is ``down``, some
        are ``degraded``; one asleep with the sun or with nothing to read is neither.
        The HTTP CODE is deliberately 503 ONLY when an enabled virtual meter is
        genuinely ``down`` (a real fault a restart may clear). A stale/dead
        Modbus source degrades the body ``status`` but returns HTTP 200 —
        restarting the container cannot fix an unreachable meter, and we must not
        restart-loop on an upstream-device problem (the vmeter freshness watchdog
        already fail-safes the consumers)."""
        role = getattr(ctx.app.state, "role", None)
        if role is not None and not role.active:
            # a standby polls nothing and serves no meter ON PURPOSE: healthy as
            # long as it answers — never a reason for a container restart
            return JSONResponse(content={"status": "ok", "role": role.status()}, status_code=200)
        rank = {"ok": 0, "degraded": 1, "down": 2}
        mgr = getattr(ctx.app.state, "vmeter_manager", None)
        vh = mgr.health() if mgr else {"status": "ok", "enabled_meters": 0, "meters": []}
        threshold = getattr(config.modbus, "stale_after_s", 30)
        mh = modbus_client.data_health(threshold) if modbus_client else {"status": "ok"}
        body = dict(vh)
        body["modbus"] = mh
        body["devices"] = seen = _device_counts()
        ds = ("down" if seen["down"] and seen["down"] == seen["judged"] else
              "degraded" if seen["down"] or seen["degraded"] else "ok")
        body["status"] = max([vh.get("status", "ok"), mh.get("status", "ok"), ds],
                             key=lambda s: rank.get(s, 0))
        if role is not None:
            body["role"] = role.status()
        vmeter_down = vh.get("status") == "down"
        return JSONResponse(content=body, status_code=503 if vmeter_down else 200)

    return r
