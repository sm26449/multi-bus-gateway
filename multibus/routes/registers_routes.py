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
"""Register catalog/selection + ad-hoc queries + search + poll groups.

Moved verbatim from create_api(). ``modbus_client`` (the primary's client) is
a stable reference; the mqtt/influx publishers are read from ctx at request
time (rebindable via /api/config/apply).
"""
from __future__ import annotations

import copy
import time
import json
import logging
from multibus.core import storage
from multibus.core.config import ConfigSaveBlocked
from datetime import datetime

from multibus.transports.driver import DeviceDriver
from typing import Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from .. import write_guard

from ..codec.can_signal import can_fields
from ._models import RegisterBatchQuery, RegisterQuery, SelectedRegisterUpdate
from ..catalog.canonical_fields import CANONICAL_FIELDS
from ..devices.device_seed import seed_row
from ..codec.value_decode import apply_corrections
from ..core.config import store_key

# What a measurement IS, from its canonical name. One classification for the
# whole UI — the picker, the Selected list, the Overview and the Monitor used to
# each derive their own, so the same register read "other" in one place and
# "Power_active" in another.
_CANON_CATEGORY = {
    'voltage': ('voltage', 'Voltage'), 'current': ('current', 'Current'),
    'power_active': ('power', 'Power'), 'power_reactive': ('power', 'Power'),
    'power_apparent': ('power', 'Power'), 'power_factor': ('power', 'Power'),
    'frequency': ('frequency', 'Frequency'),
    'energy_active': ('energy', 'Energy'), 'energy_reactive': ('energy', 'Energy'),
    'energy_apparent': ('energy', 'Energy'),
    'thd': ('quality', 'Power quality'), 'dc': ('dc', 'DC'), 'mppt': ('dc', 'DC'),
    'site': ('site', 'Site'), 'temperature': ('temperature', 'Temperature'),
    'status': ('status', 'Status'), 'diagnostic': ('status', 'Status'),
    'controls': ('controls', 'Controls'),
}
_UNIT_CATEGORY = {'v': 'voltage', 'a': 'current', 'w': 'power', 'kw': 'power',
                  'var': 'power', 'kvar': 'power', 'va': 'power', 'kva': 'power',
                  'wh': 'energy', 'kwh': 'energy', 'varh': 'energy', 'vah': 'energy',
                  'hz': 'frequency', '°c': 'temperature', 'c': 'temperature'}
_CATEGORY_LABEL = {v[0]: v[1] for v in _CANON_CATEGORY.values()}
_CATEGORY_LABEL['other'] = 'Other'


def canonical_category(name: str, unit: str = '') -> str:
    """The category id of a measurement: from its canonical name, else from
    its unit, else ``other``."""
    row = CANONICAL_FIELDS.get(str(name or '').lower())
    if row and row[0] in _CANON_CATEGORY:
        return _CANON_CATEGORY[row[0]][0]
    return _UNIT_CATEGORY.get(str(unit or '').strip().lower(), 'other')

logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["registers"])
    config, registry, template_registry = ctx.config, ctx.registry, ctx.template_registry
    modbus_client = ctx.modbus_client

    def _calc_pseudo_registers(device_id: str) -> List[Dict]:
        """The device's CALCULATED registers, shaped like selected-register
        rows (synthetic addresses), so the dashboard lists them alongside the
        real ones — sections, hero cards, the site-card metric picker. They
        are read-only here: the POST below drops them (their home is the
        Calculated tab), and `calculated: true` marks them for the UI."""
        from ..devices.calc_engine import CALC_ADDR_BASE
        out = []
        for i, e in enumerate(config.load_calculated(device_id)):
            name = str(e.get('name') or f'CALC_{i}')
            unit = str(e.get('unit') or '')
            ui = e.get('ui') if isinstance(e.get('ui'), dict) else {}
            out.append({
                'address': CALC_ADDR_BASE + i,
                'key': CALC_ADDR_BASE + i,
                'name': name,
                'label': str(e.get('label') or name),
                'unit': unit, 'data_type': 'float',
                'poll_group': str(e.get('poll_group') or 'normal'),
                'register_type': 'calc', 'calculated': True,
                # the section its template (or the operator) files it under;
                # the name/unit guess only when it declares none (CALC-UI-CAT-1)
                'category': str(e.get('category') or '').strip() or canonical_category(name, unit),
                'category_declared': bool(str(e.get('category') or '').strip()),
                'json_path': '', 'topic': '', 'scale': 1.0, 'offset': 0.0,
                'scale_from': '', 'nan': None, 'monotonic': False,
                'enum': e.get('enum'), 'bits': None, 'mask': None, 'shift': None, 'format': None,
                'device_class': '', 'state_class': '', 'entity_category': '',
                'enabled_by_default': None, 'icon': '',
                'suggested_display_precision': e.get('decimals'),
                'mqtt_enabled': bool(e.get('mqtt', True)),
                'mqtt_topic': str(e.get('topic') or ''),
                'influxdb_enabled': bool(e.get('influxdb', True)),
                'influxdb_measurement': str(e.get('measurement') or ''),
                'influxdb_tags': {},
                'ui_show_on_dashboard': bool(ui.get('show_on_dashboard', False)),
                'ui_widget': str(ui.get('widget', 'value')),
                'ui_config': dict(ui),
                'thresholds': None,
            })
        return out

    def _display_for(dev_cfg) -> Dict:
        from ..catalog.display import display_of
        return display_of(template_registry, dev_cfg)

    def _with_template_categories(rows: List[Dict], dev_cfg) -> List[Dict]:
        """A canonical name keeps its canonical category; any other field takes
        the category its TEMPLATE files it under (a Seplos pack's cells,
        alarms, diagnostics), with the template's label and icon — the unit's
        guess (V → voltage) is the last resort. Lets the dashboard and the
        unit page group a vendor's fields the way its template means them."""
        tid = getattr(dev_cfg, 'template', '') or next(
            (getattr(sx, 'template', '') for sx in (getattr(dev_cfg, 'sources', None) or [])
             if getattr(sx, 'template', '')), '')
        tpl = template_registry.get(tid) if (tid and template_registry) else None
        if tpl is None:
            return rows
        cats = getattr(tpl, 'categories', None) or {}
        by_name = {r.name: getattr(r, 'category', '') for r in (tpl.registers or [])}
        for row in rows:
            c = by_name.get(row.get('name'))
            if not c and row.get('calculated') and row.get('category_declared'):
                c = row.get('category')          # a calc's own section, with its label and icon
            # a template that DECLARES its sections groups its fields its own
            # way (a pack's cells) — that wins even for a canonical name; the
            # canonical category is for maps that declare none
            if CANONICAL_FIELDS.get(str(row.get('name') or '').lower()) and not (c and c in cats):
                continue
            if not c and row.get('calculated'):
                continue
            if c:
                row['category'] = c
                meta = cats.get(c) or {}
                if meta.get('label'):
                    row['category_label'] = meta['label']
                if meta.get('icon'):
                    row['category_icon'] = meta['icon']
        return rows

    def _stored_rows(path) -> List[Dict]:
        try:
            with open(path) as f:
                return (json.load(f) or {}).get('registers') or []
        except (OSError, ValueError):
            return []

    # how a value is read: one a client did not send keeps what is stored, never the model's default —
    # a scale of 1 or a holding table written by omission changes every reading (AUD-UI-2)
    # (and so for what Home Assistant is told about it)
    _DECODING = frozenset(('data_type', 'register_type', 'scale', 'offset', 'scale_from', 'json_path', 'topic',
                           'nan', 'monotonic', 'enum', 'bits', 'mask', 'shift', 'format',
                           'device_class', 'state_class', 'entity_category', 'enabled_by_default', 'icon',
                           'suggested_display_precision'))

    def _carry_unedited(rows: List[Dict], stored: List[Dict], tpl=None, unsent: Optional[Dict] = None) -> List[Dict]:
        """Keep what this editor does not edit. The Measurements page sends
        the fields it knows; a stored row may carry more — its template
        section (the InfluxDB measurement of a field nothing else
        classifies), how it adds up across an installation (aggregates), a
        day counter flag, and whatever a later version adds. Those are taken
        from the stored row, matched by name (or by its address, for a row
        that was renamed). A row ticked for the first time takes its section
        from the template."""
        names = {r.get('name') for r in rows}
        by_name = {r.get('name'): r for r in stored if r.get('name')}
        by_addr = {((r.get('register_type') or 'holding'), r.get('address')): r
                   for r in stored if r.get('name') not in names}
        trows = {r.name: r for r in (tpl.registers or [])} if tpl is not None else {}
        for row in rows:
            old = by_name.get(row.get('name'))
            # a renamed row; but a name the map has is that row of the map, not a neighbour at the
            # same address unticked in the same save (two bits of one word: another mask and shift)
            if old is None and row.get('name') not in trows:
                old = by_addr.get(((row.get('register_type') or 'holding'), row.get('address')))
            left_out = (unsent or {}).get(row.get('name'), ())
            if old is not None:
                for k, v in old.items():
                    if k not in row or k in left_out:
                        row[k] = v
                continue
            t = trows.get(row.get('name'))
            if t is None:
                continue
            # a row ticked for the first time: what the editor sends as a
            # default (holding, no states) yields to what the template says —
            # an input register stays input, a state register keeps its states
            if not row.get('category') and getattr(t, 'category', ''):
                row['category'] = t.category
            if (row.get('register_type') or 'holding') == 'holding' \
                    and (getattr(t, 'register_type', 'holding') or 'holding') != 'holding':
                row['register_type'] = t.register_type
            # and it is read as the map reads it, scale and offset included: a new device's row
            # and one ticked later are the same row (AUD-UI-9)
            seed = seed_row(t)
            for k in left_out:
                if k in seed:
                    row[k] = copy.deepcopy(seed[k])
            if 'aggregates' in seed and 'aggregates' not in row:      # its part in the installation's totals
                row['aggregates'] = copy.deepcopy(seed['aggregates'])
            for k in ('enum', 'bits', 'mask', 'shift', 'format', 'nan'):
                tv = getattr(t, k, None)
                if row.get(k) in (None, '', {}) and tv not in (None, '', {}):
                    row[k] = copy.deepcopy(tv)
        return rows

    def _unit_topics(dev_cfg) -> set:
        """The retained state topics a unit's selection publishes to."""
        mp = ctx.mqtt_publisher
        if not mp or not hasattr(mp, 'register_topics'):
            return set()
        if dev_cfg is None or dev_cfg.primary:
            return mp.register_topics(config.selected_registers, None)
        return mp.register_topics(config.unit_registers(dev_cfg), dev_cfg.mqtt_topic_prefix)

    def _clear_dropped(before: set, dev_cfg) -> None:
        """A row unticked (or moved to another topic) leaves its last value
        retained on the broker, read by every new subscriber as if it were
        still measured — delete it."""
        mp = ctx.mqtt_publisher
        gone = before - _unit_topics(dev_cfg)
        if gone and mp and hasattr(mp, 'clear_topics'):
            try:
                mp.clear_topics(gone)
            except Exception as e:  # noqa: BLE001
                logger.warning("clearing unticked topics failed: %s", e)

    def _has_source_files(dev_cfg) -> bool:
        """True when the device's registers live in per-source files (an
        endpoint unit, or a standalone multi-source device). Every plain
        device carries a synthetic 'default' source that never has a file."""
        return any(config.source_registers_path(dev_cfg.id, s.id).exists()
                   for s in (dev_cfg.sources or []))

    def _selected_register_out(x) -> Dict:
        """Serialize one SelectedRegister for the API (shared by the legacy
        and per-device endpoints)."""
        return {
            "address": x.address,
            # where its value lives in /api/values and on the WebSocket: the
            # address in its own table (coil 0 and holding 0 are two registers)
            "key": x.key,
            "name": x.name,
            "description": x.description,
            "label": x.label,
            "unit": x.unit,
            "data_type": x.data_type,
            "poll_group": x.poll_group,
            "json_path": getattr(x, "json_path", ""),
            "topic": getattr(x, "topic", ""),
            "scale": getattr(x, "scale", 1.0),
            "offset": getattr(x, "offset", 0.0),
            "scale_from": getattr(x, "scale_from", ""),
            "nan": getattr(x, "nan", None),
            "monotonic": getattr(x, "monotonic", False),
            "enum": getattr(x, "enum", None),
            "bits": getattr(x, "bits", None),
            "mask": getattr(x, "mask", None),
            "shift": getattr(x, "shift", None),
            "format": getattr(x, "format", None),
            "device_class": getattr(x, "device_class", ""),
            "state_class": getattr(x, "state_class", ""),
            "entity_category": getattr(x, "entity_category", ""),
            "enabled_by_default": getattr(x, "enabled_by_default", None),
            "icon": getattr(x, "icon", ""),
            "suggested_display_precision": getattr(x, "suggested_display_precision", None),
            "register_type": getattr(x, "register_type", "holding"),
            # what it measures, in the one vocabulary the whole UI groups by
            # (a name the dictionary does not know: the section it was filed under)
            "category": (getattr(x, "category", "") if str(x.name).lower() not in CANONICAL_FIELDS else "")
                        or canonical_category(x.name, x.unit),
            "mqtt_enabled": x.mqtt_enabled,
            "mqtt_topic": x.mqtt_topic,
            "influxdb_enabled": x.influxdb_enabled,
            "influxdb_measurement": x.influxdb_measurement,
            "influxdb_tags": x.influxdb_tags,
            "ui_show_on_dashboard": x.ui_show_on_dashboard,
            "ui_widget": x.ui_widget,
            "ui_config": x.ui_config,
            "thresholds": x.thresholds if hasattr(x, 'thresholds') else None,
            **can_fields(x),
        }

    # Memoized catalog: rebuilding 4000+ entries + JSON-serializing ~1 MB on the
    # event loop every call stalled it (~9 ms Intel / ~81 ms RPi-3) at every UI
    # boot and device switch. Cache keyed on the template OBJECT identity, so a
    # template_registry.reload() (new objects) auto-invalidates it.
    _catalog_cache: Dict[str, tuple] = {}   # template_id -> (template_obj, catalog, etag)

    def _template_catalog(template_id: str) -> Dict:
        """Build the register catalog for a device from its TEMPLATE, in the
        exact shape the Registers page already parses
        (``{measurements: {<category>: {entries: [...]}}}``)."""
        t = template_registry.get(template_id)
        if t is None:
            return {"measurements": {}}
        _cached = _catalog_cache.get(template_id)
        if _cached is not None and _cached[0] is t:
            return _cached[1]
        cats: Dict[str, Dict] = {}

        def _cmeta(v) -> Dict:
            # categories values are canonically {label, order} dicts, but a
            # plain-string label ("ac": "AC measurements") must render, not 500
            return v if isinstance(v, dict) else {"label": str(v)}

        ordered = sorted(t.categories.items(),
                         key=lambda kv: _cmeta(kv[1]).get('order', 99))
        for cid, cmeta in ordered:
            cats[cid] = {"name": _cmeta(cmeta).get('label', cid), "entries": []}
        for x in t.registers:
            # A template that names no category (or says "other") for a
            # canonical field still knows what it is — power is power whether
            # the vendor's map filed it or not.
            cat = x.category
            if not cat or cat == 'other' or cat not in t.categories:
                canon = canonical_category(x.name, x.unit)
                cat = canon if canon != 'other' else (x.category or 'other')
            cats.setdefault(cat, {"name": _CATEGORY_LABEL.get(cat, cat), "entries": []})
            cats[cat]["entries"].append({
                "address": x.address, "name": x.name, "unit": x.unit,
                "key": store_key(x.address, getattr(x, 'register_type', 'holding') or 'holding'),
                "description": x.description or x.label,
                "data_type": x.data_type, "access": x.access,
                "json_path": x.json_path, "topic": getattr(x, "topic", ""), "scale": x.scale,
                # what else is done to the raw value, said only where the map says it
                **{k: getattr(x, k) for k in ("offset", "scale_from", "enum", "bits", "format") if getattr(x, k, None)},
                "nan": getattr(x, "nan", None),
                "register_type": getattr(x, 'register_type', 'holding'),
                "poll_group": x.poll_group,
                **can_fields(x),
            })
        catalog = {"measurements": cats,
                   "device_template": {"id": t.id, "name": t.name,
                                       "registers": len(t.registers)}}
        etag = f'"{template_id}-{len(t.registers)}-{id(t) & 0xffffff:x}"'
        _catalog_cache[template_id] = (t, catalog, etag)
        return catalog

    def _catalog_etag(template_id: str) -> str:
        t = template_registry.get(template_id)
        _cached = _catalog_cache.get(template_id)
        if _cached is None or _cached[0] is not t:
            _template_catalog(template_id)          # populate/refresh cache
            _cached = _catalog_cache.get(template_id)
        return _cached[2] if _cached else ""

    @r.get("/api/registers/all")
    async def get_all_registers(request: Request, device: str = Query(default=""),
                                source: str = Query(default="")):
        """Register catalog for the Registers page. EVERY device — including the
        primary — now draws its catalog from its device template (the uniform
        Tier 2 model: the map lives on the template, not a fixed file). The
        primary falls back to the legacy modbus_data.json only if its template
        can't be resolved, so the picker never regresses. Switching the catalog
        source does NOT touch selected_registers.json, so what is polled — and
        therefore the MQTT/InfluxDB output — is byte-identical.

        Served with an ETag: an unchanged catalog is a 304 (no 1 MB transfer),
        and the body itself is memoized so a cache-miss doesn't rebuild it."""
        _tpl = None
        if device:
            _i, dev_cfg, _c = registry.find(device)
            if dev_cfg is None:
                raise HTTPException(status_code=404, detail="device not found")
            # The catalog belongs to whichever map is being edited. A unit
            # reached several ways carries its templates on the SOURCES, and a
            # group may leave the device's own template empty — in which case
            # resolving from the device alone returned an empty picker with
            # nothing to say why.
            _src = next((x for x in (dev_cfg.sources or [])
                         if x.id == source), None) if source else None
            _cand = (getattr(_src, 'template', '') or dev_cfg.template
                     or next((x.template for x in (dev_cfg.sources or [])
                              if x.template), ''))
            if not dev_cfg.primary:
                _tpl = _cand
            elif _cand and template_registry.get(_cand) is not None:
                _tpl = _cand
        else:
            prim = next((d for d in config.devices if d.primary), None)
            if prim is not None and prim.template and template_registry.get(prim.template) is not None:
                _tpl = prim.template
        if not _tpl:
            return config.all_registers        # defensive fallback (template missing)
        etag = _catalog_etag(_tpl)
        if etag and request.headers.get("if-none-match") == etag:
            return Response(status_code=304)
        return JSONResponse(_template_catalog(_tpl), headers={"ETag": etag} if etag else None)

    def _sources_out(dev_cfg) -> List[Dict]:
        out = []
        for i, x in enumerate(dev_cfg.sources or []):
            regs, groups = config.load_device_registers(dev_cfg, source=x)
            used = {r.poll_group for r in regs}
            ivals = [g.interval for n, g in groups.items() if n in used]
            tpl = template_registry.get(x.template or dev_cfg.template) \
                if (x.template or dev_cfg.template) else None
            out.append({"id": x.id, "protocol": x.protocol, "template": x.template,
                        "rank": i, "selected": len(regs),
                        "catalog": len(tpl.registers) if tpl else None,
                        "interval_s": min(ivals) if ivals else None})
        return out

    def _source_of(dev_cfg, source_id: str):
        """Resolve a source by id, or None for the device-level map.

        A unit can be reached several ways at once and each way has its own
        template and therefore its own register map — the SunSpec view of an
        inverter reads holding registers, the Solar API view reads JSON paths.
        Editing them as one list would make neither editable.
        """
        if not source_id:
            return None
        src = next((x for x in (dev_cfg.sources or []) if x.id == source_id), None)
        if src is None:
            raise HTTPException(status_code=404,
                                detail=f"source '{source_id}' not found on "
                                       f"device '{dev_cfg.id}'")
        return src

    # ── the selection's own revision (ADR-0030) ─────────────────────────
    # A selection lives in its own file, not in the device's entry: it has
    # its own ETag, as attributes have their rev. It hashes the stored rows
    # only (the Calculated tab's pseudo-rows ride the GET but are not saved
    # here), so a calculated edit never makes a selection stale.
    def _selection_rev(answer: Dict) -> str:
        from ..devices.calc_engine import CALC_ADDR_BASE
        rows = [x for x in (answer.get("registers") or []) if (x.get("address") or 0) < CALC_ADDR_BASE]
        return write_guard.rev(rows)

    async def _selection_check(if_match: str, kw: Dict) -> None:
        cur = await _selected_answer(kw.get("device", ""), kw.get("source", ""))
        tag = _selection_rev(cur)
        if not write_guard.matches(if_match, tag):
            raise HTTPException(status_code=412, detail={
                "errors": ["If-Match: the measurement selection changed since it was read — "
                           "reload it and apply the change again"],
                "current": {"registers": cur.get("registers") or [], "source": cur.get("source", "")},
                "etag": tag})

    async def _selection_tag(kw: Dict):
        try:
            return _selection_rev(await _selected_answer(kw.get("device", ""), kw.get("source", "")))
        except HTTPException:
            return None

    @r.get("/api/registers/selected")
    async def get_selected_registers(response: Response, device: str = Query(default=""),
                                     source: str = Query(default="")):
        """Get currently selected registers (optionally for a specific device,
        and for one of its sources), with the selection's ``ETag`` (what
        ``If-Match`` names on the POST)."""
        ans = await _selected_answer(device, source)
        response.headers["ETag"] = _selection_rev(ans)
        return ans

    async def _selected_answer(device: str = "", source: str = "") -> Dict:
        if device:
            _i, dev_cfg, _c = registry.find(device)
            if dev_cfg is None:
                raise HTTPException(status_code=404, detail="device not found")
            src = _source_of(dev_cfg, source)
            # A multi-source unit asked WITHOUT a source (the dashboard, fleet):
            # its own root file is empty by design — every register lives in a
            # source file. Answer with the union across sources (one entry per
            # name, first source wins — the arbiter's own ownership rule), or
            # the dashboard shows "no measurements" for a unit that polls
            # dozens of registers. Gate on the FILES, not on `sources`: every
            # plain device carries a synthetic 'default' source with no file.
            if src is None and _has_source_files(dev_cfg):
                regs = config.unit_registers(dev_cfg)
                groups = dict(config.poll_groups)
                for s in dev_cfg.sources:
                    for gname, g in (getattr(s, 'poll_groups', None) or {}).items():
                        groups[gname] = g
                return {
                    "registers": _with_template_categories(
                        [_selected_register_out(x) for x in regs]
                        + _calc_pseudo_registers(dev_cfg.id), dev_cfg),
                    "poll_groups": {name: {"interval": g.interval,
                                           "description": g.description}
                                    for name, g in groups.items()},
                    "source": "",
                    "sources": _sources_out(dev_cfg),
                    # how the template presents this unit (sections, cells
                    # grid, bitmasks, alarms) — read live, never seeded
                    "display": _display_for(dev_cfg),
                }
            if not dev_cfg.primary or src is not None:
                regs, groups = config.load_device_registers(dev_cfg, source=src)
                return {
                    "registers": _with_template_categories(
                        [_selected_register_out(x) for x in regs]
                        + ([] if src is not None
                           else _calc_pseudo_registers(dev_cfg.id)), dev_cfg),
                    "poll_groups": {name: {"interval": g.interval,
                                           "description": g.description}
                                    for name, g in groups.items()},
                    "source": source,
                    # every way this unit can be reached, so the editor can offer
                    # them without a second call — with how much of each map is
                    # ticked and how fast it reads, so the picker can say
                    # "solar_api · HTTP · every 2 s · 6/7 ticked"
                    "sources": _sources_out(dev_cfg),
                    "display": _display_for(dev_cfg),
                }
        _pi, _pcfg, _pc = registry.find(device) if device else (None, None, None)
        return {
            "registers": [_selected_register_out(x) for x in config.selected_registers]
                         + _calc_pseudo_registers(config.primary_id),
            "poll_groups": {
                name: {"interval": g.interval, "description": g.description}
                for name, g in config.poll_groups.items()
            },
            "source": "",
            "sources": _sources_out(_pcfg) if _pcfg is not None else [],
        }

    @r.post("/api/registers/selected")
    @write_guard.guarded('own-rev', check=_selection_check, tag=_selection_tag)
    async def update_selected_registers(registers: List[SelectedRegisterUpdate],
                                        device: str = Query(default=""),
                                        source: str = Query(default="")):
        """Update selected registers (see _save_selected_registers)."""
        try:
            return await _save_selected_registers(registers, device, source)
        finally:
            # what the device reads changed: rules' `inputs` judged afresh
            hook = getattr(ctx, 'rule_fields_changed', None)
            if hook:
                hook()

    def _fill_can_fields(reg_list: List[Dict], device: str, source: str) -> None:
        """A CAN row saved without its frame (an add that did not carry it)
        takes it from the device's template by name — without it the CAN
        driver would never read the row."""
        from ..codec.can_signal import can_fields, is_can_row
        dev_cfg = config.get_device(device) if device else None
        if dev_cfg is None or all(is_can_row(d) for d in reg_list):
            return
        tids = [s.template for s in (dev_cfg.sources or [])
                if s.template and (not source or s.id == source)] + [dev_cfg.template]
        by_name: Dict[str, Dict] = {}
        for tid in tids:
            t = template_registry.get(tid) if tid else None
            for r in (getattr(t, 'registers', None) or []):
                f = can_fields(r)
                if f:
                    by_name.setdefault(r.name, f)
        for d in reg_list:
            if not is_can_row(d) and d.get('name') in by_name:
                d.update(by_name[d['name']])

    async def _save_selected_registers(registers: List[SelectedRegisterUpdate],
                                       device: str = "", source: str = ""):
        """Update selected registers configuration (optionally per device —
        a non-primary device saves to its own file and hot-reloads only its
        own pollers)."""
        try:
            from ..devices.calc_engine import CALC_ADDR_BASE
            # calculated pseudo-rows ride the GET for display; their home is
            # the Calculated tab — a dashboard save must not duplicate them
            # into the register file
            registers = [x for x in registers if x.address < CALC_ADDR_BASE]
            unsent = {x.name: _DECODING - x.model_fields_set for x in registers}
            reg_list = [
                {
                    "address": x.address,
                    "name": x.name,
                    "description": x.description,
                    "label": x.label,
                    "unit": x.unit,
                    "data_type": x.data_type,
                    "poll_group": x.poll_group,
                    "json_path": x.json_path,
                    "topic": getattr(x, "topic", ""),
                    "scale": x.scale,
                    "offset": getattr(x, "offset", 0.0),
                    "scale_from": getattr(x, "scale_from", ""),
                    "nan": getattr(x, "nan", None),
                    "monotonic": getattr(x, "monotonic", False),
                    "enum": getattr(x, "enum", None),
                    "bits": getattr(x, "bits", None),
                    "mask": getattr(x, "mask", None),
                    "shift": getattr(x, "shift", None),
                    "format": getattr(x, "format", None),
                    "device_class": getattr(x, "device_class", ""),
                    "state_class": getattr(x, "state_class", ""),
                    "entity_category": getattr(x, "entity_category", ""),
                    "enabled_by_default": getattr(x, "enabled_by_default", None),
                    "icon": getattr(x, "icon", ""),
                    "suggested_display_precision": getattr(x, "suggested_display_precision", None),
                    "register_type": getattr(x, "register_type", "holding"),
                    "mqtt": {
                        "enabled": x.mqtt_enabled,
                        "topic": x.mqtt_topic,
                    },
                    "influxdb": {
                        "enabled": x.influxdb_enabled,
                        "measurement": x.influxdb_measurement,
                        "tags": x.influxdb_tags,
                    },
                    # extras first, EXPLICIT fields last — ui_config round-trips
                    # a stale copy of show_on_dashboard/widget, and spreading it
                    # last silently overrode the field the caller actually set
                    # (found while hiding dashboard cards: the flag kept
                    # reverting to the ui_config copy)
                    "ui": {
                        **x.ui_config,
                        "show_on_dashboard": x.ui_show_on_dashboard,
                        "widget": x.ui_widget,
                    },
                    "thresholds": x.thresholds.dict() if x.thresholds else None,
                    **({"category": x.section.strip()} if (x.section or "").strip() else {}),
                    **can_fields(x),
                }
                for x in registers
            ]
            _fill_can_fields(reg_list, device, source)

            # Non-primary device: own file + hot-reload of ITS pollers only.
            if device and device != config.primary_id:
                _i, dev_cfg, dev_client = registry.find(device)
                if dev_cfg is None:
                    raise HTTPException(status_code=404, detail="device not found")
                # A multi-source unit saved WITHOUT a source: the payload is
                # the union the GET served, so route each row back to the
                # source file that owns its name (first source wins — mirror
                # of the read) instead of writing a device-root file the read
                # would shadow forever.
                topics_before = _unit_topics(dev_cfg)
                if not _source_of(dev_cfg, source) and _has_source_files(dev_cfg):
                    by_name = {x["name"]: x for x in reg_list if x.get("name")}
                    consumed: set = set()
                    touched_sources = []
                    for s in dev_cfg.sources:
                        sp = config.source_registers_path(dev_cfg.id, s.id)
                        if not sp.exists():
                            continue
                        with open(sp) as f:
                            data = json.load(f)
                        changed = False
                        for row in (data.get("registers") or []):
                            nm = row.get("name")
                            e = by_name.get(nm)
                            if e is not None and nm not in consumed:
                                consumed.add(nm)
                                merged = _carry_unedited([dict(e)], [row], unsent=unsent)[0]
                                if row != merged:
                                    row.clear()
                                    row.update(merged)
                                    changed = True
                        if changed:
                            config.save_device_registers(
                                device, data.get("registers") or [],
                                poll_groups=data.get("poll_groups"),
                                source_id=s.id)
                            touched_sources.append(s)
                    for s in touched_sources:
                        regs_s, groups_s = config.load_device_registers(dev_cfg, source=s)
                        if dev_client:
                            try:
                                dev_client.update_registers(regs_s, groups_s, source_id=s.id)
                            except TypeError:
                                pass           # bare driver: nothing per-source to reload
                    if touched_sources and dev_client and isinstance(dev_client, DeviceDriver):
                        dev_client.reload_registers()
                    _clear_dropped(topics_before, dev_cfg)
                    return {"status": "ok", "count": len(consumed),
                            "device": device,
                            "sources": [s.id for s in touched_sources]}
                # Seed the device's poll-group intervals from its template (a new
                # device otherwise inherits the primary's fast realtime rate,
                # which is wrong for a slow HTTP/gateway source).
                src = _source_of(dev_cfg, source)
                tpg = None
                _tid = (getattr(src, 'template', '') or dev_cfg.template) if src \
                    else dev_cfg.template
                tpl = template_registry.get(_tid) if _tid else None
                _path = (config.source_registers_path(dev_cfg.id, source) if source
                         else config.device_registers_path(dev_cfg.id))
                try:
                    with open(_path) as f:
                        _has_groups = bool((json.load(f) or {}).get("poll_groups"))
                except (OSError, ValueError):
                    _has_groups = False
                # a device that already has its intervals (maybe tuned on its
                # page) keeps them; the template's only seed a first save
                if tpl and getattr(tpl, 'poll_groups', None) and not _has_groups:
                    tpg = {n: {"interval": g.get("interval", 5),
                               "description": g.get("description", "")}
                           for n, g in tpl.poll_groups.items()}
                _carry_unedited(reg_list, _stored_rows(_path), tpl, unsent)
                config.save_device_registers(device, reg_list, poll_groups=tpg,
                                             source_id=source)
                regs, groups = config.load_device_registers(dev_cfg, source=src)
                if dev_client:
                    # the selection belongs to ONE source; a facade over several
                    # refuses an unaddressed update rather than applying it to
                    # the wrong map
                    try:
                        dev_client.update_registers(regs, groups, source_id=source)
                    except TypeError:      # a bare driver (no sources)
                        dev_client.update_registers(regs, groups)
                    if isinstance(dev_client, DeviceDriver):
                        dev_client.reload_registers()
                # drop store ghosts at deselected addresses (M2: a re-select
                # keeping a name at a NEW address must not leave the old
                # entry to shadow it in name-based vmeter lookup) — NOT gated
                # on a live client: the store outlives client restarts
                from ..devices.device_registry import purge_deselected
                _store = registry.store_for(device)
                if _store is not None:
                    purge_deselected(_store, regs)
                _clear_dropped(topics_before, dev_cfg)
                return {"status": "ok", "count": len(reg_list), "device": device}

            _prim = config.primary_device
            if _prim is None:
                # no device #1 here (ADR-0024): a selection for it would be
                # announced as a meter that is not there
                raise HTTPException(status_code=404, detail="device not found")
            _ptpl = template_registry.get(_prim.template) \
                if (template_registry and getattr(_prim, 'template', '')) else None
            _carry_unedited(reg_list, _stored_rows(config.registers_path), _ptpl, unsent)
            topics_before = _unit_topics(None)
            config.save_selected_registers(reg_list)

            # Auto-reload pollers with new registers
            if modbus_client:
                modbus_client.update_registers(config.selected_registers, config.poll_groups)
                modbus_client.reload_registers()
            # drop store ghosts at deselected addresses (M2 — see device path)
            from ..devices.device_registry import purge_deselected
            purge_deselected(ctx.current_values, config.selected_registers)

            mqtt_publisher = ctx.mqtt_publisher              # request-time (rebindable)
            if mqtt_publisher:
                mqtt_publisher.update_registers(config.selected_registers)
                if config.mqtt.ha_discovery_enabled:
                    mqtt_publisher.publish_ha_discovery()

            influxdb_publisher = ctx.influxdb_publisher      # request-time (rebindable)
            if influxdb_publisher:
                influxdb_publisher.update_registers(config.selected_registers)

            _clear_dropped(topics_before, None)
            return {"status": "ok", "count": len(reg_list)}
        except HTTPException:
            raise
        except ValueError as e:
            # identity-collision rejections (audit DP-9) are the caller's to
            # fix — a 400 with the exact collision, not a 500
            raise HTTPException(status_code=400, detail=str(e))
        except ConfigSaveBlocked:
            raise                             # 409: a restore/import runs (A5-08)
        except Exception as e:
            if storage.note(e, config.config_path.parent):
                raise                         # a full disk, a directory that cannot be written: said in words
            logger.exception("selected-registers save failed")
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")

    def _read_client(device_id):
        """The Modbus client an on-demand query must read from: the named
        device's OWN client, or the primary when unset/primary. Without this a
        secondary device's 'Query now' would read the primary's bus and return
        the wrong device's data (and, for rtu-tcp, the wrong wire framing)."""
        if not device_id:
            if not modbus_client:
                raise HTTPException(status_code=503, detail="Modbus client not available")
            return modbus_client
        _i, dev_cfg, dev_client = registry.find(device_id)
        if dev_cfg is None:
            raise HTTPException(status_code=404, detail=f"device {device_id!r} not found")
        if dev_cfg.primary:
            if not modbus_client:
                raise HTTPException(status_code=503, detail="Modbus client not available")
            return modbus_client
        if dev_client is None or not hasattr(dev_client, 'read_register'):
            raise HTTPException(status_code=409,
                                detail=f"device {device_id!r} is not a live Modbus device")
        return dev_client

    def _apply_scale(value, scale):
        """Engineering value = raw / scale (a divisor). None/0/1 → raw."""
        if value is None or not scale or scale in (1, 1.0):
            return value
        try:
            return value / scale
        except TypeError:
            return value            # non-numeric (e.g. a bit) — leave as-is

    def _corrected_value(client, address, rt, raw):
        """ADDITIVE diagnostic: when the queried (register_type, address) is a
        selected register, run the raw read through the shared correction
        pipeline (nan/enum/bits/scale/offset) so 'Query now' shows the same
        value the poll path publishes. Stateless — no monotonic filter here,
        a debug read must never advance filter state. Returns the corrected
        value, or ``...`` (Ellipsis) meaning "not a selected register"."""
        client = getattr(client, 'reader', None) or client       # of several sources, the one that was asked
        for reg in (getattr(client, 'registers', None) or []):
            if (getattr(reg, 'address', None) == address
                    and (getattr(reg, 'register_type', 'holding') or 'holding') == rt):
                # dynamic SF (scale_from): borrow the pollers' last-good
                # exponents — read-only, so a debug query stays stateless
                sibs = {}
                for p in (getattr(client, 'pollers', None) or []):
                    sibs.update(getattr(p, '_sf_last_good', None) or {})
                return apply_corrections(raw, reg, siblings=sibs)
        return ...

    @r.post("/api/query/register")
    async def query_register(query: RegisterQuery):
        """Query a single register on-demand (on the primary or a named device)."""
        client = _read_client(query.device_id)
        rt = query.register_type
        value = client.read_register(query.address, query.data_type, rt)
        if value is not None:
            out = {
                "address": query.address,
                "value": _apply_scale(value, query.scale),
                "data_type": query.data_type,
                "register_type": rt,
                "device_id": query.device_id,
                "timestamp": datetime.now().isoformat(),
                "ts": time.time(),
            }
            corrected = _corrected_value(client, query.address, rt, value)
            if corrected is not ...:
                out["corrected"] = corrected
            return out
        raise HTTPException(status_code=500, detail="Failed to read register")

    @r.post("/api/query/batch")
    async def query_batch(query: RegisterBatchQuery):
        """Query multiple registers on-demand (on the primary or a named device)."""
        client = _read_client(query.device_id)
        registers = [{"address": x.address, "data_type": x.data_type,
                      "register_type": x.register_type}
                     for x in query.registers]
        from ..core.config import store_key
        if not callable(getattr(client, 'read_registers_batch', None)):
            raise HTTPException(status_code=409, detail="this device is not read register by register")
        failed: Dict[int, str] = {}
        results = client.read_registers_batch(registers, failed)   # keyed by store key
        # answer by address, as always; the same address asked in both tables
        # gives the second one as "<table>:<address>"
        named: Dict[int, tuple] = {}
        used: set = set()
        for x, r in zip(query.registers, registers):
            k = store_key(r["address"], r["register_type"])
            label = str(r["address"]) if str(r["address"]) not in used else f"{r['register_type']}:{r['address']}"
            used.add(label)
            named[k] = (label, r["address"], r["register_type"], x.scale)

        corrected = {}
        for k, value in results.items():
            label, addr, rt, _sc = named[k]
            c = _corrected_value(client, addr, rt, value)
            if c is not ...:
                corrected[label] = c
        out = {
            "values": {
                named[k][0]: _apply_scale(value, named[k][3])
                for k, value in results.items()
            },
            "device_id": query.device_id,
            "timestamp": datetime.now().isoformat(),
            "ts": time.time(),
        }
        if corrected:
            out["corrected"] = corrected
        if failed:
            out["failed"] = {named[k][0]: why for k, why in failed.items() if k in named}
        return out

    def _matches_query(entry: Dict, query: str) -> bool:
        """Check if entry matches search query."""
        name = entry.get('name', '').lower()
        unit = entry.get('unit', '').lower()
        address = str(entry.get('address', ''))

        return query in name or query in unit or query == address

    @r.get("/api/search")
    async def search_registers(
        q: str = Query(..., min_length=1, description="Search query"),
        category: Optional[str] = Query(None, description="Filter by category")
    ):
        """Search available registers."""
        results = []
        query = q.lower()

        measurements = config.all_registers.get('measurements', {})

        for cat_name, cat_data in measurements.items():
            if category and cat_name != category:
                continue

            # Check entries
            if 'entries' in cat_data:
                for entry in cat_data['entries']:
                    if _matches_query(entry, query):
                        results.append({**entry, 'category': cat_name})

            # Check subtypes
            if 'subtypes' in cat_data:
                for subtype_name, subtype_data in cat_data['subtypes'].items():
                    for entry in subtype_data.get('entries', []):
                        if _matches_query(entry, query):
                            results.append({
                                **entry,
                                'category': cat_name,
                                'subtype': subtype_name
                            })

        return {"results": results[:100], "total": len(results)}

    @r.get("/api/poll-groups")
    async def get_poll_groups():
        """Get poll group configurations."""
        return {
            name: {"interval": g.interval, "description": g.description}
            for name, g in config.poll_groups.items()
        }

    @r.get("/api/canonical-fields")
    async def get_canonical_fields():
        """The canonical field dictionary — the single source of truth for
        register naming. The register editor reads it for inline autocomplete +
        'did you mean' guidance and to auto-fill the hierarchical MQTT topic +
        InfluxDB measurement, so a user names fields uniformly across devices."""
        from ..catalog.canonical_fields import CANONICAL_FIELDS, USER_FIELDS, is_cumulative_field
        return {
            "fields": {
                name: {"measurement": meas, "unit": unit,
                       "mqtt_topic": topic, "description": desc,
                       "user": name in USER_FIELDS, "counter": is_cumulative_field(name)}
                for name, (meas, unit, topic, desc) in CANONICAL_FIELDS.items()
            }
        }

    # ── the installation's own canonical fields ─────────────────────────────
    def _user_fields_path():
        return config.config_path.parent / "canonical_fields_user.json"

    def _field_users(name: str):
        """Devices that read a field by this name — its MQTT topic and InfluxDB
        series exist already, so where it is written must not move."""
        import json as _json
        out = []
        for dev_cfg, _client in list(registry):
            paths = [config.device_registers_path(dev_cfg.id)] + [
                config.source_registers_path(dev_cfg.id, sx.id)
                for sx in (getattr(dev_cfg, "sources", None) or [])]
            names = set()
            for pth in paths:
                try:
                    d = _json.loads(pth.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 — missing/unreadable: nothing read from it
                    continue
                names |= {r.get("name") for r in (d.get("registers") or []) + (d.get("calculated") or [])}
            if name in names:
                out.append(dev_cfg.id)
        return out

    @r.post("/api/canonical-fields/user")
    def save_user_field(payload: Dict = Body(...)):
        """Create or change one of this installation's canonical fields:
        ``{name, category, unit, topic?, description?, counter?}``. A field
        some device already reads keeps its category (InfluxDB measurement)
        and topic — moving them would split its history."""
        from ..catalog import canonical_fields as cf
        name = str(payload.get("name") or "").strip()
        d = {k: payload.get(k) for k in ("category", "unit", "topic", "description", "counter")
             if payload.get(k) is not None}
        d.setdefault("unit", "")
        if not d.get("topic") and d.get("category"):
            d["topic"] = f"{d['category']}/{name}"
        errs = cf.validate_user_field(name, d)
        if errs:
            raise HTTPException(status_code=422, detail={"errors": errs})
        old = cf.USER_FIELDS.get(name)
        if old and (old["category"] != d["category"] or old["topic"] != d["topic"]):
            users = _field_users(name)
            if users:
                raise HTTPException(status_code=409, detail={"errors": [
                    f"'{name}' is read by {', '.join(users)}: its measurement and topic hold "
                    "history — keep them, or create a new field"], "used_by": users})
        fields = dict(cf.USER_FIELDS)
        fields[name] = d
        cf.change_user_fields(_user_fields_path(), fields)
        return {"status": "saved", "field": {"name": name, **cf.USER_FIELDS[name]}}

    @r.delete("/api/canonical-fields/user/{name}")
    def delete_user_field(name: str):
        from ..catalog import canonical_fields as cf
        if name not in cf.USER_FIELDS:
            raise HTTPException(status_code=404, detail="no such user field")
        users = _field_users(name)
        if users:
            raise HTTPException(status_code=409, detail={"errors": [
                f"'{name}' is read by {', '.join(users)} — rename those registers first"],
                "used_by": users})
        fields = {k: v for k, v in cf.USER_FIELDS.items() if k != name}
        cf.change_user_fields(_user_fields_path(), fields)
        return {"status": "deleted"}

    @r.post("/api/canonical-fields/guess")
    async def guess_canonical_names(payload: Dict = Body(...)):
        """Batch canonical-name inference for the 'auto-canonicalize' editor
        button. Input: {registers:[{name,label,unit,description}]}. Returns a
        {guesses:[name|null]} list aligned by index — null where the classifier
        isn't confident (a wrong rename is worse than none). This is the single,
        unit-tested source of truth (the UI no longer classifies client-side)."""
        from ..catalog.canonical_fields import guess_canonical
        regs = payload.get("registers") or []
        if not isinstance(regs, list):
            raise HTTPException(status_code=422, detail="registers must be a list")
        # None for a non-dict item (never SKIP it) so guesses[i] stays aligned
        # with registers[i] — the caller renames registers[i] by that index.
        guesses = [guess_canonical(name=r.get("name", ""), label=r.get("label", ""),
                                   unit=r.get("unit", ""), description=r.get("description", ""))
                   if isinstance(r, dict) else None
                   for r in regs[:5000]]
        return {"guesses": guesses}

    return r
