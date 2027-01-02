# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The grid operator's order (ADR-0099): what each input means is configuration; nothing here writes to a device."""
from __future__ import annotations

import threading
from typing import Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Request

from multibus.control.drm import TAKEN, is_input, key_of, validate_drm
from multibus.control.drm_rules import carried
from multibus.core import write_gate


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["grid operator's order"])
    config, state = ctx.config, ctx.app.state
    changing = threading.Lock()

    def _boards():
        """The devices with digital inputs, and those inputs: the only ones that can bring an order in."""
        out = []
        for dev in config.devices:
            found = [{'field': reg.name, 'label': reg.label or reg.name} for reg in config.unit_registers(dev) if is_input(reg)] if dev.enabled else []
            if found:
                out.append({'device': dev.id, 'name': dev.name or dev.id, 'inputs': found})
        return out

    def _view():
        now = state.drm.view()
        rules = state.drm_rules.told(now)
        return {**now, 'rules': rules, 'carried': carried(rules, (state.drm.brief() or {}).get('modes', []))}

    @r.get("/api/drm")
    def get_drm(boards: bool = False):
        """With `boards=true` also the devices with digital inputs that may be chosen. The order now: `export_limit_w`, `order_pct` of `connection_limit_w`, each input with its level, and
        the log. `missing`: no_meter | many_meters | no_limit, why there is no limit to work with."""
        return {**_view(), 'boards': _boards()} if boards else _view()

    @r.put("/api/drm")
    def put_drm(request: Request, payload: Dict = Body(...)):
        """What each input means: `{meter?, inputs: [{device, field, label?, active?, mode: reduce|maximum, percent}]}`,
        or an input with mode stop|disconnect and no percent. 412: `If-Match` names another `revision` than the one in
        use. 409 with `effects`: with the contacts as they are, the save stops the plant or moves the limit at once;
        send it again with `accept` = those effects."""
        payload = dict(payload)
        accept = payload.pop('accept', None)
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
            seen = (request.headers.get('If-Match') or '').strip().removeprefix('W/').strip('"')
            if seen and seen != '*' and seen != state.drm.revision():
                raise HTTPException(status_code=412, detail={"errors": ["the inputs were changed meanwhile: read them again and make your change on them"],
                                                             "current": state.drm.cfg, "revision": state.drm.revision()})
            new = {'meter': payload.get('meter', ''), 'inputs': payload.get('inputs') or []}
            effects = state.drm.effects(new)
            if effects and accept != effects:
                raise HTTPException(status_code=409, detail={"errors": ["with the contacts as they are now this changes what the plant must do at once: confirm it"],
                                                             "effects": effects})
            store.save(new, since=since)
            state.drm.reload()
        try:
            state.audit_log.append(user=getattr(request.state, "user", None) or "-", ip="-", action="grid operator's order set up",
                                   target='drm', status='ok', detail={'inputs': payload.get('inputs') or []})
        except Exception:  # noqa: BLE001
            pass
        return _view()

    @r.post("/api/drm/reset")
    def reset_drm(request: Request, payload: Optional[Dict] = Body(None)):
        """End a stop. Refused (409) while its contact still asks for it, or cannot be seen released. The rules then let the plant start again.
        `seen` (optional): the `stop_id` the person was shown; another by now is a 409 too. `stop` in the refusal: the one that stands."""
        seen = str(payload['seen'] or '') if payload and 'seen' in payload else None
        why = state.drm.reset(getattr(request.state, "user", None) or "-", seen)
        if why:
            raise HTTPException(status_code=409, detail={"errors": [why], "stop": state.drm.standing()})
        return _view()

    return r
