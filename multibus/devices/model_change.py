# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A device given another model reads the new model's measurements.

Not a template update (catalog/template_refresh.py: the same map, corrected;
the operator reviews it and ticks). Here the hardware is another one: the old
addresses mean nothing on it, so nothing of how a value is READ survives.

stays   a value both maps name: where and how it is read, its unit and how it
        is decoded are the new map's; what the operator decided about it (its
        outputs and topic, how it is shown, its thresholds) is kept, and so
        are its label and poll group where they were changed by hand
new     the values a new device of this model starts with
gone    what the new map does not have

Pure: rows in, rows out. The file, the config entry and the restart are the
caller's (api/device_service.py), which stores all of it or none.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from multibus.catalog.template_refresh import _TemplateRows
from multibus.codec.can_signal import CAN_FIELDS
from multibus.core.protocols import normalize_register_type
from multibus.devices.device_seed import seed_row, seeded_rows

# how a value is read, measured and decoded: the map's, never carried over
MAP_KEYS = frozenset(('name', 'address', 'register_type', 'fc', 'data_type', 'json_path', 'topic', 'scale', 'offset',
                      'scale_from', 'nan', 'monotonic', 'part_of', 'enum', 'bits', 'mask', 'shift', 'format', 'unit', 'device_class',
                      'state_class', 'aggregates') + tuple(CAN_FIELDS))
# what the map proposes and the operator may have changed: kept when changed
PROPOSED_KEYS = ('label', 'description', 'category', 'poll_group', 'icon', 'entity_category',
                 'enabled_by_default', 'suggested_display_precision')
# bounds in the old unit would refuse every reading in another one
UNIT_BOUND_KEYS = ('valid_min', 'valid_max', 'thresholds')


def _place(row: Dict[str, Any]) -> Tuple[str, Any]:
    return normalize_register_type(row.get('register_type') or row.get('fc')), row.get('address')


def _carried(old: Dict[str, Any], was: Optional[Dict[str, Any]], new: Dict[str, Any]) -> Dict[str, Any]:
    """The new map's row with the operator's settings of the old one. ``was``:
    the row as the old map seeds it (None: that map is not in the library)."""
    out = dict(new)
    other_unit = (old.get('unit') or '') != (new.get('unit') or '')
    for k, v in old.items():
        if k in MAP_KEYS or (other_unit and k in UNIT_BOUND_KEYS):
            continue
        if k in PROPOSED_KEYS:
            theirs = k in ('label', 'poll_group') if was is None else v != was.get(k)
            if not theirs or v in (None, ''):
                continue
        out[k] = copy.deepcopy(v)
    return out


def _interval(g: Any) -> Any:
    return g.get('interval') if isinstance(g, dict) else getattr(g, 'interval', g)


def _groups(stored: Dict[str, Any], rows: List[Dict[str, Any]], old_tpl, new_tpl, defaults: Dict[str, Any]) -> Dict:
    """The new model's rhythm, with the intervals the operator tuned."""
    was = {**defaults, **(getattr(old_tpl, 'poll_groups', None) or {})}
    out = {n: {'interval': _interval(g) or 5, 'description': (g.get('description') or '') if isinstance(g, dict) else ''}
           for n, g in (new_tpl.poll_groups or {}).items()}
    used = {r.get('poll_group') or 'normal' for r in rows}
    for n, g in (stored or {}).items():
        if not isinstance(g, dict):
            continue
        tuned = n not in was or _interval(was[n]) != g.get('interval')
        if (tuned and (n in out or n in used)) or (n in used and n not in out and n not in defaults):
            out[n] = copy.deepcopy(g)
    return out


