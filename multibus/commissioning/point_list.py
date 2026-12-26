# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The point list of the whole installation (ADR-0074): every measurement every device reads, where
it comes from, under which name it goes out, and what it says now. For the engineer who maps it
into a SCADA, and for the acceptance report. Reads nothing from any device."""
from __future__ import annotations

import csv
import io
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from multibus.commissioning.preview import ABSURD, quality_of

COLUMNS = ('tag', 'device', 'device_name', 'name', 'label', 'unit', 'type', 'source', 'address', 'scale', 'scale_from', 'offset',
           'interval_s', 'access', 'min', 'max', 'mqtt_topic', 'influx_measurement', 'opcua_node', 'value',
           'quality', 'read_at', 'device_state', 'verify')
# good: read within its own rhythm; verify: read as well, but no such value is likely (its type, scale or byte order);
# held: read, but its device does not answer now; old: read, but not lately; missing: never read; off: its device is
# switched off
QUALITIES = ('good', 'verify', 'held', 'old', 'missing', 'off')
# what only grows or only numbers (energy, a moment, a volume, a serial number) is not doubted for being large
COUNTED = ('wh', 'varh', 'vah', 's', 'sec', 'm³', 'm3', 'l', 'b', '')
ABSURD_COUNT = 1e15
SILENT = ('reconnecting', 'stale', 'down')          # the states of a device (ADR-0054) whose values are only held


def _source(dev, reg) -> tuple:
    """(what kind of source, its address there)."""
    if getattr(reg, 'can_id', None) is not None:
        return 'can', f"0x{reg.can_id:X} bit {getattr(reg, 'start_bit', 0) or 0}"
    if getattr(reg, 'topic', ''):
        return 'mqtt', reg.topic + (f" · {reg.json_path}" if reg.json_path else '')
    if getattr(reg, 'json_path', ''):
        return ('mqtt' if dev.protocol == 'mqtt' else 'http'), reg.json_path
    return (getattr(reg, 'register_type', '') or 'holding'), reg.address


def _doubtful(reg, value) -> bool:
    """The preview's own judgement on the value held. Its raw words are not kept: no cause is named."""
    unit = str(reg.unit or '').strip().lower()
    counted = unit in COUNTED or unit[1:] in COUNTED[:3]            # kWh, Mvarh …
    tiny = isinstance(value, float) and 0 < abs(value) < 1e-9       # a float whose words are swapped
    return tiny or quality_of(reg, value, absurd=ABSURD_COUNT if counted else ABSURD) != 'ok'


def _stale_after(entry: Dict[str, Any], interval: Optional[float]) -> float:
    return max(4 * float(entry.get('interval') or interval or 30), 60.0)


def device_points(dev, regs: Iterable[Any], store: Dict[Any, Dict], *, groups: Optional[Dict[str, Any]] = None,
                  calculated: Iterable[str] = (), topic: Optional[Callable[[Any], str]] = None,
                  rule: Optional[Callable[[Any], tuple]] = None, opcua: bool = False,
                  influx: Optional[Callable[[Any], str]] = None, state: str = '',
                  now: Optional[float] = None) -> List[Dict[str, Any]]:
    """``topic`` / ``influx``: the name on that output, None when it is off for everyone. ``rule``:
    (access ``R`` / ``RW`` / ``command``, the template row with its limits). ``state``: the device's own
    word (ADR-0054); in one of ``SILENT`` its values are held, however recent."""
    now, out, seen, calc = time.time() if now is None else now, [], set(), set(calculated)
    by_name = {e.get('name'): e for e in list((store or {}).values()) if e.get('name')}
    chosen = set(getattr(dev, 'opcua_fields', None) or ())
    for reg in regs:
        if not reg.name or reg.name in seen:
            continue
        seen.add(reg.name)
        e = by_name.get(reg.name) or {}
        kind, address = ('calculated', '') if reg.name in calc else _source(dev, reg)
        g = (groups or {}).get(reg.poll_group)
        interval = e.get('interval') or getattr(g, 'interval', None)
        value, ts = e.get('value'), e.get('ts')
        if not dev.enabled:
            quality, value, ts = 'off', None, None
        elif value is None or ts is None:
            quality = 'missing'
        elif state in SILENT:
            quality = 'held'
        else:
            quality = 'good' if now - ts <= _stale_after(e, interval) else 'old'
        doubt = value is not None and _doubtful(reg, value)
        if doubt and quality == 'good':
            quality = 'verify'
        access, w = rule(reg) if rule is not None and kind in ('holding', 'coil') else ('R', None)
        bounds = w is not None and access != 'R'
        text = bool(getattr(reg, 'enum', None) or getattr(reg, 'bits', None))
        out.append({
            'tag': f'{dev.id}/{reg.name}', 'device': dev.id, 'device_name': dev.name or dev.id, 'name': reg.name,
            'label': reg.label or reg.name, 'unit': reg.unit or '', 'type': 'text' if text else reg.data_type or '',
            'source': kind, 'address': address, 'scale': reg.scale,
            'scale_from': getattr(reg, 'scale_from', '') or '', 'offset': reg.offset, 'interval_s': interval,
            'access': access,
            'min': getattr(w, 'write_min', None) if bounds else None,
            'max': getattr(w, 'write_max', None) if bounds else None,
            'mqtt_topic': topic(reg) if topic is not None and dev.enabled and reg.mqtt_enabled and dev.mqtt_enabled else '',
            'influx_measurement': influx(reg) if influx is not None and dev.enabled and reg.influxdb_enabled and dev.influxdb_enabled else '',
            'opcua_node': (f'Devices/{dev.id}/{reg.name}'
                           if opcua and dev.enabled and dev.opcua_enabled and (not chosen or reg.name in chosen) else ''),
            'value': value, 'quality': quality, 'read_at': ts,
            'device_state': state if quality == 'held' else '', 'verify': doubt})
    return out


def counts(points: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    out = dict.fromkeys(QUALITIES, 0)
    for p in points:
        out[p['quality']] += 1
    return out


def as_csv(points: Iterable[Dict[str, Any]]) -> str:
    """For a spreadsheet: a text that would be run as a formula is quoted, a time is ISO with its zone."""
    def cell(v):
        if isinstance(v, bool) or v is None:
            return '' if v is None else str(v)
        if isinstance(v, (int, float)):
            return v
        s = str(v)
        return "'" + s if s[:1] in ('=', '+', '-', '@', '\t', '\r') else s
    from datetime import datetime, timezone
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for p in points:
        row = dict(p, read_at=datetime.fromtimestamp(p['read_at'], timezone.utc).isoformat(timespec='seconds')
                   if p['read_at'] else '')
        w.writerow([cell(row[c]) for c in COLUMNS])
    return buf.getvalue()
