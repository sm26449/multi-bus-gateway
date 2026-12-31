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
"""Update a seeded unit from its template — metadata only.

A unit's register selection is SEEDED from its template once, then belongs to
the operator. Until now a template improvement (a clearer label, the right
unit, a new way the bank totals combine) never reached a unit that already
existed. This refreshes what the template DESCRIBES on the rows the unit
already has, and nothing the operator decided:

refreshed  label, unit, description, category, aggregates, and how a value
           is decoded (states, bits, mask/shift, the not-available marker,
           a CAN signal's frame and bits) —
           on registers and template-shipped calculated fields matched by
           name (the unit only while the row keeps the template's scale and
           offset; a time format only while nothing converts the number)
kept       which rows are selected, their dashboard/ui flags, MQTT/InfluxDB
           switches and topics, thresholds, and every calculated EXPRESSION
           (a formula is logic; the operator may have tuned it)
told       a row read another way than the template reads it (address, table,
           data type, scale, offset, scale factor): the template may have been
           corrected or the operator may have meant it, so it is listed and
           changed only for the fields asked for (``read``)

The file is rewritten whole and atomically, so its other keys (poll groups,
calculated list, version) survive.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from multibus.codec.register_parser import known_data_type
from multibus.core.config.util import open_like, validate_register_identity
from multibus.core.protocols import normalize_register_type

REGISTER_KEYS = ("label", "unit", "description", "category", "enum", "bits", "mask", "shift", "format", "nan")
SILENT_FILL = ("description", "category")
# how a value is decoded belongs to the template: one it dropped (a wrong
# mask, an enum replaced by bits) is dropped from the row too
DECODE_KEYS = ("enum", "bits", "mask", "shift", "format", "nan")
CALC_KEYS = ("label", "unit", "category")
# how a value is read, with what a stored row that does not say it means
READ_DEFAULTS = {"address": None, "register_type": "holding", "data_type": "float",
                 "scale": 1, "offset": 0, "scale_from": ""}


def _read_value(key: str, v: Any) -> Any:
    """One value as the pollers understand it, so "float32" is not a change to "float"."""
    if v in (None, ""):
        v = READ_DEFAULTS[key]
    try:
        if key in ("scale", "offset"):
            return float(v) or READ_DEFAULTS[key]
        if key == "address":
            return int(v)
        if key == "register_type":
            return normalize_register_type(v)
        if key == "data_type":
            return known_data_type(v)
    except (TypeError, ValueError):
        pass
    return str(v)


def _read_changes(row: Dict[str, Any], t) -> List[Tuple[str, Any, Any]]:
    """(key, before, after) for each way this row is read unlike its template row.
    A row read by a path, a topic or a CAN frame has only an internal address."""
    keys = [k for k in READ_DEFAULTS if hasattr(t, k)]
    by_path = any(row.get(k) not in (None, "") or getattr(t, k, None) not in (None, "")
                  for k in ("json_path", "topic", "can_id"))
    if by_path or "address" not in row:
        keys = [k for k in keys if k not in ("address", "register_type")]
    if _read_value("register_type", getattr(t, "register_type", "")) in ("coil", "discrete"):
        keys = [k for k in keys if k in ("address", "register_type")]        # a bit has no type or scale
    out = [(k, row.get(k, READ_DEFAULTS[k]), getattr(t, k)) for k in keys
           if _read_value(k, row.get(k)) != _read_value(k, getattr(t, k))]
    # the operator's unit goes with the operator's scale: both change together
    if _rescaled(row, t) and getattr(t, "unit", "") and (row.get("unit") or "") != t.unit:
        out.append(("unit", row.get("unit") or "", t.unit))
    # and the format their conversion kept out comes in with the template's (HHMM-3)
    fmt = getattr(t, "format", None)
    if fmt and row.get("format") != fmt and not _takes_format(row, fmt) \
            and _takes_format({**row, **{k: new for k, _old, new in out}}, fmt):
        out.append(("format", row.get("format") or "", fmt))
    return out


def _takes_format(row: Dict[str, Any], fmt: str) -> bool:
    """A format shows the raw number: a row the operator scales, shifts or counts with
    would silently stop doing so. Judged by the rule a template is saved under; states and
    bits are the template's here, whatever the row holds."""
    from multibus.catalog.device_template import _format_errors
    return not _format_errors("", {**{k: v for k, v in row.items() if k not in DECODE_KEYS}, "format": fmt})


