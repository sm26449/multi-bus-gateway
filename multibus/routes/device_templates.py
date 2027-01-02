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
"""Device templates — the library (built-ins + user uploads) behind the wizard.

Moved verbatim from create_api().
"""
from __future__ import annotations

import logging
import threading
from typing import Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException, Response
from fastapi.responses import JSONResponse

from multibus import write_guard
from ..payload import flag

logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["device-templates"])
    template_registry, registry = ctx.template_registry, ctx.registry

    def _templates_in_use() -> Dict[str, List[str]]:
        """template id -> device ids using it (delete guard + UI badge) —
        the device's own template and every source's (an installation's unit
        is often read through a source that names the map). Every configured
        device, a disabled one too: it is not running yet still names it."""
        used: Dict[str, List[str]] = {}
        for dev_cfg in list(getattr(ctx.config, 'devices', None) or []):
            tids = {getattr(dev_cfg, "template", "") or ""} | {
                getattr(sx, "template", "") or "" for sx in (getattr(dev_cfg, "sources", None) or [])}
            for tid in sorted(t for t in tids if t):
                used.setdefault(tid, []).append(dev_cfg.id)
                if ':' in tid:
                    # a component's template is its parent's: in use with it
                    used.setdefault(tid.split(':', 1)[0], []).append(dev_cfg.id)
        return used

    def _pending_updates() -> Dict[str, List[Dict]]:
        """template id -> the installations / standalone devices that have
        an update from it waiting (the Templates page links to them)."""
        from ..catalog.template_refresh import plan_devices
        config = ctx.config
        out: Dict[str, List[Dict]] = {}

        def note(kind, oid, name, devs):
            try:
                plan = plan_devices(config, template_registry, devs)
            except Exception:  # noqa: BLE001 — a listing must not fail on this
                return
            if not plan["pending"]:
                return
            for t in plan["templates"]:
                # a component's update is its parent template's
                out.setdefault(str(t["id"]).split(':', 1)[0], []).append(
                    {"kind": kind, "id": oid, "name": name})
        for p in (getattr(config, "endpoints", None) or []):
            if p.get("id"):
                note("endpoint", p["id"], p.get("name") or p["id"], config.endpoint_devices(p["id"]))
        for dev_cfg, _c in registry:
            if not dev_cfg.primary and not getattr(dev_cfg, "endpoint_id", ""):
                note("device", dev_cfg.id, dev_cfg.name or dev_cfg.id, [dev_cfg])
        return out

    @r.get("/api/device-templates")
    def list_device_templates(q: Optional[str] = None, kind: Optional[str] = None,
                              protocol: Optional[str] = None, origin: Optional[str] = None,
                              sort: Optional[str] = None, type: Optional[str] = None,  # noqa: A002
                              maturity: Optional[str] = None):
        """Template library (built-ins + user uploads) for the wizard picker.
        Optional: ``q`` (search), ``kind`` (the device kind), ``type`` (a
        device type: the templates of its built-in kind and the ones that
        list it, ADR-0027), ``protocol`` (modbus/http/mqtt), ``origin``
        (builtin/custom), ``maturity`` (tried/preview) — each a comma list — and ``sort`` (name, id,
        vendor, kind, used_by; ``-`` for descending)."""
        from ..catalog.device_kind import template_kind
        used = _templates_in_use()
        pending = _pending_updates()
        rows = []
        for t in template_registry.list():
            s = t.summary()
            s['used_by'] = used.get(t.id, [])
            s['used_by_count'] = len(s['used_by'])
            s['pending_updates'] = pending.get(t.id, [])
            # the kind of device it describes, as a device using it is filed
            # (`kind` stays the template's own word — what the wizard groups by)
            s['device_kind'], s['device_kind_source'] = template_kind(t, t.id)
            rows.append((s, s['device_kind']))
        out = [s for s, _k in rows]
        if not all(v in (None, '') for v in (q, kind, protocol, origin, sort, type, maturity)):
            from ..list_filters import FilterError, filter_templates
            try:
                out = filter_templates(rows, q=q, kind=kind, protocol=protocol, origin=origin, sort=sort,
                                       type=type, maturity=maturity)
            except FilterError as err:
                raise HTTPException(status_code=422, detail={"errors": [str(err)], "fields": err.fields})
        return {"templates": out, "load_errors": template_registry.load_errors,
                "load_warnings": getattr(template_registry, "load_warnings", {})}

    @r.get("/api/device-templates-contents")
    def device_template_contents():
        """What each template reads, for a search inside them: ``{id: [[name,
        label, where]]}`` — where: the address (a number), the topic or the
        JSON path; calculated values and commands have none (null)."""
        out = {}
        for t in template_registry.list():
            rows = []
            for reg in t.registers:
                where = getattr(reg, 'topic', '') or getattr(reg, 'json_path', '')
                rows.append([reg.name, reg.label or '', where or reg.address])
            rows += [[c.name, c.label or '', None] for c in (t.calculated or [])]
            rows += [[k, str((c or {}).get('label') or '') if isinstance(c, dict) else str(getattr(c, 'label', '') or ''), None]
                     for k, c in (t.commands or {}).items()]
            out[t.id] = rows
        return {"contents": out}

    # a template's own revision (ADR-0030)
    edit_lock = threading.Lock()

    def _tpl_id(kw: Dict) -> str:
        p = kw.get("payload") or {}
        return str(kw.get("template_id") or (p.get("device_template") or p).get("id") or "")

    def _tpl_rev(tid: str) -> Optional[str]:
        t = template_registry.get(tid)
        return None if t is None else write_guard.rev(t.to_dict())

    def _tpl_check(if_match: str, kw: Dict) -> None:
        tid = _tpl_id(kw)
        tag = _tpl_rev(tid)
        if not write_guard.matches(if_match, tag):
            t = template_registry.get(tid)
            raise HTTPException(status_code=412, detail={
                "errors": ["If-Match: the template changed since it was read — reload it and apply the change again"],
                "current": t.to_dict() if t is not None else None, "etag": tag})

    _tpl_write = write_guard.guarded('own-rev', check=_tpl_check, tag=lambda kw: _tpl_rev(_tpl_id(kw)),
                                     lock=lambda kw: edit_lock)

    @r.get("/api/device-templates/{template_id}")
    def get_device_template(template_id: str, response: Response):
        """Full template (preview / registers catalog for non-primary devices),
        with the ``ETag`` its save may send back as ``If-Match``."""
        t = template_registry.get(template_id)
        if t is None:
            raise HTTPException(status_code=404, detail="template not found")
        response.headers["ETag"] = _tpl_rev(template_id)
        d = t.to_dict()
        d['device_template']['builtin'] = t.builtin
        return d

    def _apply_protocol_change(t, old_proto) -> List[str]:
        """The word order and read size are taken when a device's client is
        made — a changed protocol restarts the devices reading with this map."""
        if old_proto is None or dict(getattr(t, "protocol", None) or {}) == old_proto:
            return []
        restart = getattr(ctx, "restart_devices_using_template", None)
        return restart(t.id) if restart else []

    def _primary_waiting(t, old_proto) -> Dict[str, List[str]]:
        """The primary device is never restarted with the others: it reads the
        old way until the gateway itself restarts, and the answer says so."""
        if old_proto is None or dict(getattr(t, "protocol", None) or {}) == old_proto:
            return {}
        ids = [d.id for d in (getattr(ctx.config, "devices", None) or []) if d.primary and t.id in (
            {getattr(d, "template", "")} | {getattr(s, "template", "") for s in (getattr(d, "sources", None) or [])})]
        return {"needs_gateway_restart": ids} if ids else {}

    # ── checks for the editor: nothing is saved ───────────────────────────
    @r.post("/api/device-templates/check")
    def check_device_template(payload: Dict = Body(...)):
        """Every problem a save would report, without saving — the Advanced
        tabs and the raw JSON editor ask after each change."""
        from ..catalog.device_template import validate_template
        if not isinstance(payload.get("device_template"), dict):
            payload = {"device_template": payload}
        try:
            errors = validate_template(payload)
        except Exception as e:  # noqa: BLE001 — a malformed draft is an answer, not a 500
            errors = [f"cannot read the template: {e}"]
        return {"ok": not errors, "errors": errors}

    @r.post("/api/device-templates/check-expression")
    def check_template_expression(payload: Dict = Body(...)):
        """A calculated field's formula against the map being edited: syntax,
        and whether every name it reads is a register or another calculated
        field of this template. No device, no live value needed."""
        from ..core import expressions
        tpl = payload.get("template") or {}
        tpl = tpl.get("device_template", tpl) if isinstance(tpl, dict) else {}
        expr = str(payload.get("expr") or "")
        me = str(payload.get("name") or "")
        regs = [r.get("name") for r in tpl.get("registers") or [] if isinstance(r, dict) and r.get("name")]
        calcs = [c.get("name") for c in tpl.get("calculated") or []
                 if isinstance(c, dict) and c.get("name") and c.get("name") != me]
        # `battery-bank.x` with no battery-bank here would parse as a minus and
        # be reported as "battery": read it as the device it names, and say so
        dashed = expressions.dashed_unknown(expr)
        ok, err, refs = expressions.validate_expression(expr, assume_ids=dashed)
        if not ok:
            return {"ok": False, "error": err, "refs": []}
        refs = [expressions.unprepare_ref(n, dashed) for n in refs]
        from ..devices.linked_meter import LINKED_FIELDS
        known = set(regs) | set(calcs) | set(LINKED_FIELDS)    # a linked meter's fields
        base = lambda n: n.split("[", 1)[0]  # noqa: E731 — name[0] reads an array register
        unknown = [n for n in refs if n not in known and base(n) not in known and "." not in n]
        other_dev = [n for n in refs if "." in n]
        if me and me in refs:
            return {"ok": False, "error": f"'{me}' reads itself", "refs": refs}
        if unknown:
            return {"ok": False, "refs": refs, "unknown": unknown,
                    "error": "not a register or calculated field of this template: " + ", ".join(unknown)}
        warn = []
        if other_dev:
            warn.append("reads another device (" + ", ".join(other_dev) + ") — every device made from "
                        "this template would read that same device")
        for tok in dashed:
            warn.append(f"there is no '{tok}' on this gateway yet; until there is, the gateway reads it "
                        f"as a subtraction ({tok.replace('-', ' − ')}.…)")
        return {"ok": True, "refs": refs, **({"warning": "; ".join(warn)} if warn else {})}

    @r.post("/api/device-templates/identify-test")
    def identify_test(payload: Dict = Body(...)):
        """Does this draft's ``identify`` block recognise a real device? Asked
        through the device's own (shared) connection, in turn."""
        from ..commissioning.bus_scan import identify
        from ..catalog.device_template import parse_template
        tpl = payload.get("template") or {}
        if not isinstance(tpl.get("device_template"), dict):
            tpl = {"device_template": tpl}
        dev_id = str(payload.get("device") or "")
        client = next((c for d, c in registry if d.id == dev_id), None)
        conn = getattr(client, "connection", None)
        if conn is None or not hasattr(conn, "lock"):
            raise HTTPException(status_code=400, detail="pick a Modbus device that is running")
        try:
            t = parse_template(tpl)
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"errors": str(e).split("\n- ")[1:] or [str(e)]})
        if not t.identify:
            raise HTTPException(status_code=422, detail={"errors": ["identify is empty — add a register or an FC43 pattern"]})
        uid = int(getattr(conn.config, "unit_id", 1) or 1)
        with conn.lock:
            if conn.client is None:
                conn.connect()
            info = identify(conn.client, uid, [t])
        matched = bool(info.get("matches"))
        return {"ok": matched, "device": dev_id, "unit_id": uid, "fc43": info.get("fc43"),
                "sunspec": info.get("sunspec"),
                "message": (f"'{dev_id}' (unit {uid}) is recognised as this template" if matched else
                            f"'{dev_id}' (unit {uid}) does not match — check each register's value "
                            f"and table, and the FC43 patterns against what it reports")}

    @r.post("/api/device-templates")
    @_tpl_write
    def save_device_template(payload: Dict = Body(...)):
        """Create or update a USER template (built-in ids are shielded).
        Validation errors come back as a per-row list (422) so the editor can
        mark the exact offending rows."""
        from ..catalog.device_template import validate_template
        errors = validate_template(payload)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        tid = str((payload.get("device_template") or payload).get("id") or "")
        old = template_registry.get(tid)
        if old and payload.get("create"):
            # a NEW map (or a duplicate) that happens to carry an existing id
            # must not replace it silently — the same answer as Upload
            kind = "built-in" if old.builtin else "existing"
            raise HTTPException(status_code=409, detail={
                "errors": [f"a template with id '{tid}' already exists ({kind})"],
                "conflict": tid, "builtin": old.builtin})
        old_proto = dict(getattr(old, "protocol", None) or {}) if old else None
        try:
            t = template_registry.save_user(payload)
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        logger.info(f"device template {t.id}: saved ({len(t.registers)} registers)")
        return {"status": "saved", "template": t.summary(),
                "restarted": _apply_protocol_change(t, old_proto), **_primary_waiting(t, old_proto)}

    @r.get("/api/device-templates/{template_id}/dependents")
    def device_template_dependents(template_id: str):
        """The devices and installations that read with this template."""
        if template_registry.get(template_id) is None:
            raise HTTPException(status_code=404, detail="template not found")
        return ctx.dependents_of('template', template_id)

    @r.delete("/api/device-templates/{template_id}")
    @_tpl_write
    def delete_device_template(template_id: str, dry_run: bool = False):
        """Delete a USER template. A built-in one is read-only (422); a template
        a device or an installation (enabled or not) reads with is refused
        (409) until they use another. `?dry_run=true`: the same checks."""
        from ..lifecycle.dependents import summary
        t = template_registry.get(template_id)
        if t is None:
            raise HTTPException(status_code=404, detail="template not found")
        if t.builtin or t.component_of:
            raise HTTPException(status_code=422, detail={"errors": [
                f"template {template_id!r} is built-in (read-only)" if t.builtin else
                f"{template_id!r} is a component of {t.component_of!r} — edit that template"]})
        def refuse_if_used():
            deps = ctx.dependents_of('template', template_id)
            if deps['blocking']:
                raise HTTPException(status_code=409, detail={
                    "errors": [summary(deps, f"template {template_id!r}")], "dependents": deps})
            return deps
        deps = refuse_if_used()
        if dry_run:
            return {"status": "valid", "would": "delete", "dependents": deps}
        # under the device lock: a device created meanwhile with this
        # template is either seen by the second look or created after
        with ctx.mutation_lock:
            refuse_if_used()
            try:
                template_registry.delete_user(template_id)
            except KeyError:
                raise HTTPException(status_code=404, detail="template not found")
            except ValueError as e:
                raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        return {"status": "deleted"}

    def _own_fields_of(t) -> Dict[str, Dict]:
        """The installation's own canonical fields this template names — they
        travel with it, so it reads the same way on another gateway."""
        from ..catalog.canonical_fields import USER_FIELDS
        names = {r.name for r in (t.registers or [])} | {c.name for c in (t.calculated or [])}
        return {n: dict(USER_FIELDS[n]) for n in sorted(names) if n in USER_FIELDS}

    def _adopt_fields(data: Dict) -> Dict[str, List[str]]:
        """Create the canonical fields a template brings that this gateway
        lacks. One that exists with another definition is left as it is and
        named — the local definition holds history already."""
        from ..catalog import canonical_fields as cf
        dt = (data or {}).get("device_template") or data or {}
        brought = dt.get("fields") or {}
        added, kept = [], []
        if not isinstance(brought, dict) or not brought:
            return {"added": added, "kept": kept}
        fields = dict(cf.USER_FIELDS)
        for name, d in brought.items():
            if name in cf.BUILTIN_FIELDS:
                continue
            if name in fields:
                if {k: fields[name].get(k) for k in ("category", "unit", "topic")} != \
                        {k: (d or {}).get(k) for k in ("category", "unit", "topic")}:
                    kept.append(name)
                continue
            if not cf.validate_user_field(name, d or {}):
                fields[name] = d
                added.append(name)
        if added:
            cf.change_user_fields(ctx.config.config_path.parent / "canonical_fields_user.json", fields)
        return {"added": added, "kept": kept}

    @r.get("/api/device-templates/{template_id}/export")
    def export_device_template(template_id: str):
        """Download the template as a JSON file (round-trips through upload).
        The installation's own canonical fields it names ride along."""
        t = template_registry.get(template_id)
        if t is None:
            raise HTTPException(status_code=404, detail="template not found")
        if t.component_of:
            raise HTTPException(status_code=422, detail={"errors": [
                f"'{template_id}' is a component — export '{t.component_of}'"]})
        content = t.to_dict()
        own = _own_fields_of(t)
        if own:
            content["device_template"]["fields"] = own
        return JSONResponse(
            content=content,
            headers={"Content-Disposition":
                     f'attachment; filename="{template_id}.json"'})

    @r.post("/api/device-templates/upload")
    def upload_device_template(payload: Dict = Body(...)):
        """Upload = the same validated save, but NEVER overwrites an existing
        id silently: pass ?overwrite=true semantics via payload flag."""
        data = payload.get('template') or payload
        overwrite = flag(payload, 'overwrite', False)
        from ..catalog.device_template import validate_template
        errors = validate_template(data)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        tid = data['device_template']['id']
        existing = template_registry.get(tid)
        if existing and not overwrite:
            kind = "built-in" if existing.builtin else "existing"
            raise HTTPException(status_code=409, detail={
                "errors": [f"a template with id '{tid}' already exists ({kind})"],
                "conflict": tid, "builtin": existing.builtin})
        old_proto = dict(getattr(existing, "protocol", None) or {}) if existing else None
        adopted = _adopt_fields(data)
        try:
            t = template_registry.save_user(data)
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        return {"status": "saved", "template": t.summary(),
                "restarted": _apply_protocol_change(t, old_proto), **_primary_waiting(t, old_proto),
                "fields": adopted}

    BYTE_ORDERS = ("big", "little", "badc", "dcba")
    from ..core.config import REGISTER_MAP_PROTOCOLS
    from ..core.protocols import ORDER_LETTERS
    TRANSPORTS = REGISTER_MAP_PROTOCOLS + ("http", "mqtt")

    def _protocol_from(payload: Dict, meta: Dict) -> Dict:
        """The map's protocol block from the import form (or the YAML's own
        header): how its 32-bit words are laid out and how it is reached. A map
        imported without it reads as ABCD over Modbus — say so in the form."""
        native = meta.get("protocol") if isinstance(meta.get("protocol"), dict) else {}
        out: Dict = dict(native)          # an exported template keeps its whole block
        bo = str(payload.get("byte_order") or meta.get("byte_order") or meta.get("word_order")
                 or native.get("byte_order") or "").strip().lower()
        alias = {"abcd": "big", "cdab": "little", "word_swap": "little"}   # "le" is ambiguous: refused
        bo = alias.get(bo, bo)
        if bo:
            if bo not in BYTE_ORDERS:
                raise HTTPException(status_code=422, detail={"errors": [
                    f"byte_order {bo!r}: use big (ABCD), little (CDAB), badc or dcba"]})
            out["byte_order"] = bo
        tr = payload.get("transports") or meta.get("transports") or native.get("transports")
        if isinstance(tr, str):
            tr = [tr]
        if tr:
            tr = [str(x).strip().lower() for x in tr if str(x).strip()]
            bad = [x for x in tr if x not in TRANSPORTS]
            if bad:
                raise HTTPException(status_code=422, detail={"errors": [
                    f"transports {bad}: use {', '.join(TRANSPORTS)}"]})
            out["transports"] = tr
        return out

    @r.post("/api/device-templates/import-csv")
    def import_csv_template(payload: Dict = Body(...)):
        """Convert a CSV register map into a device-template PREVIEW (not saved).
        The UI reviews register_count/warnings/validation_errors, then POSTs the
        returned device_template to /api/device-templates/upload to save it."""
        from ..catalog.csv_import import how_read, parse_csv
        from ..catalog.device_template import validate_template
        csv_text = str(payload.get('csv', '') or '')
        if not csv_text.strip():
            raise HTTPException(status_code=422, detail={"errors": ["csv is empty"]})
        # bound the input — a register map is at most a few thousand short rows;
        # anything past this is a paste error or an abuse attempt, not a real map.
        if len(csv_text) > 1_000_000:
            raise HTTPException(status_code=413, detail={"errors": [
                "csv too large (max 1 MB) — a register map should be a few thousand rows"]})
        parsed = parse_csv(
            csv_text,
            default_data_type=str(payload.get('default_data_type', 'float')),
            default_poll_group=str(payload.get('default_poll_group', '')))
        if parsed['errors']:
            raise HTTPException(status_code=422, detail={"errors": parsed['errors']})
        tpl = {"device_template": {
            "id": str(payload.get('id', '') or 'imported_device').strip(),
            "name": str(payload.get('name', '') or 'Imported device').strip(),
            "vendor": str(payload.get('vendor', '') or ''),
            "model": str(payload.get('model', '') or ''),
            "source_document": "CSV import",
            "registers": parsed['registers'],
        }}
        proto = _protocol_from(payload, {'byte_order': parsed['byte_order']})
        if proto:
            tpl["device_template"]["protocol"] = proto
        if parsed['byte_order'] and proto.get('byte_order') != parsed['byte_order']:
            parsed['warnings'].insert(0, f"the file says the word order is {ORDER_LETTERS[parsed['byte_order']]}; "
                                         f"{ORDER_LETTERS[proto['byte_order']]} was chosen and is used")
        return {
            "device_template": tpl,
            "register_count": len(parsed['registers']),
            "warnings": parsed['warnings'],
            "refused": parsed['refused'],
            "scaling": parsed['scaling'],
            "columns": parsed['columns'],
            "read_as": how_read(parsed['registers'], proto.get('byte_order', '')),
            "validation_errors": validate_template(tpl),
        }

    @r.post("/api/device-templates/import-yaml")
    def import_yaml_template(payload: Dict = Body(...)):
        """Convert an upstream/community YAML register map into a device-template
        PREVIEW (not saved). Richer than CSV — per-register enum/bits/thresholds/
        write envelope pass through. The UI reviews register_count/warnings/
        validation_errors, then POSTs the returned device_template to
        /api/device-templates/upload to save it."""
        from ..catalog.csv_import import how_read
        from ..catalog.yaml_import import parse_yaml
        from ..catalog.device_template import validate_template
        yaml_text = str(payload.get('yaml', '') or '')
        if not yaml_text.strip():
            raise HTTPException(status_code=422, detail={"errors": ["yaml is empty"]})
        if len(yaml_text) > 2_000_000:
            raise HTTPException(status_code=413, detail={"errors": [
                "yaml too large (max 2 MB) — a register map should be a few thousand entries"]})
        parsed = parse_yaml(
            yaml_text,
            default_data_type=str(payload.get('default_data_type', 'float')),
            default_poll_group=str(payload.get('default_poll_group', '')))
        if parsed['errors']:
            raise HTTPException(status_code=422, detail={"errors": parsed['errors']})
        m = parsed.get('meta') or {}
        tpl = {"device_template": {
            "id": str(payload.get('id') or m.get('id') or 'imported_device').strip(),
            "name": str(payload.get('name') or m.get('name') or m.get('title') or 'Imported device').strip(),
            "vendor": str(payload.get('vendor') or m.get('vendor') or ''),
            "model": str(payload.get('model') or m.get('model') or ''),
            "source_document": "YAML import",
            "registers": parsed['registers'],
        }}
        proto = _protocol_from(payload, m)
        if proto:
            tpl["device_template"]["protocol"] = proto
        return {
            "device_template": tpl,
            "register_count": len(parsed['registers']),
            "warnings": parsed['warnings'],
            "refused": parsed['refused'],
            "scaling": parsed['scaling'],
            "read_as": how_read(parsed['registers'], proto.get('byte_order', '')),
            "validation_errors": validate_template(tpl),
        }

    return r
