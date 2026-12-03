# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the Klopot episode reconciler knows about an open episode (ADR-0053 D7/D8).

``probe(entry, ctx)`` → ``(verdict, message)``:

* ``standby`` — this gateway is standby (the partner judges): close;
* ``off`` — the family's signal (or a meter condition's limit) is switched off: close;
* ``gone`` — the object is absent, disabled or no longer monitored *by its configuration*:
  close;
* ``good`` — positive evidence the condition is over (a read after this boot, a live sink, a
  fresh inactive field, a meter serving, clean bridge polls, a rules tick after boot). Only a
  *carried* episode (opened by an earlier run) is closed on it; an owned one is closed by its
  tracker;
* ``keep`` — anything else. A runtime absence (registry not built, no meter manager yet, an
  adapter not ok) is never "gone".

``ctx`` is a plain namespace the harvester fills (``harvest_context``); tests pass fakes.
"""
from __future__ import annotations

from typing import Tuple

from multibus.outputs.alerting.episodes import family_of
from multibus.outputs.alerting.sun_sleep import UP_HOLD_LOW_SUN_S

STANDBY = "standby — judged by the partner gateway"
OFF = "monitoring switched off"
REMOVED = "removed from the configuration"
DISABLED = "disabled"
RULES_START_GRACE_S = 120.0
KEEP = ("keep", "")


def probe(entry: dict, ctx) -> Tuple[str, str]:
    fam = family_of(entry.get("episode"))
    if fam is None:
        return KEEP
    if not ctx.active and fam != "sink":         # sinks are this gateway's own, judged here
        return ("standby", STANDBY)
    if not (ctx.signals or {}).get(fam, True):
        return ("off", OFF)
    return _FAMILIES[fam](entry, ctx)


def _device(entry, ctx):
    did = entry["episode"][len("dev:"):]
    cfg = ctx.device_config(did)
    if cfg is None:
        return ("gone", REMOVED)
    if not getattr(cfg, "enabled", True):
        return ("gone", DISABLED)
    client = ctx.device_client(did)
    if client is None:
        return KEEP
    last = (client.get_stats() or {}).get("last_success_ts")
    live = getattr(ctx, "client_is_live", lambda c: True)(client)
    if getattr(ctx, "sun_low", lambda d: False)(did):
        # a datalogger's night wake is no recovery: while the sun is low, the tracker's hold
        live = getattr(ctx, "live_for", lambda d: None)(did)
        if live is None or live < UP_HOLD_LOW_SUN_S:
            return KEEP
    if last and last > ctx.boot_wall and live:   # a real read since this start, and live now
        return ("good", "recovered — connected")
    return KEEP


def _sink(entry, ctx):
    name = entry["episode"][len("sink:"):]
    if not ctx.sink_configured(name):
        return ("gone", REMOVED)
    st = ctx.sink_stats(name)
    if st and st.get("connected"):
        return ("good", "recovered — connected")
    return KEEP


def _alarm(entry, ctx):
    c = entry.get("context") or {}
    did, field, value = c.get("device_id"), c.get("field"), c.get("value")
    label = c.get("label") or field
    if not did or not field:
        return KEEP
    cfg = ctx.device_config(did)
    if cfg is None:
        return ("gone", REMOVED)
    if not getattr(cfg, "enabled", True):
        return ("gone", DISABLED)
    declared = ctx.alarm_declared(did, field)
    if declared is False:                        # only a template that resolved says so
        return ("gone", f"{label}: no longer declared by the template")
    now = ctx.alarm_now(did, field)
    if not now:
        return KEEP
    fresh, active = now
    if not fresh:
        return KEEP
    if active is None or str(active) != str(value):
        return ("good", f"{label}: cleared")
    return KEEP


def _vmeter(entry, ctx):
    try:
        _p, vid, cond = entry["episode"].split(":", 2)
    except ValueError:
        return KEEP
    mgr = ctx.vmeter_manager
    if mgr is None:
        return KEEP
    conf = mgr.configured()
    if conf is None:
        return KEEP                              # unreadable: unknown, not removed
    if vid not in conf:
        return ("gone", REMOVED)
    if not conf[vid]:
        return ("gone", DISABLED)
    sample = next((s for s in mgr.alert_samples() if s.get("id") == vid), None)
    limits = ctx.vmeter_limits(sample or {})
    lim = limits.get("consumer_idle_s" if cond == "consumer" else f"{cond}_s")
    if lim is not None and not lim:
        return ("off", OFF)
    if sample is None:
        return KEEP
    if cond in ("not_serving", "held"):
        return ("good", "serving again") if sample.get("serving") == "ok" else KEEP
    if cond == "consumer":
        idle = sample.get("idle_s")
        if idle is not None and lim is not None and idle <= lim:
            return ("good", "its consumer is polling again")
    return KEEP


def _bridge(entry, ctx):
    try:
        _p, bid, port, kind = entry["episode"].split(":", 3)
        port = int(port)
    except ValueError:
        return KEEP
    bd = ctx.bridge_diag
    if bd is None:
        return KEEP
    if not bd.monitored(bid):
        return ("gone", REMOVED)
    if not bd.monitored(bid, port):
        return ("gone", "the bridge no longer reports this port")
    if bd.alert_evidence(bid, port, kind) is True:
        return ("good", f"{kind}: back to normal")
    return KEEP


def _rules(entry, ctx):
    rt = ctx.rules
    if rt is None:
        return KEEP
    if not rt.started:
        if ctx.now_mono - ctx.boot_mono > RULES_START_GRACE_S:
            return ("gone", "the rules engine is not running on this gateway")
        return KEEP
    last = rt.last_tick_mono
    if last is not None and last > ctx.boot_mono:
        return ("good", "the rules engine runs again")
    return KEEP


_FAMILIES = {"device": _device, "sink": _sink, "alarm": _alarm, "vmeter": _vmeter,
             "bridge": _bridge, "rules": _rules}
