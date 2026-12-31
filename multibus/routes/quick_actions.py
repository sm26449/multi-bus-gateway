# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Quick actions (ADR-0080 B): defining one is configuration (admin); pressing, stopping or trying one
is a live action (operator), and what it writes meets every gate of the command path."""
from __future__ import annotations

import contextlib
import logging
import threading
from typing import Dict, List

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from multibus.control.quick_actions import Busy, Gone, QuickActionStore, id_for, is_switch, validate_quick_action
from multibus.control.quick_mqtt import ROOT as MQTT_ROOT
from multibus.core import write_gate

logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["quick actions"])
    config, cs, state = ctx.config, ctx.cs, ctx.app.state
    changing = threading.Lock()                      # one change of the list at a time

    def _store() -> QuickActionStore:
        return state.quick_action_store

    def _rows() -> List[Dict]:
        """The list for a change: a file that cannot be read is not written over."""
        rows = _store().load()
        if _store().load_error:
            raise HTTPException(status_code=409, detail={"errors": [
                f"quick_actions.yaml cannot be read ({_store().load_error}): repair it or remove it first"]})
        return rows

    def _get(aid: str) -> Dict:
        raw = next((x for x in _store().load() if x['id'] == aid), None)
        if raw is None:
            raise HTTPException(status_code=404, detail="quick action not found")
        return raw

    @contextlib.contextmanager
    def _alone(aid: str):
        """Around a change of one action: it does not cross a press (409, in words)."""
        try:
            with changing, state.quick_actions.changing(aid):
                yield
        except Busy as e:
            raise HTTPException(status_code=409, detail={"errors": [str(e)]}) from e

    def _audit(request: Request, action: str, aid: str, **detail) -> None:
        try:
            state.audit_log.append(user=getattr(request.state, "user", None) or "-", ip="-", action=action, target=aid,
                                   status='ok', detail=detail)
        except Exception:  # noqa: BLE001
            pass

    def _refuse(errs: List[str]) -> None:
        if errs:
            raise HTTPException(status_code=422, detail={"errors": errs})

    def _clean(raw: Dict) -> Dict:
        out = {k: v for k, v in raw.items() if v is not None}
        if isinstance(out.get('label'), str):
            out['label'] = out['label'].strip()
        if isinstance(out.get('group'), str):
            out['group'] = out['group'].strip()
        return out

    def _shut(raw: Dict) -> List[str]:
        why = state.quick_actions.mqtt_shut(raw) if raw.get('mqtt') else None
        return [f"mqtt: {why}"] if why else []

    def _heard() -> None:
        """The list changed: its MQTT topics follow."""
        try:
            state.quick_mqtt.sync()
        except Exception:  # noqa: BLE001 — the change itself is done
            logger.exception("quick actions over MQTT")

    @r.get("/api/quick-actions")
    def list_quick_actions():
        """Every action in its order, with its live state: `state` idle | sending | active | failed,
        `active` (time left, from the write lease or the running sequence), `last` (how the last press
        ended), `problem` (why it cannot run now)."""
        rows = _store().load()
        return {"quick_actions": [state.quick_actions.view(x) for x in rows],
                **({"error": _store().load_error} if _store().load_error else {})}

    @r.get("/api/quick-actions/targets")
    def quick_action_targets():
        """What an action can point at: the enabled commands of every device and group, with their
        parameters, bounds, units and safe values, and the sequences."""
        def offered(dev):
            return [{**{k: v for k, v in c['def'].to_dict().items() if k in (
                        'name', 'label', 'params', 'safe', 'alias', 'verify', 'writes')}, 'lease_s': c['lease_s']}
                    for c in cs._commands_for(dev) if c['enabled'] and c['faces'].get('api', True)]
        devices = [{'device': d.id, 'name': d.name or d.id, 'commands': cmds}
                   for d in config.devices if d.enabled and (cmds := offered(d))]
        groups = []
        for ep in config.endpoints or []:
            by: Dict[str, List] = {}
            for d in config.endpoint_devices(ep['id']):
                by.setdefault(getattr(d, 'group_id', '') or 'units', []).append(d)
            groups += [{'endpoint': ep['id'], 'group': g, 'first': devs[0].id, 'name': f"{ep.get('name') or ep['id']} · {g}", 'units': len(devs),
                        'commands': cmds} for g, devs in by.items() if (cmds := offered(devs[0]))]
        seqs = [{'sequence': str(s.get('id')), 'name': s.get('label') or s.get('id'), 'params': s.get('params') or {}}
                for s in state.sequence_store.load()]
        return {'devices': devices, 'groups': groups, 'sequences': seqs,
                'mqtt': {'root': MQTT_ROOT, 'refused': state.mqtt_writes_refused(), 'standby': not ctx.gw_role.active, 'ha': bool(config.mqtt.ha_discovery_enabled)}}

    @r.get("/api/quick-actions/{aid}")
    def get_quick_action(aid: str):
        """One action with its state and `plan`: what a press writes, for how long, what comes after,
        and the armed rules on the same channel. A switch has `plan` for on and `plan_off` for off."""
        raw = _get(aid)
        out = state.quick_actions.view(raw)
        try:
            out['plan'] = None if out['problem'] else state.quick_actions.plan(raw)
            if is_switch(raw) and out['plan']:
                out['plan_off'] = state.quick_actions.plan(raw, 'off')
        except Gone as e:
            out.update(plan=None, problem=e.view)
        return out

    @r.post("/api/quick-actions")
    def create_quick_action(request: Request, payload: Dict = Body(...)):
        """Save a new action. Nothing is written to a device, armed or enabled. `id` may be left
        out: it is made from the name."""
        with changing:
            ep = write_gate.epoch(_store().path)      # a restore between load and save: 409
            rows = _rows()
            taken = {x['id'] for x in rows}
            raw = _clean(payload)
            raw.setdefault('id', id_for(raw.get('label', ''), taken))
            _refuse(validate_quick_action(raw))
            if raw['id'] in taken:
                _refuse([f"id: '{raw['id']}' already exists"])
            _refuse(state.quick_actions.refusals(raw) or _shut(raw))
            _store().save(rows + [raw], since=ep)
        _heard()
        _audit(request, 'quick action created', raw['id'], target=raw['target'])
        return {"status": "created", "quick_action": state.quick_actions.view(_get(raw['id']))}

    @r.post("/api/quick-actions/check")
    def check_quick_action(payload: Dict = Body(...)):
        """What a save would say, without saving: `errors`, and for a switch the state its reading gives now
        (`switch`), with `reading`, the number of the field `state` names, and `rules`, the armed ones on the
        same setting that it could pause. Nothing is written."""
        raw = _clean({**payload, 'id': 'check', 'label': payload.get('label') or 'check'})
        errs, out = validate_quick_action(raw), {}
        field = raw['state'].get('field') if isinstance(raw.get('state'), dict) else None
        t = raw.get('target') if isinstance(raw.get('target'), dict) else {}
        devs = [t.get('device')] if t.get('device') else [d.id for d in config.endpoint_devices(t.get('endpoint'))
                                                         if (getattr(d, 'group_id', '') or 'units') == t.get('group')] if t.get('endpoint') else []
        if isinstance(field, str) and field and devs:
            dev = config.get_device(devs[0])
            out['reading'] = state.quick_actions.d.read(dev, field)[0] if dev is not None else None
        if not errs:
            errs = state.quick_actions.refusals(raw) or _shut(raw)
        if not errs and is_switch(raw):
            out['switch'] = state.quick_actions.switch_state({**raw, 'id': ''})     # no action's own last press
            out['rules'] = sorted({x['rule'] for way in ('on', 'off') for u in state.quick_actions.plan(raw, way)['units'] for x in u['rules'] if x['pausable']})
        return {'errors': errs, **out}

    @r.put("/api/quick-actions/order")
    def order_quick_actions(request: Request, payload: Dict = Body(...)):
        """`{ids: [...]}`: the whole list in its new order."""
        ids = payload.get('ids')
        with changing:
            ep = write_gate.epoch(_store().path)
            by = {x['id']: x for x in _rows()}
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or sorted(ids) != sorted(by):
                _refuse(["ids: every quick action once — the list changed meanwhile, load it again"])
            _store().save([by[i] for i in ids], since=ep)
        _audit(request, 'quick actions ordered', '', ids=ids)
        return {"status": "ordered", "ids": ids}

    @r.put("/api/quick-actions/{aid}")
    def update_quick_action(aid: str, request: Request, payload: Dict = Body(...)):
        """Replace an action. One whose device or command is gone can still be renamed or moved:
        the target is asked again only when what it does changes."""
        with _alone(aid):
            ep = write_gate.epoch(_store().path)
            rows = _rows()
            old = next((x for x in rows if x['id'] == aid), None)
            if old is None:
                raise HTTPException(status_code=404, detail="quick action not found")
            if payload.get('id', aid) != aid:
                _refuse(["id: cannot be changed"])
            raw = _clean({**payload, 'id': aid, 'order': old.get('order', 0)})
            _refuse(validate_quick_action(raw))
            does = [(k, old.get(k) or None) for k in ('target', 'duration_s', 'pause_rules', 'pause_s', 'type', 'off', 'state')]
            changed = any((raw.get(k) or None) != v for k, v in does)
            if changed:
                if state.quick_actions.view(old)['state'] in ('sending', 'active'):
                    raise HTTPException(status_code=409, detail={"errors": [f"'{aid}' is active: stop it first"]})
                _refuse(state.quick_actions.refusals(raw))
            if raw.get('mqtt') and (changed or not old.get('mqtt')):
                _refuse(_shut(raw))
            _store().save([raw if x['id'] == aid else x for x in rows], since=ep)
            if changed:
                state.quick_actions.redefined(aid)
        _heard()
        _audit(request, 'quick action updated', aid, target=raw['target'])
        return {"status": "updated", "quick_action": state.quick_actions.view(_get(aid))}

    @r.delete("/api/quick-actions/{aid}")
    def delete_quick_action(aid: str, request: Request):
        """Refused while it is active: its Stop would go with it."""
        with _alone(aid):
            ep = write_gate.epoch(_store().path)
            rows = _rows()
            old = next((x for x in rows if x['id'] == aid), None)
            if old is None:
                raise HTTPException(status_code=404, detail="quick action not found")
            if state.quick_actions.view(old)['state'] in ('sending', 'active'):
                raise HTTPException(status_code=409, detail={"errors": [f"'{aid}' is active: stop it first"]})
            _store().save([x for x in rows if x['id'] != aid], since=ep)
            state.quick_actions.forget(aid)
        _heard()
        _audit(request, 'quick action deleted', aid)
        return {"status": "deleted"}

    @r.post("/api/quick-actions/{aid}/run")
    def run_quick_action(aid: str, request: Request, payload: Dict = Body(default={})):
        """One press. `{press: "<8..64 characters>"}` names it: the same one again answers what the first
        did and writes nothing. `version` (from the action as it was shown) refuses the press when the action
        does something else by now. A switch needs `do`: "on" or "off". Waits for the devices' answer; a sequence goes on in the background."""
        who, ip = cs._cmd_gate(request)
        body = payload or {}
        code, res = state.quick_actions.press(_get(aid), press_id=body.get('press'), version=body.get('version'), who=who, ip=ip,
                                             do=body.get('do'))
        return JSONResponse(res, status_code=code)

    @r.post("/api/quick-actions/{aid}/stop")
    def stop_quick_action(aid: str, request: Request):
        """The end of its time, now: the gateway writes the command's safe value; a sequence is
        cancelled. As the return at the end of a lease, it also works while writes are off."""
        who, _ip = cs._cmd_gate(request, dry_run=True)
        if not ctx.gw_role.active:
            raise HTTPException(status_code=503, detail={"errors": [ctx.gw_role.status_text()]})
        if not (ctx.auth_state.enabled or ctx.api_key):
            raise HTTPException(status_code=403, detail={"errors": [
                "writes require authentication — enable login (ui.auth) or set an API_KEY"]})
        code, res = state.quick_actions.stop(_get(aid), who=who)
        if code != 409:
            _audit(request, 'quick action stopped', aid, result=res['status'])
        return JSONResponse(res, status_code=code)

    @r.post("/api/quick-actions/{aid}/dry-run")
    def dry_run_quick_action(aid: str, request: Request, payload: Dict = Body(default={})):
        """What a press would write, frame by frame: only reads go to the device. `do` as for a press."""
        who, ip = cs._cmd_gate(request, dry_run=True)
        code, res = state.quick_actions.dry_run(_get(aid), who=who, ip=ip, do=(payload or {}).get('do'))
        return JSONResponse(res, status_code=code)

    return r