def _rescaled(row: Dict[str, Any], t) -> bool:
    """The operator changed how this row is scaled (W read as kW with scale
    0.001): its unit is theirs too, and the template's would lie."""
    for k, default in (("scale", 1), ("offset", 0)):
        mine, theirs = row.get(k), getattr(t, k, None)
        if mine is None or theirs is None:
            continue
        try:
            if float(mine) != float(theirs if theirs is not None else default):
                return True
        except (TypeError, ValueError):
            return True
    return False


def _apply_row(row: Dict[str, Any], t, keys: Tuple[str, ...]) -> None:
    """Bring one row's description in line with its template row (in place)."""
    for k in keys:
        if k == "unit" and _rescaled(row, t):
            continue        # the operator's scale goes with the operator's unit
        v = getattr(t, k, None)
        if k == "format" and v and not _takes_format(row, v):
            continue        # nor is the operator's conversion silenced by a format (HHMM-3)
        if v not in (None, "", {}):
            row[k] = copy.deepcopy(v)
        elif k in DECODE_KEYS:
            row.pop(k, None)
    agg = getattr(t, "aggregates", None)
    if agg:
        row["aggregates"] = dict(agg)
    else:
        row.pop("aggregates", None)
    # where a CAN signal sits in its frame is how it is decoded: the template's
    from multibus.codec.can_signal import CAN_FIELDS, can_fields
    cf = can_fields(t)
    if cf:
        for k in CAN_FIELDS:
            row.pop(k, None)
        row.update(cf)


class _TemplateRows:
    """The template row that describes a unit's row. The name decides — unless
    the template uses it more than once (a vendor map such as Janitza's): then
    the row at the unit's own address and table, or none. A name alone would
    give a register the meaning of another one (CX-TPL-03)."""

    def __init__(self, tpl_rows):
        self._by_name: Dict[str, List[Any]] = {}
        for t in tpl_rows or []:
            self._by_name.setdefault(t.name, []).append(t)

    @staticmethod
    def _place(address, table):
        return str(address), str(table or "holding").lower()

    def get(self, row: Dict[str, Any]):
        hits = self._by_name.get(row.get("name")) or []
        if len(hits) > 1:
            want = self._place(row.get("address"), row.get("register_type"))
            hits = [t for t in hits
                    if self._place(getattr(t, "address", None), getattr(t, "register_type", "")) == want]
        return hits[0] if len(hits) == 1 else None


def _refresh_rows(rows: List[Dict[str, Any]], tpl_rows: _TemplateRows,
                  keys: Tuple[str, ...], read: Iterable[str] = ()) -> int:
    changed = 0
    for row in rows:
        t = tpl_rows.get(row)
        if t is None:
            continue
        before = json.dumps(row, sort_keys=True, default=str)
        if row.get("name") in read:
            for k, _old, new in _read_changes(row, t):
                row[k] = copy.deepcopy(new)
        _apply_row(row, t, keys)
        if json.dumps(row, sort_keys=True, default=str) != before:
            changed += 1
    return changed


def _row_changes(rows: List[Dict[str, Any]], tpl_rows: _TemplateRows,
                 keys: Tuple[str, ...]) -> List[Dict[str, Any]]:
    """What _refresh_rows WOULD change, key by key — computed on a copy with
    the very same rule, so the preview cannot disagree with the apply."""
    out = []
    for row in rows:
        t = tpl_rows.get(row)
        if t is None:
            continue
        after = copy.deepcopy(row)
        _apply_row(after, t, keys)
        from multibus.codec.can_signal import CAN_FIELDS
        for k in keys + ("aggregates",) + CAN_FIELDS:
            # a section or a description the row never had is read from the
            # template anyway: filling it in changes nothing anyone sees, so it
            # is done with the next update but is no reason to announce one
            if k in SILENT_FILL and row.get(k) in (None, ""):
                continue
            old, new = row.get(k), after.get(k)
            if isinstance(old, str) and isinstance(new, str) and old.split() == new.split():
                continue        # spacing only: nothing anyone would see
            if old != new:
                out.append({"field": row.get("name"), "label": after.get("label") or row.get("name"),
                            "key": k, "before": row.get(k), "after": after.get(k)})
    return out


