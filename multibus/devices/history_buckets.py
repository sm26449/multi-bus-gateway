# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Which buckets the configuration writes to, and how long a value of each device stands (ADR-0078)."""
from __future__ import annotations

from typing import Any, Dict, List

from multibus.core.config import heartbeat_seconds
from multibus.devices.device_summary import poll_intervals
from multibus.devices.endpoint_aggregator import endpoint_bucket
from multibus.core.history_windows import hold_for


def device_hold(config, dev) -> float:
    """0 = the heartbeat is off: a value stands while its device writes."""
    ix = config.influxdb
    beat = ix.heartbeat_interval if dev.influxdb_heartbeat_s is None else dev.influxdb_heartbeat_s
    every_time = (dev.influxdb_publish_mode or ix.publish_mode) == 'all'
    if not beat and not every_time:
        return 0.0
    gap = ix.write_interval if dev.influxdb_write_interval_s is None else dev.influxdb_write_interval_s
    return hold_for(0 if every_time else beat, gap or 0, max(poll_intervals(config, dev) or [0]))


def general_hold(config) -> float:
    ix = config.influxdb
    return hold_for(ix.heartbeat_interval, ix.write_interval) if ix.heartbeat_interval else 0.0


def endpoint_hold(config, raw: Dict[str, Any]) -> float:
    """An installation's totals: its own heartbeat, else the gateway's."""
    own = heartbeat_seconds((raw.get('influxdb') or {}).get('heartbeat_interval'))
    beat = config.influxdb.heartbeat_interval if own is None else own
    return hold_for(beat, 10) if beat else 0.0


def specs(config) -> List[Dict[str, Any]]:
    """Every bucket the configuration writes to, with the hold of each device in it."""
    ix = config.influxdb
    general = general_hold(config)
    out: Dict[str, Dict[str, float]] = {}

    def add(bucket, tag=None, hold=general):
        if bucket:
            holds = out.setdefault(str(bucket), {'': general})
            if tag:
                holds[str(tag)] = hold
    for dev in config.devices:
        if dev.influxdb_enabled:
            add(dev.influxdb_bucket or ix.bucket, dev.influxdb_device_tag or ('janitza_umg512' if dev.primary else dev.id),
                device_hold(config, dev))
    for raw in getattr(config, '_raw_endpoints', None) or []:
        eid = str(raw.get('id') or '')
        block = raw.get('influxdb') or {}
        if eid and block.get('enabled', True):
            add(endpoint_bucket(raw, eid), eid, endpoint_hold(config, raw))
            for o in block.get('outputs') or []:
                if isinstance(o, dict) and o.get('bucket'):
                    add(str(o['bucket']).replace('${endpoint_id}', eid), eid, endpoint_hold(config, raw))
    add(ix.bucket)
    return [{'bucket': b, 'holds': h} for b, h in out.items()]


def names(config) -> List[str]:
    return [s['bucket'] for s in specs(config)]
