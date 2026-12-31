# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The grid operator's order (ADR-0099): what each input means is configuration; nothing here writes to a device."""
from __future__ import annotations

import re
import threading
from typing import Dict

from fastapi import APIRouter, Body, HTTPException, Request

from multibus.control.drm import TAKEN, is_input, key_of, validate_drm
from multibus.core import write_gate

_READS = re.compile(r'(?<![\w.-])drm\.(\w+)')


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["grid operator's order"])
    config, state = ctx.config, ctx.app.state
    changing = threading.Lock()

    def _rules():
        """The rules that read the order, with what of it: they are what acts."""
        out = []
        for rid, rule in list(state.rules_runtime.rules.items()):
            reads = sorted({w for e in (rule.signal, rule.when, rule.release) for w in _READS.findall(str(e or ''))})
            if reads:
                out.append({'id': rid, 'label': rule.label or rid, 'armed': rule.enabled and rule.mode == 'armed', 'reads': reads,
                            'meter': next(iter(re.findall(r'([\w-]+)\.power_active_total', str(rule.signal or ''))), None)})
        return out

    def _boards():
        """The devices with digital inputs, and those inputs: the only ones that can bring an order in."""
        out = []
        for dev in config.devices:
            found = [{'field': reg.name, 'label': reg.label or reg.name} for reg in config.unit_registers(dev) if is_input(reg)] if dev.enabled else []
            if found:
                out.append({'device': dev.id, 'name': dev.name or dev.id, 'inputs': found})
        return out

    def _view():
        return {**state.drm.view(), 'rules': _rules()}

    @r.get("/api/drm")
    def get_drm(boards: bool = False):
        """With `boards=true` also the devices with digital inputs that may be chosen. The order now: `export_limit_w`, `order_pct` of `connection_limit_w`, each input with its level, and
        the log. `missing`: no_meter | many_meters | no_limit, why there is no limit to work with."""
        return {**_view(), 'boards': _boards()} if boards else _view()

    @r.put("/api/drm")
    def put_drm(request: Request, payload: Dict = Body(...)):
        """What each input means: `{meter?, inputs: [{device, field, label?, active?, mode: reduce|maximum, percent}]}`,
        or an input with mode stop|disconnect and no percent."""
        errs = validate_drm(payload)
        if not errs:
            errs = [f"inputs[{i}].device: no device '{x['device']}'" for i, x in enumerate(payload.get('inputs') or [])
                    if config.get_device(x['device']) is None]
            if payload.get('meter') and config.get_device(payload['meter']) is None:
                errs.append(f"meter: no device '{payload['meter']}'")
        if not errs:
            # judged on what changes (ADR-0006): an input that is there already stays
            may = {f"{b['device']}.{x['field']}" for b in _boards() for x in b['inputs']} | {key_of(x) for x in state.drm.cfg['inputs']}
            errs = [f"inputs[{i}]: '{key_of(x)}' is not a digital input of a board" for i, x in enumerate(payload.get('inputs') or []) if key_of(x) not in may]
        if not errs and payload.get('inputs') and state.drm.d.taken():
            errs = [TAKEN]
        if errs:
            raise HTTPException(status_code=422, detail={"errors": errs})
        with changing:
            store = state.drm.store
            since = write_gate.epoch(store.path)
            store.load()
            if store.load_error:
                raise HTTPException(status_code=409, detail={"errors": [f"drm.yaml cannot be read ({store.load_error}): repair it or remove it first"]})
            store.save({'meter': payload.get('meter', ''), 'inputs': payload.get('inputs') or []}, since=since)
            state.drm.reload()
        try:
            state.audit_log.append(user=getattr(request.state, "user", None) or "-", ip="-", action="grid operator's order set up",
                                   target='drm', status='ok', detail={'inputs': payload.get('inputs') or []})
        except Exception:  # noqa: BLE001
            pass
        return _view()

    @r.post("/api/drm/reset")
    def reset_drm(request: Request):
        """End a stop. Refused (409) while its contact still asks for it. The rules then let the plant start again."""
        why = state.drm.reset(getattr(request.state, "user", None) or "-")
        if why:
            raise HTTPException(status_code=409, detail={"errors": [why]})
        return _view()

    return r