# a preview is asked for on every look at an installation: keep it until a
# register file or the template changes
_PLAN_CACHE: Dict[Any, Dict[str, Any]] = {}


def plan_file(path: Path, tpl, with_new: bool = False) -> Dict[str, Any]:
    """What refreshing this file would do, without doing it: ``changes``
    (one per field and key, with before/after), ``reading`` (the same, for
    rows read unlike the template: applied only when asked) and, with
    ``with_new``, the template's calculated fields the unit lacks (``new``)."""
    try:
        st = path.stat()
    except OSError:
        return {"changes": [], "reading": [], "new": []}
    key = (str(path), st.st_mtime_ns, st.st_size, id(tpl), getattr(tpl, "version", ""), with_new)
    hit = _PLAN_CACHE.get(key)
    if hit is not None:
        return hit
    data = json.loads(path.read_text(encoding="utf-8"))
    regs = data.get("registers") or []
    calcs = data.get("calculated") or []
    changes = (_row_changes(regs, _TemplateRows(tpl.registers), REGISTER_KEYS)
               + _row_changes(calcs, _TemplateRows(tpl.calculated), CALC_KEYS))
    by_row, reading = _TemplateRows(tpl.registers), []
    for row in regs:
        t = by_row.get(row)
        if t is not None:
            reading += [{"field": row.get("name"), "label": row.get("label") or row.get("name"),
                         "key": k, "before": b, "after": a} for k, b, a in _read_changes(row, t)]
    new = []
    if with_new:
        have = {r.get("name") for r in regs} | {c.get("name") for c in calcs}
        new = [{"field": c.name, "label": c.label or c.name,
                "description": getattr(c, "description", "") or ""}
               for c in (tpl.calculated or []) if c.name not in have]
    res = {"changes": changes, "reading": reading, "new": new}
    if len(_PLAN_CACHE) > 512:
        _PLAN_CACHE.clear()
    _PLAN_CACHE[key] = res
    return res


def refresh_file(path: Path, tpl, lock=None, add_new: bool = False, guard=None,
                 read: Iterable[str] = ()) -> Dict[str, int]:
    """Refresh one selected-registers file in place. Returns how many register
    and calculated rows changed (and, with ``add_new``, how many of the
    template's calculated fields the unit did not have were added); a missing
    file changes nothing. ``read`` names the fields to read as the template
    does from now on (ValueError when two would then share an address).

    ``lock`` is held from the read to the replacement: a selection saved in
    between would be written over with what was read before it (CX-TPL-01).
    ``guard`` runs under it and refuses while a bundle is being applied."""
    with lock if lock is not None else contextlib.nullcontext():
        if guard is not None:
            guard()
        return _refresh_locked(path, tpl, add_new, frozenset(read))


def _refresh_locked(path: Path, tpl, add_new: bool, read: frozenset = frozenset()) -> Dict[str, int]:
    if not path.exists():
        return {"registers": 0, "calculated": 0, "added": 0}
    data = json.loads(path.read_text(encoding="utf-8"))
    regs = data.get("registers") or []
    calcs = data.get("calculated") or []
    n_reg = _refresh_rows(regs, _TemplateRows(tpl.registers), REGISTER_KEYS, read)
    if read:
        validate_register_identity(regs)
    n_calc = _refresh_rows(calcs, _TemplateRows(tpl.calculated), CALC_KEYS)
    n_add = 0
    if add_new:
        # a field the template gained since this unit was seeded (asked for:
        # a calculated field the operator deleted would come back too)
        have = {r.get("name") for r in regs} | {c.get("name") for c in calcs}
        for c in (tpl.calculated or []):
            if c.name not in have:
                calcs.append(c.to_dict())
                n_add += 1
        if n_add:
            data["calculated"] = calcs
    if n_reg or n_calc or n_add:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open_like(tmp, path) as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    return {"registers": n_reg, "calculated": n_calc, "added": n_add}


