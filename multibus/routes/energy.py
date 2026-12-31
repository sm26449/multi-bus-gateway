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
"""Energy tab — cumulative-counter selection + monthly report (InfluxDB).

Moved verbatim from create_api(). The InfluxDB publisher is read from ctx at
REQUEST time (never captured in build) — /api/config/apply may rebind it.
"""
from __future__ import annotations

import asyncio
import threading
from functools import partial
from typing import Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import Response

from .. import write_guard

from ..devices.energy_overview import is_daily
from multibus.core import clock
from multibus.core.csv_cells import STYLES, attachment
from multibus.outputs import history_csv, history_export
from ._shared import device_influx, history_db, influx_failed

# Energy fields are cumulative counters (Wh/varh/VAh). Different meters expose
# different ones, so the Energy tab reads the DEVICE's own selection instead of
# a fixed Janitza-only list; base Wh/varh/VAh counters are shown in k-units.
_ENERGY_UNITS = {'wh', 'kwh', 'mwh', 'varh', 'kvarh', 'vah', 'kvah'}


def _energy_field_from_reg(r):
    u = (getattr(r, 'unit', '') or '').strip()
    ul = u.lower()
    if ul not in _ENERGY_UNITS:
        return None
    div, unit = (1000, 'k' + u) if ul in ('wh', 'varh', 'vah') else (1, u)
    return {"name": r.name, "label": r.label or r.name, "unit": unit, "div": div}


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["energy"])
    config, registry = ctx.config, ctx.registry

    def _energy_device(device):
        return device or next((d.id for d in config.devices if d.primary), "")

    def _energy_candidates(device_id):
        _i, dev_cfg, _c = registry.find(device_id)
        if dev_cfg is None:
            return []
        regs = config.unit_registers(dev_cfg)             # over every source it is read through
        # a meter on the device's supply counts as the device's own counter
        from types import SimpleNamespace
        from ..devices.linked_meter import linked_calcs
        regs = list(regs) + [SimpleNamespace(**{k: c[k] for k in ('name', 'label', 'unit')})
                             for c in linked_calcs(config, dev_cfg) if c['name'] == 'energy_electric']
        return [f for f in (_energy_field_from_reg(x) for x in regs) if f]

    def _energy_regs(device):
        """The counters to total for a device: its saved selection, else the
        auto-detected candidates, else the legacy Janitza defaults (primary only)."""
        did = _energy_device(device)
        regs = config.load_energy_fields(did) or _energy_candidates(did)
        if not regs and did and (not device or registry.find(did)[1] and registry.find(did)[1].primary):
            regs = [
                {"name": "energy_active_import", "label": "Consumption (import)", "unit": "kWh", "div": 1000},
                {"name": "energy_active_export", "label": "Injection (export)", "unit": "kWh", "div": 1000},
                {"name": "_QH[4]", "label": "Reactive", "unit": "kvarh", "div": 1000},
                {"name": "_WH_S[4]", "label": "Apparent", "unit": "kVAh", "div": 1000},
            ]
        return regs

    # the selection lives in its own file: its own revision (ADR-0030)
    def _fields_rev(did):
        return write_guard.rev(config.load_energy_fields(did) or [])

    def _fields_check(if_match: str, kw: Dict) -> None:
        did = _energy_device(kw.get("device", ""))
        if not any(d.id == did for d in config.devices):
            return                     # the route answers 404, never a read of a path
        tag = _fields_rev(did)
        if not write_guard.matches(if_match, tag):
            raise HTTPException(status_code=412, detail={
                "errors": ["If-Match: the Energy fields changed since they were read — "
                           "reload them and apply the change again"],
                "current": {"device": did, "selected": config.load_energy_fields(did) or []},
                "etag": tag})

    def _fields_tag(kw: Dict):
        did = _energy_device(kw.get("device", ""))
        return _fields_rev(did) if any(d.id == did for d in config.devices) else None

    @r.get("/api/energy/fields")
    async def get_energy_fields(response: Response, device: str = Query(default="")):
        """The device's Energy-tab field selection + the auto-detected candidates
        (every cumulative energy counter in its polled registers), with the
        selection's ``ETag`` (what ``If-Match`` names on the POST)."""
        did = _energy_device(device)
        response.headers["ETag"] = _fields_rev(did)
        return {"device": did, "candidates": _energy_candidates(did),
                "selected": config.load_energy_fields(did)}

    @r.post("/api/energy/fields")
    @write_guard.guarded('own-rev', check=_fields_check, tag=_fields_tag)
    async def set_energy_fields(payload: Dict = Body(...), device: str = Query(default="")):
        """Save which cumulative counters the Energy tab totals for this device."""
        did = _energy_device(device)
        # the device must exist — never let an arbitrary id become a write path
        if not any(d.id == did for d in config.devices):
            raise HTTPException(status_code=404, detail="device not found")
        fields = payload.get("fields") if isinstance(payload, dict) else payload
        if not isinstance(fields, list):
            raise HTTPException(status_code=422, detail={"errors": ["fields must be a list"]})
        clean = [{"name": str(f["name"]), "label": str(f.get("label") or f["name"]),
                  "unit": str(f.get("unit") or ""), "div": (float(f.get("div") or 1) or 1)}
                 for f in fields if isinstance(f, dict) and f.get("name")]
        config.save_energy_fields(did, clean)
        return {"status": "ok", "device": did, "selected": clean}

    @r.get("/api/energy/monthly")
    async def energy_monthly(year: int = Query(...), month: int = Query(..., ge=1, le=12),
                             device: str = Query(default="")):
        """Energy for a calendar month: monthly totals (deltas of the device's
        cumulative counters) + a per-day breakdown, from InfluxDB."""
        res = await asyncio.to_thread(_question(device), year, month)
        if "error" in res:
            raise influx_failed(res)
        return res

    def _question(device: str):
        """(year, month) → the report of this device's counters."""
        influxdb_publisher = history_db(ctx)
        regs = _energy_regs(device)
        try:
            bucket, device_tag = device_influx(config, device)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        tz = (config.ui.timezone or "Europe/Bucharest")
        dev = registry.find(_energy_device(device))[1]
        regs = [{**f, "daily": dev is not None and is_daily(config, dev, f["name"])} for f in regs]
        raw = config.get_raw_device(dev.id) if dev is not None else None
        marks = [m['ts'] for m in ((raw or {}).get('energy_counter_resets') or [])
                 if isinstance(m, dict) and isinstance(m.get('ts'), (int, float))]
        return lambda year, month: influxdb_publisher.energy_report(year, month, regs, tz, bucket, device_tag, marks)

    @r.get("/api/energy.csv")
    async def energy_csv(year: int = Query(..., ge=1970, le=2200), month: Optional[int] = Query(None, ge=1, le=12),
                         by: str = Query("day"), device: str = Query(default=""), format: str = Query("csv")):  # noqa: A002
        """The Energy page's figures as a file (ADR-0091): a month, or a whole year without ``month``, a row per
        day or per month (``by``). ``format`` as for ``/api/history.csv``. An unknown figure is an empty cell."""
        wrong = [f"{k} must be one of {', '.join(of)}" for k, v, of in (("by", by, ("day", "month")), ("format", format, STYLES)) if v not in of]
        now = clock.local()
        months = [m for m in ([month] if month else range(1, 13)) if (year, m) <= (now.year, now.month)]
        if not months:
            wrong.append("that month has not begun yet")
        if wrong:
            raise HTTPException(status_code=422, detail={"errors": wrong})
        ask, got, gentle = _question(device), [], history_export.Gentle(threading.Event())
        for m in months:                                 # in the one line all exports stand in
            res = await asyncio.get_running_loop().run_in_executor(history_export.WORKER, gentle, partial(ask, year, m))
            if "error" in res:
                raise influx_failed(res)
            got.append(res)
        if not got[0]["totals"]:
            raise HTTPException(status_code=422, detail={"errors": ["no energy counter is totalled for this device"], "code": "no_counters"})
        return Response(history_csv.energy(STYLES[format], by, got), media_type="text/csv; charset=utf-8",
                        headers=attachment("energy", _energy_device(device), f"{year}-{month:02d}" if month else year, f"by-{by}"))

    return r
