# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The installation check (ADR-0094): what the values held and the last day of history say about the wiring and the
settings of each meter. Asks no device anything; the history is asked for one device at a time."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query

from multibus.catalog.device_kind import device_kind
from multibus.commissioning import install_check as ic
from multibus.devices import energy_overview as eo
from multibus.devices.endpoint_aggregator import sun_at
from multibus.outputs.alerting import sun_sleep

from ._shared import device_asleep, history_db, history_source, influx_failed

logger = logging.getLogger(__name__)
POWER = 'power_active_total'
DAY_S = 86400


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["points"])
    config, registry, templates = ctx.config, ctx.registry, ctx.template_registry
    one_at_a_time = asyncio.Lock()

    def _night(dev, quiet_for: float) -> bool:
        return templates is not None and sun_sleep.quiet_is_sleep(dev, templates.get, quiet_for, sun_at)

    def _units(dev) -> Dict[str, str]:
        return {x.name: str(x.unit or '').strip() for x in config.unit_registers(dev, shared=True)}

    def _has_battery(dev, units: Dict[str, str]) -> bool:
        """By what its template knows, not only by what somebody ticked."""
        tpls = [templates.get(t) for t in {dev.template, *(s.template for s in dev.sources or [])} if t] if templates is not None else []
        names = {*units, *(r.name for t in tpls if t is not None for r in t.registers)}
        return any('battery' in n or n in ('soc', 'state_of_charge') for n in names)

    def _counters(dev, units: Dict[str, str]) -> Optional[Tuple[str, Optional[str], bool]]:
        """(in, out, signed): only counters of the point the power is of. A meter's import and export are; a hybrid's are the
        grid's while its power is the inverter's, and with a battery what it made is not what it gives."""
        kind = device_kind(dev, templates)[0]

        def is_wh(name):
            return units.get(name) in ic.ENERGY_WH
        if units.get(POWER) not in ic.WATTS:
            return None
        if kind == 'meter' and is_wh('energy_active_import'):
            return 'energy_active_import', 'energy_active_export' if is_wh('energy_active_export') else None, True
        if kind == 'inverter' and is_wh('energy_active_generated') and not _has_battery(dev, units):
            return 'energy_active_generated', None, False
        return None

    def _sign(dev) -> float:
        """-1 for a grid or consumption meter whose power is set on the dashboard as positive when it exports."""
        for role, src in eo.stored(config).items():
            for s in src if isinstance(src, list) else [src]:
                if isinstance(s, dict) and (s.get('device') == dev.id or (s.get('endpoint') and s.get('endpoint') == dev.endpoint_id)) and s.get('power') == POWER and s.get('positive_is') == 'export':
                    return -1.0
        return 1.0

    @r.get("/api/install-check")
    def get_install_check():
        """Every device that reads an AC circuit, with what its values say now: ``found: [{code, level, …}]``, level
        ``wrong`` / ``look`` / ``ok`` / ``info``. ``place``: solar, grid, battery and consumption held against each other.
        ``counters``: its energy can be checked with ``/api/install-check/counters``."""
        devices: List[Dict[str, Any]] = []
        pub = ctx.influxdb_publisher
        history = pub is not None and pub.config.enabled
        for dev in config.devices:
            if not getattr(dev, 'enabled', True):
                continue
            try:
                units = _units(dev)
                if not ic.applies(list(units)):
                    continue
                _i, _d, client = registry.find(dev.id)
                at: Dict[str, float] = {}
                v = ic.values(registry.store_for(dev.id) or {}, eo.entry_of, eo.is_fresh, at)
                kind = device_kind(dev, templates)[0]
                state = 'read' if v else 'asleep' if client is not None and device_asleep(dev, client, templates.get) else 'silent'
                devices.append({'id': dev.id, 'name': getattr(dev, 'name', '') or dev.id, 'kind': kind, 'state': state,
                                'found': ic.live(v, kind == 'meter', at) if v else [], 'counters': history and _counters(dev, units) is not None})
            except Exception:  # noqa: BLE001 — one unreadable device is said, the others are checked
                logger.warning("installation check: %s could not be checked", dev.id, exc_info=True)
                devices.append({'id': dev.id, 'name': getattr(dev, 'name', '') or dev.id, 'kind': '', 'state': 'failed', 'found': [], 'counters': False})
        return {'ts': time.time(), 'place': ic.place(eo.now(config, registry, _night), eo.tolerance), 'devices': devices}

    @r.get("/api/install-check/counters")
    async def get_install_check_counters(device: str = Query(...)):
        """The energy counters of one device against its power, over the last 24 hours of history (InfluxDB)."""
        dev = config.get_device(device)
        if dev is None:
            raise HTTPException(status_code=404, detail="device not found")
        pub = history_db(ctx)

        def ask() -> Dict[str, Any]:
            units = _units(dev)
            what = _counters(dev, units)
            if what is None:
                raise HTTPException(status_code=422, detail="this device has no power and energy counter to compare")
            src = history_source(config, device)
            # whole windows, the same for every series
            end = int(time.time()) // ic.STEP_S * ic.STEP_S
            start, stop = (datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') for t in (end - DAY_S, end))

            def series(name: Optional[str], fn: str, factor: float) -> Optional[ic.Series]:
                if name is None:
                    return None
                res = pub.query_history(name, start=start, stop=stop, every=f'{ic.STEP_S // 60}m', fn=fn, bucket=src.bucket,
                                        device_tag=src.device_tag, aggregate=src.aggregate, hold=src.hold)
                if res.get('error'):
                    raise influx_failed(res)
                return [(datetime.fromisoformat(p['t'].replace('Z', '+00:00')).timestamp(), p['v'] * factor)
                        for p in res['series'] if isinstance(p.get('v'), (int, float))]
            into, out_, signed = what
            power = series(POWER, 'mean', ic.WATTS[units[POWER]] * _sign(dev)) or []
            if len(power) < ic.MIN_WINDOWS:
                return ic.counters(power, None, None)
            return ic.counters(power, series(into, 'last', ic.ENERGY_WH[units[into]]),
                               series(out_, 'last', ic.ENERGY_WH[units[out_]]) if out_ else None, signed)
        async with one_at_a_time:
            return await asyncio.to_thread(ask)

    return r