def _jobs(config, dev_cfg) -> List[Tuple[Path, str, bool]]:
    """Every register file of a device with the template it is read against,
    and whether it is the unit's own file (where derived measurements live)."""
    jobs = []
    dev_tid = getattr(dev_cfg, "template", "") or ""
    for src in getattr(dev_cfg, "sources", None) or []:
        p = config.source_registers_path(dev_cfg.id, src.id)
        if p.exists():
            jobs.append((p, getattr(src, "template", "") or dev_tid))
    root = config.device_registers_path(dev_cfg.id)
    if root.exists():
        jobs.append((root, dev_tid or next(
            (getattr(sx, "template", "") for sx in (getattr(dev_cfg, "sources", None) or [])
             if getattr(sx, "template", "")), "")))
    return [(p, t, p == root) for p, t in jobs]


def refresh_device(config, template_registry, dev_cfg, add_new: bool = False,
                   read: Iterable[str] = ()) -> Dict[str, Any]:
    """Refresh every register file of one device: its own, and each source's
    against that source's template. ``add_new`` also adds the template's
    calculated fields the unit lacks — to the unit's own file, where derived
    measurements live."""
    out = {"device": dev_cfg.id, "registers": 0, "calculated": 0, "added": 0, "files": 0}
    for path, tid, own in _jobs(config, dev_cfg):
        tpl = template_registry.get(tid) if tid else None
        if tpl is None:
            continue
        res = refresh_file(path, tpl, getattr(config, "_file_lock", None),
                           add_new=add_new and own, guard=getattr(config, "_guard_apply", None), read=read)
        out["registers"] += res["registers"]
        out["calculated"] += res["calculated"]
        out["added"] += res["added"]
        out["files"] += 1
    return out


def _same(v) -> str:
    return json.dumps(v, sort_keys=True, default=str)


def plan_devices(config, template_registry, devs) -> Dict[str, Any]:
    """What "Update from template" would do to these units, merged: the same
    change on eight packs is one line that says ``units: 8``. ``pending`` is
    whether there is anything to apply at all — the button exists only then.
    ``templates`` names the template(s) and versions it would bring in."""
    devs = list(devs)
    changes: Dict[Any, Dict[str, Any]] = {}
    reading: Dict[Any, Dict[str, Any]] = {}
    new: Dict[str, Dict[str, Any]] = {}
    templates: Dict[str, Dict[str, Any]] = {}
    missing = set()
    bringing = set()        # the templates that actually have something new
    affected = set()
    for dev in devs:
        for path, tid, own in _jobs(config, dev):
            tpl = template_registry.get(tid) if tid else None
            if tpl is None:
                if tid:
                    missing.add(tid)     # deleted, renamed or failed to load
                continue
            templates[tid] = {"id": tid, "name": getattr(tpl, "name", "") or tid,
                              "version": getattr(tpl, "version", "") or ""}
            plan = plan_file(path, tpl, with_new=own)
            if plan["changes"] or plan["new"] or plan["reading"]:
                bringing.add(tid)
            for c in plan["changes"]:
                k = (c["field"], c["key"], _same(c["before"]), _same(c["after"]))
                entry = changes.setdefault(k, {**c, "units": 0})
                entry["units"] += 1
                affected.add(dev.id)
            for c in plan["reading"]:
                k = (c["field"], c["key"], _same(c["before"]), _same(c["after"]))
                reading.setdefault(k, {**c, "units": 0})["units"] += 1
            for n in plan["new"]:
                entry = new.setdefault(n["field"], {**n, "units": 0})
                entry["units"] += 1
                affected.add(dev.id)
    return {"pending": bool(changes or new), "units_total": len(devs),
            "units_affected": len(affected),
            "templates": [t for tid, t in templates.items() if tid in bringing] or list(templates.values()),
            "changes": sorted(changes.values(), key=lambda c: (c["key"], c["field"])),
            # never part of ``pending``: a scale the operator set stays theirs
            "reading": sorted(reading.values(), key=lambda c: c["field"]),
            "new": list(new.values()),
            # a unit keeps working from its own copy, but cannot be updated
            "missing_templates": sorted(missing)}