def _calculated(stored: List[Dict], old_tpl, new_tpl) -> Tuple[List[Dict], Dict[str, int], List[str]]:
    """The new model's formulas and the operator's own. One the old model
    shipped, untouched, goes with it."""
    shipped = {c.name: c.expr for c in (getattr(old_tpl, 'calculated', None) or [])}
    theirs = {c.name: c.to_dict() for c in (getattr(new_tpl, 'calculated', None) or [])}
    out, gone, kept = [], [], 0
    for c in stored:
        name = c.get('name')
        own = name not in shipped or c.get('expr') != shipped[name]
        if own and not (old_tpl is None and name in theirs):
            out.append(c)
            kept += 1
        elif name in theirs:
            out.append(theirs[name])
            kept += 1
        else:
            gone.append(name)
    have = {c.get('name') for c in out}
    fresh = [c for n, c in theirs.items() if n not in have]
    return out + fresh, {'kept': kept, 'new': len(fresh), 'gone': len(gone)}, gone


def change_model(data: Dict[str, Any], old_tpl, new_tpl, defaults: Optional[Dict[str, Any]] = None
                 ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """``(the register file, what happened)`` for a device that goes from
    ``old_tpl`` (None: not in the library, or none) to ``new_tpl``."""
    rows = [r for r in (data.get('registers') or []) if isinstance(r, dict)]
    by_new = _TemplateRows(new_tpl.registers)
    by_old = _TemplateRows(getattr(old_tpl, 'registers', None))
    kept: List[Dict[str, Any]] = []
    units: List[Dict[str, Any]] = []
    for row in rows:
        t = by_new.get(row)
        if t is None:
            continue
        was = by_old.get(row)
        new = _carried(row, seed_row(was) if was is not None else None, seed_row(t))
        if (row.get('unit') or '') != (new.get('unit') or ''):
            units.append({'name': new['name'], 'from': row.get('unit') or '', 'to': new.get('unit') or ''})
        kept.append(new)
    names, places = {r['name'] for r in kept}, {_place(r) for r in kept}
    fresh = [r for r in map(seed_row, seeded_rows(new_tpl))
             if r['name'] not in names and _place(r) not in places]
    out_rows = kept + fresh
    stay = {r['name'] for r in out_rows}
    calcs, calc_n, calc_gone = _calculated([c for c in (data.get('calculated') or []) if isinstance(c, dict)],
                                           old_tpl, new_tpl)
    # a name the map now reads itself is not calculated as well
    calcs = [c for c in calcs if c.get('name') not in stay]
    stay |= {c.get('name') for c in calcs}
    gone = [{'name': r.get('name'), 'label': r.get('label') or r.get('name')} for r in rows
            if by_new.get(r) is None]
    out = {**data, 'version': data.get('version') or '1.0', 'registers': out_rows,
           'poll_groups': _groups(data.get('poll_groups') or {}, out_rows, old_tpl, new_tpl, defaults or {})}
    if calcs or 'calculated' in data:
        out['calculated'] = calcs
    return out, {
        'kept': len(kept), 'new': len(fresh), 'gone': len(gone),
        'new_values': [{'name': r['name'], 'label': r.get('label') or r['name']} for r in fresh],
        'gone_values': gone, 'units_changed': units, 'calculated': calc_n,
        # what nothing reads any more under its name
        'lost': sorted({n for n in [g['name'] for g in gone] + calc_gone if n and n not in stay})}


def _asks(command: Any) -> Dict[str, Any]:
    """What a command's parameters mean: 70 is not the same in % and in W."""
    return {n: {k: (p or {}).get(k) for k in ('unit', 'min', 'max', 'allowed')}
            for n, p in ((command or {}).get('params') or {}).items()}


def commands_of_model(bindings: Any, new_tpl, old_tpl=None) -> Tuple[Any, List[str], List[str]]:
    """``(bindings, switched off, still on)``: a command the new model does not
    offer or whose values mean something else there, and a recipe written for
    the old model's registers, is switched off; its settings stay with it."""
    if not isinstance(bindings, list):
        return bindings, [], []
    offered = getattr(new_tpl, 'commands', None) or {}
    had = getattr(old_tpl, 'commands', None) or {}
    out, off, on = [], [], []
    for b in bindings:
        if isinstance(b, dict) and bool(b.get('enabled', True)):
            name = str(b.get('name') or '')
            if name not in offered or b.get('writes') or _asks(had.get(name)) != _asks(offered[name]):
                b = {**b, 'enabled': False}
                off.append(name)
            else:
                on.append(name)
        out.append(b)
    return out, off, on
