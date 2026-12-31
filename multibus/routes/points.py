# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The point list of the installation, as JSON and CSV (ADR-0074). Reads the configuration and the
values held; asks no device anything."""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from multibus import __version__
from multibus.commissioning import point_list
from multibus.devices.device_registry import client_verdict
from multibus.outputs.influxdb_publisher import get_measurement

from ._shared import device_asleep

logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["points"])
    config, registry = ctx.config, ctx.registry

    def _access(dev, reg):
        rtype = reg.register_type or 'holding'
        row = ctx.write_rule(dev, reg.address, rtype)
        return ctx.write_access(dev, reg.address, rtype, row), row

    def _state(dev) -> str:
        """The device's own word, as every page says it (ADR-0054); asleep is not a fault."""
        _i, _d, client = registry.find(dev.id)
        if not dev.enabled or client is None or device_asleep(dev, client, ctx.template_registry.get):
            return ''
        word, cause, _hv = client_verdict(client)
        return cause or word

    def _sleeps(dev) -> bool:
        _i, _d, client = registry.find(dev.id)
        if not dev.enabled or client is None:
            return False
        return bool(device_asleep(dev, client, ctx.template_registry.get) or client_verdict(client)[2].get('sources_asleep'))

    def _points(device: str):
        devs = [d for d in config.devices if not device or d.id == device]
        if device and not devs:
            raise HTTPException(status_code=404, detail="device not found")
        mqtt, out, failed = ctx.mqtt_publisher, [], []
        for dev in devs:
            try:
                _regs, groups = config.load_device_registers(dev)
                calc = [e['_reg'] for e in ctx.calc_engine.store.get(dev.id, []) if e.get('_reg') is not None]
                prefix = None if dev.primary else dev.mqtt_topic_prefix
                out += point_list.device_points(
                    dev, [*config.unit_registers(dev), *calc], registry.store_for(dev.id) or {}, groups=groups,
                    calculated=[c.name for c in calc],
                    # `enabled` as well: a publisher switched off keeps its object
                    topic=(lambda reg, p=prefix: mqtt._build_topic(reg, p)) if mqtt is not None and config.mqtt.enabled else None,
                    rule=lambda reg, d=dev: _access(d, reg),
                    opcua=bool(config.opcua.enabled), influx=get_measurement if config.influxdb.enabled else None,
                    state=_state(dev))
            except Exception:  # noqa: BLE001 — one unreadable device is named, the others are listed
                logger.warning("point list: %s could not be listed", dev.id, exc_info=True)
                failed.append(dev.id)
        return out, failed

    @r.get("/api/points")
    def get_points(device: str = Query(default="")):
        """Every point of the installation (or of one device): source, names on every output, value,
        quality (``good`` / ``verify`` / ``held`` / ``old`` / ``missing`` / ``off``) and when it was read. ``failed``: devices
        whose list could not be made. ``asleep``: devices quiet with the sun, whole or by one of their sources."""
        pts, failed = _points(device)
        asleep = [d.id for d in config.devices if (not device or d.id == device) and _sleeps(d)]
        return {"ts": round(time.time(), 1), "version": __version__, "points": pts, "counts": point_list.counts(pts), "failed": failed, "asleep": asleep}

    @r.get("/api/points.csv")
    def get_points_csv(device: str = Query(default="")):
        """The same list for a spreadsheet or a SCADA import."""
        pts, failed = _points(device)
        head = {"Content-Disposition": 'attachment; filename="points.csv"'}
        if failed:
            head["X-Failed-Devices"] = ",".join(failed)
        return Response(point_list.as_csv(pts), media_type="text/csv; charset=utf-8", headers=head)

    return r
