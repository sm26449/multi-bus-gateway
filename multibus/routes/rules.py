# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Rules — the declarative controller's API (docs/rules-design.md §5.1).
Everything goes through ``app.state.rules_runtime``; mutations are audited
by the runtime with who/via. Sync routes: the runtime holds a lock and may
run a command (seconds) when a rule is released."""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Request, Response
from multibus.core import prerequisites as prereq
from multibus.core import why as _why
from multibus.control.rules_runtime import HoldChanged
from multibus.core.config.models import ConfigSaveBlocked

from multibus import write_guard
from ..devices import text_inputs
from ..payload import flag
from ._shared import feeds_status, influx_failed


def payload_mode_armed(_raw: Dict, original) -> bool:
    """Whether the file had the rule armed (it is imported as shadow anyway —
    the preview says so, so nobody is surprised it is not running)."""
    return isinstance(original, dict) and str(original.get("mode", "")) == "armed"


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["rules"])

    def _rt():
        rt = getattr(ctx.app.state, "rules_runtime", None)
        if rt is None:
            raise HTTPException(status_code=503, detail="rules are not initialized")
        return rt

    def _who(request: Request) -> str:
        return getattr(request.state, "user", None) or ("api-key" if ctx.api_key else "anon")

    def _arm_gate(request: Request) -> str:
        """Arming is the act that lets a rule write: it needs the master switch
        and an authenticated caller. Shadow rules are configuration."""
        if not ctx.config.security.allow_writes:
            raise HTTPException(status_code=403, detail={"errors": [
                "Writes are disabled — set security.allow_writes=true before arming a rule"],
                **prereq.detail([prereq.allow_writes(ctx.config)])})      # the guided dialog (ADR-0046)
        if not (ctx.auth_state.enabled or ctx.api_key):
            raise HTTPException(status_code=403, detail={"errors": [
                "arming requires authentication — enable login (ui.auth) or set an API_KEY"]})
        return _who(request)

    def _gate(request: Request, payload: Dict = None) -> str:
        if payload is not None and payload.get('mode') == 'armed':
            return _arm_gate(request)
        return _who(request)

    def _errs(errs):
        if errs:
            # additive: the refusals that name a field, keyed by it (ADR-0006)
            fields = {}
            for e in errs:
                head, sep, msg = str(e).partition(': ')
                if sep and re.fullmatch(r'[A-Za-z_][\w.\[\]]*', head):
                    fields.setdefault(head, msg)
            raise HTTPException(status_code=422, detail={"errors": errs, **({"fields": fields} if fields else {})})

    def _text_errs(rt, raw: Dict, rid: Optional[str] = None) -> list:
        """The text-decoded fields this save would START reading (UC-G1): a
        formula never gets a value from one. What the stored rule reads already
        is not judged — an old rule can always be edited, disarmed, retired."""
        from ..core.expressions import value_refs
        keys = ('signal', 'when', 'release', 'keep_on_while')
        old = rt.raw.get(rid) if rid else None
        had = {ref for k in keys for ref in value_refs(str((old or {}).get(k) or ''))}
        return [f"{k}: {text_inputs.sentence(ref)}" for k in keys
                for ref in text_inputs.text_reads(ctx.config, str(raw.get(k) or '')) if ref not in had] \
            + [f"{k}: {p}" for k in keys if str(raw.get(k) or '') != str((old or {}).get(k) or '')
               for p in text_inputs.state_problems(ctx.config, str(raw.get(k) or ''))]

    def _would(rt, raw: Dict, rid: Optional[str]) -> Dict:
        # what a save would do, nothing stored, nothing released (?dry_run=true)
        from multibus.control.rules import same_definition
        # ... and what it would drive, from the draft: a person confirms what
        # is sent, never what is stored (ADR-0087)
        if rid is None:
            return {"status": "valid", "would": "create", **rt.drives(raw)}
        prev = rt.raw.get(rid)
        same = prev is not None and rid not in rt.errors and same_definition(prev, raw)
        return {"status": "valid", "would": "unchanged" if same else "update",
                "starts_over": not same and rt.starts_over(rid, raw), **rt.drives(raw)}

    def _warns(rt, raw: Dict) -> Dict:
        # advisory only, never a refusal (ADR-0059); absent when there is none
        w = rt.warnings(raw)
        return {"warnings": w} if w else {}

    def _fresh(rt, rule_id: str) -> Dict:
        # what this request releases, and only that: a note left by another
        # path (MQTT, a reload) never rides on an unrelated answer
        rt.__dict__.setdefault('release_warnings', {}).pop(rule_id, None)
        released = rt.__dict__.setdefault('released', {})
        released.pop(rule_id, None)
        return released

    def _release_warning(rt, rule_id: str) -> Dict:
        # a rule that left armed but could send nothing back to safe says why
        # (release_why: the same with its codes, for a page in another language)
        w = rt.__dict__.setdefault('release_warnings', {}).pop(rule_id, None)
        codes = [_why.wire(x) for x in rt.__dict__.setdefault('release_whys', {}).pop(rule_id, [])]
        return {"release_warning": w, **({"release_why": codes} if codes else {})} if w else {}

    # a force set or ended here and not evaluated yet: what the rule asks for is then not what
    # it last decided. Only said, never read by the engine.
    turns: Dict[str, Any] = {}

    def _turn(rt, d: Dict) -> Dict:
        """``turn``: force / end_force until the first evaluation that began after it, else null;
        ``next_in_s``: when the next one is due, null for a rule that is not evaluated."""
        lv = d.get('live') or {}
        last, runs = rt.last_tick_mono, d.get('enabled') is not False and not lv.get('error')
        if not runs or last is None:
            return {"turn": None, "next_in_s": None}
        what, at = turns.get(d['id'], (None, 0.0))
        if what and (lv.get('last_tick') or 0) > at:
            turns.pop(d['id'], None)
            what = None
        return {"turn": what, "next_in_s": round(max(0.0, last + rt._period() - rt._mono()), 1)}

    def _turned(rule_id: str, what: str) -> Dict:
        rt = _rt()
        turns[rule_id] = (what, rt._clock())
        d = rt.get(rule_id) or {}
        return {"status": "ok", "rule": {**d, **_turn(rt, d)} if d else None}

    @r.get("/api/rule-presets")
    def rule_presets():
        """The rule examples the templates of the configured devices ship,
        made concrete for each device ({device} → its id), always shadow.
        The editor offers them as a starting point; nothing is created here."""
        from ..catalog.device_template import rule_preset_for
        out = []
        tr = getattr(ctx, 'template_registry', None)
        for dev_cfg, _c in (ctx.registry or []):
            tpl = tr.get(dev_cfg.template) if (tr and getattr(dev_cfg, 'template', '')) else None
            for p in (getattr(tpl, 'rules', None) or []):
                out.append({'device': dev_cfg.id, 'device_name': dev_cfg.name or dev_cfg.id,
                            'template': tpl.id, 'preset': p.get('id'), 'label': p.get('label') or p.get('id'),
                            'description': p.get('description', ''),
                            'rule': rule_preset_for(p, dev_cfg.id)})
        return {"presets": out}

    @r.get("/api/rule-fields")
    def rule_fields(device: str):
        """The names a formula may read on a device or an installation — the
        very set a rule's inputs are judged against — for the editors'
        `device.field` autocomplete. `fields: null` when they cannot be
        judged yet (nothing running, an MQTT input before its first
        message); units from what it has read."""
        fields_of = getattr(_rt(), '_fields_of', None)
        names = fields_of(device) if fields_of else None
        if names is False:
            raise HTTPException(status_code=404, detail=f"no device or installation {device!r}")
        # units: what the running drivers are told (a device not reading yet
        # has them too), then what it has read
        units = {}
        for dev_cfg, client in (ctx.registry or []):
            if dev_cfg.id != device:
                continue
            parts = getattr(client, 'parts', None)
            for drv in ([d for _s, d in parts] if parts else [client]):
                for reg in list(getattr(drv, 'registers', None) or []):
                    if getattr(reg, 'unit', '') and reg.name not in units:
                        units[reg.name] = reg.unit
        for it in list(((ctx.registry.store_for(device) if ctx.registry else None) or {}).values()):
            if it.get('name') and it.get('unit'):
                units.setdefault(it['name'], it['unit'])
        return {"device": device,
                "fields": None if names is None else
                [{"name": n, "unit": units.get(n, "")} for n in sorted(names)]}

    # a rule's own revision (ADR-0030): of what rules.yaml holds. Only an edit
    # and a delete are checked — a stop, a mode change and a hold never are.
    edit_lock = threading.Lock()

    def _rule_rev(rule_id):
        raw = _rt().raw.get(rule_id)
        return None if raw is None else write_guard.rev(raw)

    def _rule_check(if_match: str, kw: Dict) -> None:
        rid = kw.get("rule_id")
        tag = _rule_rev(rid)
        if tag is not None and not write_guard.matches(if_match, tag):
            raise HTTPException(status_code=412, detail={
                "errors": ["If-Match: the rule changed since it was read — reload it and apply the change again"],
                "current": _rt().raw.get(rid), "etag": tag})

    _rule_write = write_guard.guarded('own-rev', check=_rule_check, tag=lambda kw: _rule_rev(kw.get("rule_id")),
                                      lock=lambda kw: edit_lock)

    @contextmanager
    def _still_so():
        """What a person was shown (``seen``, ``ceiling``) is another by now: 409 with what stands."""
        try:
            yield
        except HoldChanged as e:
            raise HTTPException(status_code=409, detail={"errors": [str(e)], **e.now})

    def _ceiling_of(payload: Dict) -> Dict:
        """The ceiling a person was shown (null: none), or {} when it is not named."""
        if 'ceiling' not in payload:
            return {}
        try:
            return {'ceiling': None if payload['ceiling'] is None else float(payload['ceiling'])}
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail={"errors": ["ceiling: a number, or null"]})

    def _seen_of(given: Dict) -> Optional[str]:
        """Which one a person ends: '' when they were shown none, None when it is not named."""
        return str(given['seen'] or '') if 'seen' in given else None

    def _force_seen(rule_id: str, payload: Dict) -> None:
        """`forced_until`: the force a person was shown before arming or enabling
        (0: none). Another by now would go out at once, unseen: 409."""
        if 'forced_until' not in payload:
            return
        try:
            seen = float(payload['forced_until'] or 0)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail={"errors": ["forced_until: a number"]})
        rt = _rt()
        now = max([float(st.forced['until']) for (r_, _d), st in list(rt.states.items())
                   if r_ == rule_id and st.forced and st.forced['until'] > rt._clock()], default=0.0)
        if now and abs(now - seen) > 1:
            raise HTTPException(status_code=409, detail={"errors": ["the rule was forced meanwhile — look at it again"]})

    def _ceiling_seen(rule_id: str, payload: Dict) -> None:
        """`ceiling`: the one a person was shown before arming or enabling (null: none). It cuts what goes
        out, a force too, so another by now is another write than the one confirmed: 409 (F05)."""
        if 'ceiling' not in payload:
            return
        seen, rt = _ceiling_of(payload)['ceiling'], _rt()
        sts = [st for (r_, _d), st in list(rt.states.items()) if r_ == rule_id]
        # one whose time is up is still listed until the next evaluation: either way of showing it is right
        now = {st.ceiling(rt._clock()) for st in sts} | {st.clamp['max'] for st in sts if st.clamp}
        if sts and seen not in now:
            raise HTTPException(status_code=409, detail={"errors": ["the rule's ceiling changed meanwhile — look at it again"]})

    @contextmanager
    def _as_confirmed(request: Request, rule_id: str, starts: bool):
        """Arming, enabling and forcing name the version a person was shown
        (``If-Match``, optional): the rule may drive something else by now.
        What stops a rule is never checked."""
        tag = request.headers.get("If-Match") if starts else None
        if not tag:
            yield
            return
        with edit_lock:
            _rule_check(tag, {"rule_id": rule_id})
            yield

    @r.get("/api/rules")
    def list_rules():
        """Every rule with its live picture: state in words, signal, per-unit
        want / commanded / clamp, the last decision and its reason; its
        ``etag`` is what ``If-Match`` names on the PUT."""
        rt = _rt()
        return {"rules": [{**d, "etag": write_guard.rev(d.get("raw")), **_turn(rt, d)} for d in rt.list()]}
    feeds_status(ctx, "rules", list_rules)

    # ── the editor's YAML view (ADR-0051): state-free helpers ──────────────
    # Nothing is stored here: the YAML view saves through PUT/POST like the
    # form. Neither helper is audited (middleware AUDIT_SKIP_ROUTES).
    def _yaml_refusal(e) -> HTTPException:
        return HTTPException(status_code=422, detail={
            "errors": [f"yaml: {e}"], "fields": {"yaml": str(e)},
            "line": getattr(e, 'line', None), "column": getattr(e, 'column', None)})

    @r.post("/api/rules/yaml/load")
    def yaml_load(payload: Dict = Body(...)):
        """``{yaml, id?}`` → ``{rule}``: one rule from what a person typed.
        ``id`` is the rule being edited (absent for a new one). The rule comes
        back without ``mode``/``enabled``: equal to the rule's own they are
        dropped, different they are refused — arming is said on the rule's page."""
        from multibus.control.rules_yaml import EDITOR_HIDDEN, RuleYamlError, load_text
        try:
            rule = load_text(str(payload.get("yaml") or ""))
        except RuleYamlError as e:
            raise _yaml_refusal(e)
        rid = str(payload.get("id") or "").strip()
        if rid:
            if 'id' in rule and str(rule.get('id')) != rid:
                msg = f"the rule here is '{rid}' — the id cannot change; to copy a rule, add a new one"
                raise HTTPException(status_code=422, detail={"errors": [f"id: {msg}"], "fields": {"id": msg}})
            rule['id'] = rid
        stored = _rt().rules.get(rid) if rid else None
        have = {'mode': stored.mode if stored else 'shadow', 'enabled': stored.enabled if stored else True}
        for key in EDITOR_HIDDEN:
            if key in rule:
                if rule[key] != have[key]:
                    msg = (f"{key} is {have[key]!r} — arm, disarm, enable or disable from the rule's page, "
                           f"not here (remove the `{key}:` line)")
                    raise HTTPException(status_code=422, detail={"errors": [f"{key}: {msg}"], "fields": {key: msg}})
                rule.pop(key)
        return {"rule": rule}

    @r.post("/api/rules/yaml/dump")
    def yaml_dump(payload: Dict = Body(...)):
        """``{rule}`` → ``{yaml}``: the rule as a person edits it (its key
        order, unicode as written, no ``mode``/``enabled``)."""
        from multibus.control.rules_yaml import dump_rule
        rule = payload.get("rule")
        if not isinstance(rule, dict):
            raise HTTPException(status_code=422, detail={"errors": ["rule: a mapping"]})
        return {"yaml": dump_rule(rule)}

    # ── moving rules between installations ─────────────────────────────────
    @r.get("/api/rules/export")
    def export_rules(ids: str = ""):
        """The rules as a YAML file (all, or ``?ids=a,b``): their definitions
        only — no live state, no history. ``mode`` is kept for the record, but
        an import always brings rules in as shadow."""
        # the strict loader reads the export back as it was (ADR-0051)
        from multibus.control.rules_yaml import dump_rules
        rt = _rt()
        want = [x.strip() for x in ids.split(",") if x.strip()]
        raws = [dict(rt.raw[rid]) for rid in rt.raw if not want or rid in want]
        missing = [x for x in want if x not in rt.raw]
        if missing:
            raise HTTPException(status_code=404, detail={"errors": [f"no such rule: {', '.join(missing)}"]})
        body = ("# Multi-Bus Gateway rules — import with Rules → Import\n"
                "# Imported rules arrive in SHADOW: they decide and say so, they write\n"
                "# nothing until someone arms them on the installation that runs them.\n"
                + dump_rules(raws))
        name = (want[0] if len(want) == 1 else "rules") + ".yaml"
        return Response(content=body, media_type="application/x-yaml",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @r.post("/api/rules/import")
    def import_rules(request: Request, payload: Dict = Body(...)):
        """``{yaml, apply: false|true, replace: false|true}``. Without ``apply``
        nothing is written: every rule comes back with what would happen to it
        (``new`` / ``replace`` / ``exists`` / ``invalid``) and why. With it, the
        valid ones are saved. Imported rules ALWAYS arrive in shadow — arming
        is an explicit act on the installation that runs them — and a rule
        that is armed here is never replaced by an import (shadow it first)."""
        from multibus.control.rules_yaml import MAX_IMPORT_YAML, RuleYamlError, load_many
        who = _who(request)
        text = str(payload.get("yaml") or "")
        if len(text) > MAX_IMPORT_YAML:
            raise HTTPException(status_code=413, detail={"errors": ["yaml too large (max 1 MB)"]})
        try:
            # the strict loader (ADR-0051): `22:00` is a time, `on` a word,
            # no anchors/aliases — what a person typed is read as typed
            items = load_many(text)
        except RuleYamlError as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        apply, replace = flag(payload, "apply", False), flag(payload, "replace", False)
        rt = _rt()
        if apply:                                 # a restore running: 409 before any rule (A5-08b)
            from multibus.core import write_gate
            write_gate.check(rt.store.path)
        out, seen = [], set()
        for i, raw in enumerate(items):
            if not isinstance(raw, dict):
                out.append({"id": f"#{i + 1}", "status": "invalid", "errors": ["not a rule (a mapping)"]})
                continue
            raw = {**raw, "mode": "shadow"}      # never arrives armed
            rid = str(raw.get("id") or "")
            entry = {"id": rid or f"#{i + 1}", "label": raw.get("label", ""),
                     "kind": raw.get("kind", ""), "was_armed": payload_mode_armed(raw, items[i])}
            if rid in seen:
                out.append({**entry, "status": "invalid", "errors": [f"id '{rid}' appears twice in the file"]})
                continue
            seen.add(rid)
            exists = rid in rt.rules
            if exists and not replace:
                out.append({**entry, "status": "exists", "errors": [
                    "a rule with this id is already here — tick “replace” to overwrite it"]})
                continue
            if exists and rt.rules[rid].mode == "armed":
                out.append({**entry, "status": "invalid", "errors": [
                    "the rule here is ARMED — put it in shadow before replacing it"]})
                continue
            errs = rt.validate(raw, existing=rid if exists else None) or _text_errs(rt, raw, rid if exists else None)
            if errs:
                out.append({**entry, "status": "invalid", "errors": errs})
                continue
            status = "replace" if exists else "new"
            if apply:
                try:
                    errs, _d = rt.upsert(raw, who=who, via="import")
                except ConfigSaveBlocked as e:      # a restore began meanwhile: said per rule
                    errs = [str(e)]
                if errs:
                    out.append({**entry, "status": "invalid", "errors": errs})
                    continue
                status = "replaced" if exists else "created"
            # what it reads that is not here: said, not refused — it arrives
            # in shadow and is fixed on this installation before arming
            out.append({**entry, "status": status, "errors": [], "inputs": rt.input_problems(raw)})
        ok = sum(1 for x in out if x["status"] in ("new", "replace", "created", "replaced"))
        return {"applied": apply, "rules": out, "ok": ok, "total": len(out)}

    @r.get("/api/rules/{rule_id}")
    def get_rule(rule_id: str, response: Response):
        d = _rt().get(rule_id)
        if d is None:
            raise HTTPException(status_code=404, detail="rule not found")
        response.headers["ETag"] = write_guard.rev(d.get("raw"))
        return {**d, **_turn(_rt(), d)}

    @r.post("/api/rules")
    @write_guard.guarded('own-rev', tag=lambda kw: _rule_rev(str(kw["payload"].get("id", ""))), lock=lambda kw: edit_lock)
    def create_rule(request: Request, payload: Dict = Body(...), dry_run: bool = False):
        who = _gate(request, payload)
        rt = _rt()
        # an editor never sends mode/enabled (ADR-0051): a new rule is shadow
        # and enabled, written out in rules.yaml so the file says so
        payload = {**payload, 'mode': payload.get('mode', 'shadow'), 'enabled': payload.get('enabled', True)}
        if str(payload.get('id', '')) in rt.rules:
            raise HTTPException(status_code=409, detail={"errors": [f"rule '{payload.get('id')}' already exists"]})
        if dry_run:
            _errs(rt.validate(dict(payload)) or _text_errs(rt, payload))
            return {**_would(rt, dict(payload), None), **_warns(rt, dict(payload))}
        _errs(_text_errs(rt, payload))
        errs, d = rt.upsert(dict(payload), who=who, via='api')
        _errs(errs)
        return {"status": "created", "rule": d, "etag": write_guard.rev(d.get("raw")), **_warns(rt, dict(payload))}

    @r.put("/api/rules/{rule_id}")
    @_rule_write
    def update_rule(rule_id: str, request: Request, payload: Dict = Body(...), dry_run: bool = False):
        who = _gate(request, payload)
        rt = _rt()
        if rule_id not in rt.rules:
            raise HTTPException(status_code=404, detail="rule not found")
        # arming, disarming, enabling and disabling are said, never implied: a
        # save that does not name `mode` or `enabled` keeps what the rule has
        # (before, a missing mode meant shadow — a disarm — and a missing
        # enabled meant enabled — which could put an armed rule back to work).
        # A dry run judges that same body, or it would answer for another save.
        body = {**payload, 'id': rule_id}
        stored = rt.rules[rule_id]
        for key in ('mode', 'enabled'):
            if key not in payload:
                body[key] = getattr(stored, key)
        if dry_run:
            _errs(rt.validate(body, existing=rule_id) or _text_errs(rt, body, rule_id))
            return {**_would(rt, body, rule_id), **_warns(rt, body)}
        _errs(_text_errs(rt, body, rule_id))
        released = _fresh(rt, rule_id)
        try:
            errs, d = rt.upsert(body, who=who, via='api')
        except ConfigSaveBlocked as e:
            # a restore running refuses the edit; an edit that also stops the rule
            # still stops it — leaving is never refused (A5-08b)
            change = {k: body[k] for k in ('mode', 'enabled') if body[k] != getattr(stored, k)}
            if stored.mode == 'armed' and stored.enabled and \
                    (change.get('mode') == 'shadow' or change.get('enabled') is False):
                rt.leave(rule_id, change, str(e), who=who)
                raise HTTPException(status_code=409, detail={"errors": [
                    f"{e} — the rule was stopped in memory; the rest of the edit was not saved"]})
            raise
        _errs(errs)
        # a save that leaves armed releases what the rule drove
        # `etag`: of what this save stored — the one an open editor names next (RULE-PAGE-25)
        return {"status": "updated", "rule": d, "etag": write_guard.rev(d.get("raw")), "releasing": released.pop(rule_id, []),
                **_release_warning(rt, rule_id), **_warns(rt, body)}

    @r.delete("/api/rules/{rule_id}")
    @_rule_write
    def delete_rule(rule_id: str, request: Request):
        who = _gate(request)
        rt = _rt()
        released = _fresh(rt, rule_id)
        try:
            found = rt.delete(rule_id, who=who, via='api')
        except ValueError as e:                  # rules.yaml unreadable: nothing written over it
            raise HTTPException(status_code=409, detail={"errors": [str(e)]})
        if not found:
            raise HTTPException(status_code=404, detail="rule not found")
        return {"status": "deleted", "releasing": released.pop(rule_id, []), **_release_warning(rt, rule_id)}

    @r.post("/api/rules/validate")
    def validate_rule(payload: Dict = Body(...)):
        """The rule as a body → what it would see and want right now, against
        the live store, with no state kept. The editor's live preview."""
        return _rt().evaluate_now(dict(payload))

    @r.post("/api/rules/{rule_id}/mode")
    def set_mode(rule_id: str, request: Request, payload: Dict = Body(...)):
        """`{mode: shadow|armed}` — arming is an explicit, audited act; leaving
        armed releases the target to its safe values (on_disable)."""
        who = _gate(request, payload)
        rt = _rt()
        released = _fresh(rt, rule_id)
        with _as_confirmed(request, rule_id, payload.get('mode') == 'armed'):
            if payload.get('mode') == 'armed':
                _force_seen(rule_id, payload)
                _ceiling_seen(rule_id, payload)
            _errs(rt.set_mode(rule_id, str(payload.get('mode', '')), who=who, via='api'))
        # the safe writes run in the background: say which units, the event log says how
        return {"status": "ok", "rule": rt.get(rule_id), "releasing": released.pop(rule_id, []),
                **_release_warning(rt, rule_id)}

    @r.post("/api/rules/{rule_id}/enable")
    def set_enabled(rule_id: str, request: Request, payload: Dict = Body(...)):
        rt = _rt()
        cur = rt.rules.get(rule_id)
        # true or false, said: "false" (a string) or nothing once ENABLED the
        # rule — and an armed one commands its target as soon as it is on
        on = flag(payload, 'enabled')
        who = _gate(request, {'mode': 'armed'} if (cur is not None and cur.mode == 'armed' and on) else None)
        released = _fresh(rt, rule_id)
        with _as_confirmed(request, rule_id, on):
            if on:
                _force_seen(rule_id, payload)
                _ceiling_seen(rule_id, payload)
            _errs(rt.set_enabled(rule_id, on, who=who, via='api'))
        return {"status": "ok", "rule": _rt().get(rule_id), "releasing": released.pop(rule_id, []),
                **_release_warning(rt, rule_id)}

    @r.post("/api/rules/{rule_id}/clamp")
    def set_clamp(rule_id: str, request: Request, payload: Dict = Body(...)):
        """`{max: 60, expires_s: 7200}` — a ceiling on the rule's numeric want.
        It never expires into a step: it holds until the signal is under the
        release threshold."""
        who = _gate(request)
        try:
            mx = float(payload['max'])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=422, detail={"errors": ["max: a number"]})
        _errs(_rt().set_clamp(rule_id, mx, payload.get('expires_s'), who=who, via='api'))
        return {"status": "ok", "rule": _rt().get(rule_id)}

    @r.delete("/api/rules/{rule_id}/clamp")
    def clear_clamp(rule_id: str, request: Request):
        who = _gate(request)
        _errs(_rt().clear_clamp(rule_id, who=who, via='api'))
        return {"status": "ok", "rule": _rt().get(rule_id)}

    @r.post("/api/rules/{rule_id}/override")
    def override(rule_id: str, request: Request, payload: Dict = Body(...)):
        """`{seconds: 900}` — pause the rule so another face may command its
        target; 0 lifts the pause (with `seen`, only that one: the rule's
        `live.pause_id`; another by now is a 409)."""
        who = _gate(request)
        try:
            secs = float(payload.get('seconds', 0))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail={"errors": ["seconds: a number"]})
        with _still_so():
            _errs(_rt().override(rule_id, secs, who=who, via='api', seen=_seen_of(payload)))
        return {"status": "ok", "rule": _rt().get(rule_id)}

    @r.post("/api/rules/{rule_id}/force")
    def force(rule_id: str, request: Request, payload: Dict = Body(...)):
        """`{value: 30, seconds: 3600}` (or `params: {...}`) — the rule asks
        for this for so long, whatever its signal says, then decides again;
        `seconds: 0` ends it. Armed, it writes; in shadow, it says it would.
        `ceiling` (optional): the one the person was shown, null for none; another
        by now is a 409 with `ceiling` and `effective`, what would go out."""
        who = _gate(request)
        params = payload.get('params') if isinstance(payload.get('params'), dict) else None
        with _as_confirmed(request, rule_id, bool(payload.get('seconds'))), _still_so():
            _errs(_rt().force(rule_id, params, payload.get('seconds'), value=payload.get('value'), who=who, via='api',
                              seen=_seen_of(payload), **_ceiling_of(payload)))
        return _turned(rule_id, 'force' if payload.get('seconds') else 'end_force')

    @r.delete("/api/rules/{rule_id}/force")
    def end_force(rule_id: str, request: Request, seen: Optional[str] = None):
        """`seen` (optional): the force to end, the rule's `live.force_id`; another by now is a 409."""
        who = _gate(request)
        with _still_so():
            _errs(_rt().force(rule_id, None, 0, who=who, via='api', seen=seen))
        return _turned(rule_id, 'end_force')

    @r.get("/api/channels/{device_id}")
    def channels(device_id: str):
        """What a device's commands control (channels), the rules on each —
        winner first — and the motor's view (on, for how long, starts in the
        last hour). Rules phase 3."""
        rt = _rt()
        cfg = next((c for c, _cl in (ctx.registry or []) if c.id == device_id), None)
        if cfg is None:
            raise HTTPException(status_code=404, detail="device not found")
        return {"device": device_id, "channels": rt.channel_view(cfg)}

    @r.get("/api/rules/{rule_id}/decisions")
    def decisions(rule_id: str, limit: int = 100):
        rt = _rt()
        if rule_id not in rt.rules:
            raise HTTPException(status_code=404, detail="rule not found")
        return {"decisions": list(rt.decisions.get(rule_id, []))[:max(1, min(limit, 200))]}

    def _known(rule_id: str):
        rt = _rt()
        if rule_id not in rt.rules:
            raise HTTPException(status_code=404, detail="rule not found")
        return rt

    def _said_of(ref: str, cache: Dict) -> Dict:
        """A value's own words: the label and unit its device gives it."""
        dev_id, _, name = ref.partition('.')
        if dev_id not in cache:
            words: Dict = {}
            try:
                dev = ctx.config.get_device(dev_id)
                if dev is not None:
                    for x in ctx.config.unit_registers(dev, shared=True):
                        words[x.name] = (getattr(x, 'label', '') or '', getattr(x, 'unit', '') or '')
                    for c in ctx.config.load_calculated(dev_id):
                        words[c.get('name')] = (c.get('label') or '', c.get('unit') or '')
            except Exception:  # noqa: BLE001 — a name is a help, never a failure
                pass
            cache[dev_id] = words
        label, unit = cache[dev_id].get(name, ('', ''))
        return {**({'label': label} if label else {}), **({'unit': unit} if unit else {})}

    @r.get("/api/rules/{rule_id}/now")
    def rule_now(rule_id: str):
        """Its formulas taken apart: which condition holds, and on what values."""
        rt = _known(rule_id)
        try:
            out = rt.explain(rule_id)
        except KeyError:                      # deleted between the two lines
            raise HTTPException(status_code=404, detail="rule not found")
        cache: Dict = {}
        out['values'] = [{**v, **_said_of(v['ref'], cache)} for v in out['values']]
        return out

    @r.get("/api/rules/{rule_id}/history")
    def rule_history(rule_id: str, hours: int = 24, limit: int = 500):
        """What it decided, read back from InfluxDB (it outlives a restart)."""
        rt = _known(rule_id)
        influx = ctx.influxdb_publisher
        if influx is None or not influx.config.enabled:
            raise HTTPException(status_code=503, detail="InfluxDB not enabled")
        try:
            places = rt.places(rule_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="rule not found")
        if not places:
            raise HTTPException(status_code=503, detail="the history of what this rule drives is not kept in InfluxDB")
        units = []
        for unit, tag, bucket in places:
            got = influx.query_rule_events(rule_id, tag, hours, bucket=bucket, limit=limit)
            if "error" in got:
                raise influx_failed(got)
            units.append({"device": unit, **got})
        return {"hours": max(1, min(hours, 24 * 366)), "units": units}

    @r.get("/api/rules/{rule_id}/versions")
    def rule_versions(rule_id: str):
        """What it was before, the newest first; the first one is what it is now."""
        return {"versions": _known(rule_id).versions.of(rule_id)}

    return r
