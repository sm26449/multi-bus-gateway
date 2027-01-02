# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The energy overview: what it shows now, today's energy, and its setup (ADR-0067)."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any, Dict

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from multibus.core import sun
from multibus.devices import energy_overview as eo
from multibus.devices.endpoint_aggregator import sun_at
from multibus.outputs.alerting import sun_sleep

from .. import write_guard
from ._shared import saved_or_undone

logger = logging.getLogger("multibus.api")
TODAY_CACHE_S = 60.0


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["overview"])
    config, registry, templates = ctx.config, ctx.registry, ctx.template_registry
    attributes, auth_state = ctx.attributes, ctx.auth_state
    held: Dict[str, Any] = {"key": None, "at": 0.0, "answer": None}
    asking = asyncio.Lock()
    save_lock = threading.Lock()

    def _night(dev, quiet_for: float) -> bool:
        # the rule its alerts and its state on every page follow (NIGHT-DEV-1)
        return templates is not None and sun_sleep.quiet_is_sleep(dev, templates.get, quiet_for, sun_at)

    def _dark_from(place: str):
        loc = attributes.place_location(place) if attributes is not None else None
        return sun.low_since(loc[0], loc[1], time.time()) if loc else None

    def _rev() -> str:
        return write_guard.rev(getattr(config, 'energy_overview', None) or {})

    def _check(if_match: str, kw: Dict) -> None:
        tag = _rev()
        if not write_guard.matches(if_match, tag):
            raise HTTPException(status_code=412, detail={
                "errors": ["If-Match: the energy overview changed since it was read — reload it "
                           "and apply the change again"],
                "current": getattr(config, 'energy_overview', None) or {}, "etag": tag})

    @r.get("/api/overview")
    def get_overview():
        """Solar, grid, battery and consumption right now, in W: solar + generating, grid +
        importing, battery + charging. ``balance`` only when every role is answered for."""
        return eo.now(config, registry, _night)

    def _today(cfg: Dict[str, Any]) -> Dict[str, Any]:
        midnight, day = eo.midnight_of(config.ui.timezone or "Europe/Bucharest")
        rows = eo.items(config, registry, _night, cfg, midnight, _dark_from)
        influx = ctx.influxdb_publisher                       # request-time (rebindable)
        ask = [x for x in rows if (x.get('off') or not x['daily']) and x['factor'] is not None]
        got: Dict[int, Any] = {}
        if ask and influx is not None and influx.config.enabled:
            answers = influx.counters_around(
                [{"bucket": x['dev'].influxdb_bucket, "device": x['dev'].influxdb_device_tag,
                  "name": x['field']} for x in ask], midnight)
            got = {id(x): a for x, a in zip(ask, answers)}
        return {"day": day, "at": time.time(),
                "roles": eo.today(rows, lambda x: got.get(id(x)), cfg, midnight)}

    @r.get("/api/overview/today")
    async def get_overview_today():
        """Energy since the local midnight, in kWh, from the counters' history (InfluxDB) and
        their live values. Asked at most once a minute, whoever looks."""
        async with asking:
            cfg = eo.stored(config)               # inside: a save may have come while waiting
            if not cfg:
                return {"roles": {}}
            key = (_rev(), getattr(config, 'generation', 0),
                   eo.midnight_of(config.ui.timezone or "Europe/Bucharest")[1])
            if held["key"] != key or time.monotonic() - held["at"] > TODAY_CACHE_S:
                held["answer"] = await asyncio.to_thread(_today, cfg)
                held["key"], held["at"] = key, time.monotonic()
            return held["answer"]

    @r.get("/api/overview/config")
    def get_overview_config(request: Request, response: Response):
        """The setup, what can be chosen for it and a proposal (never used until saved)."""
        if auth_state.enabled and getattr(request.state, "role", None) != "admin":
            raise HTTPException(status_code=403, detail="the setup requires the admin role")
        response.headers["ETag"] = _rev()
        sources = eo.offered(config, registry, templates)

        def grid_role(did: str) -> Dict[str, Any]:
            try:
                got = attributes.get('device', did, exact=True)
            except Exception:  # noqa: BLE001 — no attributes: nothing to go by
                return {}
            return (got.get('attributes') or {}).get('grid_connection') or {}
        return {"config": getattr(config, 'energy_overview', None) or {}, "sources": sources,
                "proposal": eo.proposal(sources, grid_role)}

    @r.put("/api/overview/config")
    @write_guard.guarded('own-rev', check=_check, tag=lambda kw: _rev(), lock=lambda kw: save_lock)
    def set_overview_config(payload: Dict = Body(...)):
        """Store the whole setup; ``{}`` removes it."""
        clean, errs = eo.check(payload)
        reader = eo.Reader(config, registry)
        for role in eo.SIGNS:
            for i, src in enumerate(eo.sources_of(role, clean)):
                where = f'solar[{i}]' if role == 'solar' else role
                if not any(k == where or k.startswith(where + '.') for k in errs) and reader.units(src) is None:
                    errs[where] = f"{src.get('device') or src.get('endpoint')!r} does not exist"
        for k, v in (reader.counted_twice(clean) if not errs else {}).items():
            errs[k] = v
        if errs:
            raise HTTPException(status_code=422, detail={
                "errors": [f"{k}: {v}" for k, v in errs.items()], "fields": errs})
        with saved_or_undone(config, config, 'energy_overview'):
            config.energy_overview = clean
        return {"status": "ok", "config": clean}

    return r
