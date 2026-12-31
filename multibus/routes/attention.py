# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the Status page judges, in one small answer (ADR-0080 A).

The menu's one sign must say what the Status page says. The page judges nine
answers together (``ui/js/status-model.js``), too many to fetch on every page
for a number. This route asks the same views in the gateway and keeps only the
fields that judgement reads; the browser then judges both with the same code, so
there is no second set of rules here.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
from typing import Any, Callable, Dict

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)

HOLD_S = 5.0        # one round of questions serves every open page for this long


def _pick(d: Any, *names: str) -> Dict[str, Any]:
    d = d if isinstance(d, dict) else {}
    return {n: d[n] for n in names if d.get(n) is not None}


def _fleet(a):
    return {"devices": [{"id": d["id"], "alarms": d["alarms"]} for d in a["devices"]
                        if any((d.get("alarms") or {}).get(k) for k in ("danger", "warning"))]}


def _alarms(a):
    return {"alarms": [_pick(x, "key", "severity", "source", "about", "raised", "cleared") for x in a["alarms"]]}


def _vm(a):
    return {"instances": [_pick(i, "name", "template", "port", "enabled", "running", "waits_for_active")
                          for i in a["instances"]]}


def _rules(a):
    out = []
    for r in a["rules"]:
        live = r.get("live") or {}
        out.append({**_pick(r, "id", "label", "mode", "enabled", "reads"),
                    "target": _pick(r.get("target"), "device"),
                    "inputs": [_pick(p, "ref", "problem") for p in r.get("inputs") or []],
                    # only which units: the judgement looks at who they are
                    "live": {**_pick(live, "state", "error"), "units": {u: 1 for u in live.get("units") or {}}}})
    return {"rules": out}


def _sequences(a):
    run = ("status", "started", "ended", "reason")
    return {"sequences": [{**_pick(s, "id", "label"),
                           "running": _pick(s["running"], *run) if s.get("running") else None,
                           "last": [_pick(x, *run) for x in (s.get("last") or [])[:1]]} for s in a["sequences"]]}


def _bridges(a):
    return {"bridges": [{**_pick(b, "id", "name"), "state": _pick(b.get("state"), "status"),
                         "ports": [{"devices": [{"id": d["id"]} for d in p.get("devices") or []]}
                                   for p in b.get("ports") or []]} for b in a["bridges"]]}


def _limits(a):
    return {"status": {"thresholds": _pick((a["status"] or {}).get("thresholds"), "latency_ms")}}


# the Status page's name of each feed, and what its judgement reads of it
_SLIM: Dict[str, Callable[[Any], Any]] = {
    "fleet": _fleet, "alarmList": _alarms, "vm": _vm, "rules": _rules, "sequences": _sequences, "bridges": _bridges,
    "alerts": _limits, "res": lambda a: _pick(a, "uptime_s"), "opcua": lambda a: _pick(a, "enabled", "running", "error"),
}


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["system"])
    held: Dict[str, Any] = {"at": 0.0, "body": None}
    turn = asyncio.Lock()

    async def _ask(view) -> Any:
        return await view() if inspect.iscoroutinefunction(view) else await run_in_threadpool(view)

    async def _round() -> Dict[str, Any]:
        out: Dict[str, Any] = {"failed": []}
        for name, slim in _SLIM.items():
            view = (getattr(ctx, "status_feeds", None) or {}).get(name)
            if view is None:
                continue
            try:
                out[name] = slim(await _ask(view))
            except HTTPException as e:
                if e.status_code != 503:        # 503: this gateway has no such part, nothing of it can be wrong
                    out["failed"].append(name)
                elif name == "opcua":
                    out[name] = {"unavailable": True}
            except Exception:  # noqa: BLE001 — one feed that fails is said, the others still count
                logger.warning("attention: the %s feed failed", name, exc_info=True)
                out["failed"].append(name)
        role = getattr(ctx.app.state, "role", None)
        out["health"] = {"role": _pick(role.status(), "role")} if role is not None else {}
        return out

    @r.get("/api/attention")
    async def get_attention():
        """What the menu's status sign is judged from: the Status page's feeds, only
        the fields its judgement reads, held for 5 seconds. ``failed`` names the
        feeds that did not answer: what is said without them may be incomplete."""
        async with turn:                        # pages that ask together wait for one round
            if held["body"] is None or time.monotonic() - held["at"] >= HOLD_S:
                held["body"] = await _round()
                held["at"] = time.monotonic()
            return held["body"]

    return r
