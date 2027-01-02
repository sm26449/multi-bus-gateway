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
"""Live values + HTTP/JSON meter feeds + InfluxDB history read-back.

Moved verbatim from create_api(). ``last_update`` is the shared mutable dict
the poller callback stamps; ``influxdb_publisher`` is read from ctx at request
time (rebindable via /api/config/apply).
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import replace
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from fastapi.responses import StreamingResponse

from multibus.catalog.canonical_fields import field_meta
from multibus.codec.value_decode import num_field, with_nums
from multibus.core import clock
from multibus.core.csv_cells import STYLES, attachment
from multibus.core.cut_short import cut
from multibus.outputs import history_csv, history_export
from ._shared import device_influx, history_db, history_source, influx_failed


logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["values"])
    config, registry = ctx.config, ctx.registry
    current_values, last_update = ctx.current_values, ctx.last_update

    @r.get("/api/values")
    async def get_current_values(device: str = Query(default="")):
        """Get all current values. ``device`` selects a non-primary device's
        live value store (Tier 2); omitted/primary = device #1 (back-compat)."""
        values = current_values
        if device and device != config.primary_id:
            values = registry.store_for(device) or {}
        return {
            # snapshot: returning the live dict by reference lets a poller mutate
            # it mid-serialization ("dictionary changed size during iteration")
            "values": with_nums(values),
            "device": device or config.primary_id,
            "timestamp": last_update['timestamp'],
            # the clock the entries' own `ts` is read on: a page tells their age with it
            "now": time.time(),
        }

    @r.get("/api/values/{address}")
    async def get_value(address: int):
        """Get current value for a specific register."""
        if address in current_values:
            e = current_values[address]
            return {**e, **num_field(e.get('value'))}
        raise HTTPException(status_code=404, detail=f"Register {address} not found")

    # ---- HTTP/JSON output sink (Solar-API style) -------------------------------
    # A device can be exposed as a read-only JSON feed at /api/meters/<id>, keyed
    # by register NAME (the same canonical names used on MQTT), so any HTTP client
    # can pull live values without MQTT/InfluxDB. Opt-in per device; the app-level
    # IP allowlist / auth middleware already guards it.
    def _meter_payload(dev_cfg) -> Dict:
        store = registry.store_for(dev_cfg.id) or {}
        values: Dict[str, Dict] = {}
        newest_mono = None                             # step-immune freshness
        newest_ts = None                               # when this device's newest value was read
        for address, item in list(store.items()):     # snapshot vs concurrent poller writes
            name = item.get('name') or f"addr_{address}"
            ts = item.get('timestamp')
            mono = item.get('mono')
            values[name] = {
                'value': item.get('value'),
                'unit': item.get('unit', ''),
                'label': item.get('label', ''),
                'ts': ts,
            }
            if mono is not None and (newest_mono is None or mono > newest_mono):
                newest_mono, newest_ts = mono, ts
            elif newest_mono is None:                  # no value here has an age
                newest_ts = max(newest_ts or '', ts or '') or None
        # Stale if the freshest value is older than the device's stale bound
        # (default 30s). No values yet → stale.
        stale = True                               # no fresh sample yet → stale (fail closed)
        if newest_mono is not None:
            import time as _t
            age = _t.monotonic() - newest_mono
            bound = max(1, int(getattr(dev_cfg.connection, 'stale_after_s', 30) or 30))
            stale = not (0 <= age <= bound)        # future/over-bound → stale
        return {
            'device': dev_cfg.id,
            'name': dev_cfg.name,
            'ts': newest_ts,          # its own (display, wall); freshness uses mono
            'stale': stale,
            'values': values,
        }

    @r.get("/api/meters")
    async def list_meters():
        """List the devices exposed as a JSON feed (http_output enabled)."""
        out = []
        for dev_cfg in config.devices:
            if not dev_cfg.http_output_enabled:
                continue
            p = _meter_payload(dev_cfg)
            out.append({
                'device': dev_cfg.id, 'name': dev_cfg.name,
                'path': f"/api/meters/{dev_cfg.id}",
                'stale': p['stale'], 'ts': p['ts'], 'count': len(p['values']),
            })
        return {'meters': out}

    @r.get("/api/meters/{device_id}")
    async def get_meter(device_id: str):
        """Live values for one device as JSON (Solar-API style), keyed by name."""
        dev_cfg = config.get_device(device_id)
        if dev_cfg is None or not dev_cfg.http_output_enabled:
            # Same 404 whether the device is unknown or simply not exposed — don't
            # leak which device ids exist to an unauthenticated puller.
            raise HTTPException(status_code=404,
                                detail="no JSON feed for this device")
        return _meter_payload(dev_cfg)

    def _endpoint_history_registers(pid: str):
        """The aggregate series a ENDPOINT writes: the canonical names its units
        contribute (by the aggregator's own rules), the derived power factor,
        and the unit census. Derived from configuration, not from live values,
        so the picker is honest before the first reading of the day."""
        from ..devices.endpoint_aggregator import aggregation_rule, endpoint_totals
        seen = {}
        ops = {"sum": "total", "avg": "average", "min": "min", "max": "max",
               "spread": "spread"}
        own = endpoint_totals(config, pid)
        for d in config.endpoint_devices(pid):
            # the union across the unit's sources (its root file is empty
            # when it is read through per-source files)
            regs = config.unit_registers(d)
            for x in regs:
                decl = getattr(x, "aggregates", None) or {}
                # the totals the template declares (or the operator's own),
                # labelled after their source field — numeric ones only: a
                # `mode` total is text and has no series
                for out, op in decl.items():
                    op = (own.get(out) or {}).get("op", op)
                    if out in seen or op not in ops:
                        continue
                    seen[out] = {"name": out,
                                 "label": f"{getattr(x, 'label', '') or x.name} ({ops[op]})",
                                 "unit": getattr(x, "unit", "")}
                if (decl or not getattr(x, "influxdb_enabled", False)
                        or x.name in seen or not aggregation_rule(x.name)):
                    continue
                seen[x.name] = {"name": x.name,
                                "label": getattr(x, "label", "") or x.name,
                                "unit": getattr(x, "unit", "")}
            # totals the template declares on a CALCULATED field (a pack's
            # power is a formula) — they are written like any other
            for c in config.load_calculated(d.id):
                for out, op in (c.get("aggregates") or {}).items():
                    op = (own.get(out) or {}).get("op", op)
                    if out in seen or op not in ops:
                        continue
                    seen[out] = {"name": out,
                                 "label": f"{c.get('label') or c.get('name')} ({ops[op]})",
                                 "unit": c.get("unit") or ""}
        for out, t in own.items():
            if out not in seen and t.get("op") in ops:
                seen[out] = {"name": out, "label": out, "unit": ""}
        if "power_active_total" in seen and "power_apparent_total" in seen:
            seen["power_factor_total"] = {"name": "power_factor_total",
                                          "label": "System power factor",
                                          "unit": ""}
        for nm, lbl in (("units_online", "Units online"),
                        ("units_total", "Units total")):
            seen[nm] = {"name": nm, "label": lbl, "unit": ""}
        return list(seen.values())

    def _past(device: str, group: str = "") -> List[Dict]:
        """What this device, or this installation in its totals, recorded and has no more (F12): another
        template, a row taken out. The label and the unit are the dictionary's, which its names promise;
        '' where the name is not in it. Raises when the database does not answer."""
        pub = ctx.influxdb_publisher
        dev = config.get_device(device or config.primary_id)
        if pub is None or not pub.config.enabled:
            return []
        if dev is None and not (device and config.get_raw_endpoint(device) is not None):
            return []
        now = {x["name"] for x in _history_registers(device)["registers"]}
        bucket, tag = device_influx(config, device)
        out = []
        for name in (pub.names_kept(bucket, dev.influxdb_device_tag) if dev is not None else pub.totals_kept(bucket, tag, group)):
            if name not in now:
                meta = field_meta(name) or {}
                out.append({"name": name, "label": meta.get("label") or name, "unit": meta.get("unit") or ""})
        return out

    def _past_source(src, device: str):
        """Where a measurement of the past is read: always by the device's own tag. The primary is
        read without one, and a name it no longer measures may be another device's in the same bucket."""
        dev = config.get_device(device or config.primary_id)
        return src if src.device_tag or dev is None else replace(src, device_tag=dev.influxdb_device_tag)

    @r.get("/api/history/registers")
    async def history_registers(device: str = Query(default=""), past: bool = Query(default=False), group: str = Query(default="")):
        """Registers with InfluxDB enabled — for the history view's picker.
        ``device`` selects a non-primary device's register set (Tier 2), or a
        ENDPOINT's aggregate series. ``past=true`` adds ``past``: what the device, or
        the installation in its totals, recorded before and has no more (``group``: of a
        later group, as for ``/api/history``)."""
        out = _history_registers(device)
        if past:
            try:
                out["past"] = await asyncio.to_thread(_past, device, group)
            except Exception as e:  # noqa: BLE001 — what it measures today is known without the database
                raise influx_failed(ctx.influxdb_publisher._not_answered(e))
        return out

    def _history_registers(device: str) -> Dict:
        dev = config.get_device(device) if device else None
        if device and dev is None and hasattr(config, "get_raw_endpoint") \
                and config.get_raw_endpoint(device) is not None:
            influxdb_publisher = ctx.influxdb_publisher
            return {"registers": _endpoint_history_registers(device),
                    "influx_enabled": bool(
                        influxdb_publisher
                        and getattr(influxdb_publisher.config, "enabled", False))}
        if dev is not None and not dev.primary:
            regs_src = config.unit_registers(dev)         # over every source it is read through
        else:
            regs_src = getattr(config, "selected_registers", [])
        regs = [{"name": x.name, "label": getattr(x, "label", "") or x.name,
                 "unit": getattr(x, "unit", "")}
                for x in regs_src
                if getattr(x, "influxdb_enabled", False)]
        # Calculated measurements are written to InfluxDB too (tag name=<name>,
        # field value) so their history is queryable by name — list them in the
        # picker as well, grouped as 'calculated'.
        calc_did = dev.id if dev is not None else config.primary_id
        for c in config.load_calculated(calc_did):
            if c.get('name') and c.get('influxdb', True):      # one kept off InfluxDB has no history
                regs.append({"name": c['name'], "label": c.get('label') or c['name'],
                             "unit": c.get('unit', ''), "calculated": True})
        influxdb_publisher = ctx.influxdb_publisher
        influx_on = bool(influxdb_publisher and getattr(influxdb_publisher.config, "enabled", False))
        return {"registers": regs, "influx_enabled": influx_on}

    @r.get("/api/history")
    async def get_history(name: str = Query(...),
                          start: str = Query("-6h"), stop: str = Query("now()"),
                          every: str = Query("1m"), fn: str = Query("mean"),
                          measurement: Optional[str] = Query(None),
                          device: str = Query(default=""),
                          group: str = Query(default="")):
        """Aggregated history for a register, read back from InfluxDB.
        For an installation's total, ``group`` names a later group (empty =
        the first one, whose series carry no group tag).
        fn='all' returns mean/min/max series (for a band). ``device`` reads that
        device's bucket + tag (Tier 2)."""
        influxdb_publisher = history_db(ctx)
        src = history_source(config, device)
        if not src.device_tag and name not in {x["name"] for x in _history_registers(device)["registers"]}:
            src = _past_source(src, device)
        # off the event loop: a slow/hung InfluxDB must not stall the whole API
        res = await asyncio.to_thread(influxdb_publisher.query_history,
                                      name, start, stop, every, fn, measurement,
                                      src.bucket, src.device_tag, src.aggregate, group, src.hold)
        if "error" in res:
            raise influx_failed(res)
        return res

    @r.get("/api/history.csv")
    async def get_history_csv(request: Request, name: List[str] = Query(...), device: str = Query(default=""), group: str = Query(default=""),
                              start: str = Query("-24h"), stop: str = Query("now()"), every: str = Query("5m"),
                              fn: str = Query("mean"), format: str = Query("csv")):  # noqa: A002
        """The same history as a file (ADR-0091): a row per interval, a column per ``name`` (repeat it, up to 20).
        ``start`` / ``stop``: -6h, RFC 3339, or a plain date = that whole day of the installation. ``fn``: mean, min,
        max, last, or all (mean, min and max). ``format``: csv (for programs), excel, excel_comma (decimal comma).
        ``source`` in each row: points, or archive_5m. No row = nothing was recorded then."""
        pub, src = history_db(ctx), history_source(config, device)
        names = list(dict.fromkeys(name))
        try:
            if fn not in history_csv.VALUES:
                raise history_csv.BadQuestion("fn", f"fn must be one of {', '.join(history_csv.VALUES)}")
            if format not in STYLES:
                raise history_csv.BadQuestion("format", f"format must be one of {', '.join(STYLES)}")
            if len(names) > history_csv.MAX_NAMES:
                raise history_csv.BadQuestion("names", f"{history_csv.MAX_NAMES} measurements at most", limit=history_csv.MAX_NAMES)
            asked = history_csv.ask(start, stop, every, clock.zone(), clock.now())
            known = {x["name"]: x for x in _history_registers(device)["registers"]}
            missing = [n for n in names if n not in known]
            if missing:                                  # not measured today: it may have been before
                try:
                    known.update((x["name"], x) for x in await asyncio.to_thread(_past, device, group))
                except Exception as e:  # noqa: BLE001
                    raise influx_failed(pub._not_answered(e))
                src = _past_source(src, device)
                missing = [n for n in names if n not in known]
            if missing:
                raise history_csv.BadQuestion("unknown", f"no history is kept of: {', '.join(missing)[:200]}", names=missing[:5])
        except history_csv.BadQuestion as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)], "code": e.code, **e.more})
        style, tz = STYLES[format], clock.zone()
        columns = [history_csv.Column(n, known[n].get("label") or n, known[n].get("unit") or "") for n in names]

        stop_ = threading.Event()                        # nobody waits any more: the worker leaves off
        source = pub.history_export(src.bucket, src.device_tag, src.aggregate, group, asked.every, src.hold, stop_)

        async def run(what, *args):
            return await asyncio.get_running_loop().run_in_executor(history_export.WORKER, what, *args)
        try:                                              # what is wrong is said before a file begins
            cut_at, points = await run(source.plan, names, asked.start, asked.stop)
        except history_export.NotRead as e:
            raise influx_failed(e.res)
        except asyncio.CancelledError:
            stop_.set()
            raise
        if points > history_export.MAX_POINTS:
            raise HTTPException(status_code=422, detail={"code": "too_much", "points": points, "limit": history_export.MAX_POINTS, "errors": [
                f"{points} stored points to read, {history_export.MAX_POINTS} at most: ask for a shorter range or fewer measurements"]})

        def piece(a: float, b: float) -> str:
            rows = history_csv.table(lambda n, x, y: source.rows(n, x, y, cut_at), names, a, b, cut_at)
            return history_csv.lines(style, tz, asked, fn, rows)

        async def body():
            try:
                yield history_csv.header(style, columns, fn)
                for a, b in history_csv.stretches(asked, points):
                    yield await run(piece, a, b)
            except Exception as e:  # noqa: BLE001
                logger.warning("history export of %s broke off: %s", device or config.primary_id, e)
                cut(request)                             # a short file must not pass for a whole one
            finally:
                stop_.set()
        return StreamingResponse(body(), media_type="text/csv; charset=utf-8", headers=attachment(
            "history", device or config.primary_id, *dict.fromkeys(clock.local(t).strftime("%Y-%m-%d") for t in (asked.start, asked.stop - 1)), asked.text))

    return r
