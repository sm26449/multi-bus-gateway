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
"""Calculated registers — presets/functions/templates + per-device CRUD/test.

Moved verbatim from create_api() (routes only; the runtime engine lives in
multibus/calc_engine.py)."""
from __future__ import annotations

import re
from typing import Dict

from fastapi import APIRouter, Body, HTTPException

from ..catalog.device_template import aggregate_errors
from ..core import expressions
from ..devices import text_inputs

_CALC_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_\[\]]*$')


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["calculated"])
    config, registry, calc_engine = ctx.config, ctx.registry, ctx.calc_engine

    @r.get("/api/calculated/presets")
    async def calculated_presets():
        """Built-in parameterized formula presets for the UI builder."""
        return {"presets": expressions.PRESETS}

    @r.get("/api/calculated/functions")
    async def calculated_functions():
        """Allowed functions + operators, for the expression helper."""
        return {"functions": expressions.FUNCTIONS, "operators": expressions.OPERATORS}

    @r.get("/api/calculated/templates")
    async def get_calc_templates():
        """The user's saved reusable calculated presets."""
        return {"templates": config.load_calculated_templates()}

    @r.post("/api/calculated/templates")
    def save_calc_template(payload: Dict = Body(...)):
        """Save (or replace) a reusable calculated preset from a formula."""
        name = str(payload.get('name', '')).strip()
        expr = str(payload.get('expr', '')).strip()
        if not name:
            raise HTTPException(status_code=422, detail={"errors": ["name is required"]})
        ok, err, _refs = expressions.validate_expression(expr)
        if not ok:
            raise HTTPException(status_code=422, detail={"errors": [err]})
        tid = str(payload.get('id', '') or '').strip().lower()
        if not tid:
            tid = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'preset'
        dec = payload.get('decimals')
        tpl = {"id": tid, "name": name, "label": str(payload.get('label', '') or name),
               "unit": str(payload.get('unit', '')), "expr": expr,
               "decimals": int(dec) if isinstance(dec, int) and not isinstance(dec, bool) else None}
        tpls = [t for t in config.load_calculated_templates() if t.get('id') != tid]
        tpls.append(tpl)
        config.save_calculated_templates(tpls)
        return {"status": "ok", "id": tid, "templates": tpls}

    @r.delete("/api/calculated/templates/{tid}")
    def delete_calc_template(tid: str):
        tpls = [t for t in config.load_calculated_templates() if t.get('id') != tid]
        config.save_calculated_templates(tpls)
        return {"status": "ok", "templates": tpls}

    @r.get("/api/devices/{device_id}/calculated")
    async def get_calculated(device_id: str):
        if config.get_device(device_id) is None:
            raise HTTPException(status_code=404, detail="device not found")
        return {"calculated": config.load_calculated(device_id)}

    @r.post("/api/devices/{device_id}/calculated")
    @ctx.device_write
    def set_calculated(device_id: str, payload: Dict = Body(...)):
        """Replace a device's calculated registers. Every expression is validated
        (safe AST) before it is saved; the runtime cache is refreshed in place."""
        if config.get_device(device_id) is None:
            raise HTTPException(status_code=404, detail="device not found")
        items = payload.get('calculated', [])
        if not isinstance(items, list):
            raise HTTPException(status_code=422, detail={"errors": ["'calculated' must be a list"]})
        errors, clean, seen, warnings = [], [], set(), []
        stored = {str(c.get('expr', '')).strip() for c in config.load_calculated(device_id)}
        for i, it in enumerate(items):
            name = str(it.get('name', '')).strip()
            expr = str(it.get('expr', '')).strip()
            if not name:
                errors.append(f"#{i+1}: name is required")
            elif not _CALC_NAME_RE.match(name):
                errors.append(f"#{i+1}: name '{name}' — letters, digits, _ and [] only")
            elif name in seen:
                errors.append(f"#{i+1}: duplicate name '{name}'")
            seen.add(name)
            ok, err, _refs = expressions.validate_expression(expr)
            if not ok:
                errors.append(f"#{i+1} ({name or '?'}): {err}")
            # a hyphenated id this gateway does not have computes a
            # subtraction: said, not refused (a stored formula must never
            # block every other edit of the list)
            for tok in expressions.dashed_unknown(expr):
                warnings.append(f"#{i+1} ({name or '?'}): {expressions.dashed_unknown_text(tok)}")
            # a value decoded to text never reaches a formula (UC-G1): a new
            # formula is refused, one already stored is only told
            for ref in text_inputs.text_reads(config, expr, own=device_id, own_calculated=items):
                (warnings if expr in stored else errors).append(
                    f"#{i+1} ({name or '?'}): {text_inputs.sentence(ref)}")
            for p in text_inputs.state_problems(config, expr, own=device_id, own_calculated=items):
                (warnings if expr in stored else errors).append(f"#{i+1} ({name or '?'}): {p}")
            dec = it.get('decimals')
            entry = {
                'name': name, 'label': str(it.get('label', '') or name),
                'unit': str(it.get('unit', '')), 'expr': expr,
                'poll_group': str(it.get('poll_group', '') or 'normal'),
                'decimals': int(dec) if isinstance(dec, int) and not isinstance(dec, bool) else None,
            }
            # Routing + decode belong to the calc register, and a template can
            # ship them (a decoded status wants `status/text`, not a flat name).
            # They are carried through UNCHANGED here: rebuilding the entry from
            # a fixed field list used to DROP them, so one save from the UI
            # silently re-routed a template-shipped measurement and turned its
            # text back into a bare code.
            topic = str(it.get('topic', '') or '')
            if topic and (topic.startswith('/') or topic.endswith('/')
                          or '+' in topic or '#' in topic):
                errors.append(f"#{i+1} ({name or '?'}): topic must be a "
                              f"relative leaf without wildcards")
            elif topic:
                entry['topic'] = topic
            meas = str(it.get('measurement', '') or '')
            if meas:
                entry['measurement'] = meas
            enum_map = it.get('enum')
            if enum_map is not None:
                if not isinstance(enum_map, dict) or not enum_map:
                    errors.append(f"#{i+1} ({name or '?'}): enum must be a "
                                  f"non-empty object")
                else:
                    entry['enum'] = {str(k): str(v) for k, v in enum_map.items()}
            # the section it is grouped under, its endpoint fan-out and its
            # dashboard card: carried through like the routing above
            # (CALC-SAVE-1 — one save used to drop all three)
            category = it.get('category')
            if category is not None and not isinstance(category, str):
                errors.append(f"#{i+1} ({name or '?'}): category must be text")
            elif category and category.strip():
                entry['category'] = category.strip()
            errors.extend(aggregate_errors(f"#{i+1} ({name or '?'})", it.get('aggregates')))
            if it.get('aggregates'):
                entry['aggregates'] = it['aggregates']
            ui = it.get('ui')
            if ui is not None and not isinstance(ui, dict):
                errors.append(f"#{i+1} ({name or '?'}): ui must be an object "
                              f"{{show_on_dashboard, widget}}")
            elif ui:
                entry['ui'] = ui
            for flag in ('mqtt', 'influxdb'):
                if flag in it:
                    entry[flag] = bool(it[flag])
            clean.append(entry)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        config.save_calculated(device_id, clean)
        calc_engine.load(device_id)               # refresh runtime cache in place
        return {"status": "ok", "calculated": clean, "count": len(clean),
                **({"warnings": warnings} if warnings else {})}

    @r.post("/api/devices/{device_id}/calculated/test")
    @ctx.device_runtime
    def test_calculated(device_id: str, payload: Dict = Body(...)):
        """Evaluate an expression against the device's CURRENT live values — the
        UI's live preview. Returns the value or a helpful error + missing refs."""
        dev = config.get_device(device_id)
        if dev is None:
            raise HTTPException(status_code=404, detail="device not found")
        expr = str(payload.get('expr', '')).strip()
        ok, err, refs = expressions.validate_expression(expr)
        if not ok:
            return {"ok": False, "error": err, "refs": [], "missing": []}
        dashed = expressions.dashed_unknown(expr)
        if dashed:
            return {"ok": False, "error": expressions.dashed_unknown_text(dashed[0]), "refs": refs, "missing": []}
        store = registry.store_for(device_id) or {}
        resolve = calc_engine.resolver(store)
        missing = [r for r in refs if resolve(r) is None]
        # Stateful formulas (prev()/dt) can't be previewed one-shot — there is no
        # history yet. Report it so the UI shows a note instead of a fake value.
        if re.search(r'\bprev\s*\(', expr) or re.search(r'\bdt\b', expr):
            return {"ok": True, "stateful": True, "refs": refs, "missing": missing}
        try:
            val = expressions.evaluate(expr, resolve)
        except expressions.MissingValue as e:
            return {"ok": False, "error": f"no live value for '{e}'", "refs": refs, "missing": missing}
        except expressions.ExpressionError as e:
            return {"ok": False, "error": str(e), "refs": refs, "missing": missing}
        if isinstance(val, bool):
            val = 1 if val else 0
        return {"ok": True, "value": val, "refs": refs, "missing": missing}

    return r
