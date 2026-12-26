# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Devices that sleep with the sun (NIGHT-DEV-1).

A PV datalogger (a Fronius DataManager, and everything read through it: its Solar API, its
SunSpec Modbus) switches off after sunset and wakes briefly now and then during the night. A
device read through it going quiet at night is asleep, not down. The template says so:
``protocol.sleeps_with_sun: true``; a device is such a sleeper when its template, or the template
of one of its sources, declares it.

The rule is the aggregator's ("asleep, not missing", ``endpoint_aggregator``): with the sun
below ``ASLEEP_BELOW_DEG`` at the device's place, a sleeper that went quiet is asleep provided it
went quiet with the sun already that low, or it is night (below ``NIGHT_BELOW_DEG``). One that
stopped at 14:00 is down, and stays down until night.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Iterable, Optional

from multibus.core import clock
from multibus.core.sun import ASLEEP_BELOW_DEG, NIGHT_BELOW_DEG, elevation_at

# a sleeper back while the sun is low is "recovered" only after it has stayed live this long:
# a DataManager's night wake (about a minute and a half) is not a recovery
UP_HOLD_LOW_SUN_S = 300.0
# the night excuse ends after this long quiet: the longest night it is meant for (about 19 h
# below 5° at 60°N in December). Further north the sun may stay below 5° for weeks, and a
# device quiet for a day is down, not asleep.
MAX_ASLEEP_S = 20 * 3600.0
SLEEPS_KEY = "sleeps_with_sun"
_STARTED = time.time()          # a device never read has been quiet at least since then


def _proto(tpl) -> dict:
    p = tpl.get("protocol") if isinstance(tpl, dict) else getattr(tpl, "protocol", None)
    return p if isinstance(p, dict) else {}


def template_ids(dev_cfg) -> Iterable[str]:
    """The device's template and its sources' templates."""
    ids = [getattr(dev_cfg, "template", "") or ""]
    ids += [getattr(s, "template", "") or "" for s in (getattr(dev_cfg, "sources", None) or [])]
    return [t for t in dict.fromkeys(ids) if t]


def sleeps_with_sun(dev_cfg, get_template: Callable[[str], Any]) -> bool:
    """The device's template (or one of its sources') declares ``protocol.sleeps_with_sun``."""
    if dev_cfg is None:
        return False
    for tid in template_ids(dev_cfg):
        try:
            tpl = get_template(tid)
        except Exception:  # noqa: BLE001 — an unresolved template declares nothing
            tpl = None
        if tpl is not None and _proto(tpl).get(SLEEPS_KEY) is True:
            return True
    return False


def sun_low(elev: Optional[float]) -> bool:
    return elev is not None and elev < ASLEEP_BELOW_DEG


def asleep(elev: Optional[float], last_live_elev: Optional[float],
           quiet_for: float = 0.0) -> bool:
    """A quiet sleeper is asleep: the sun is low and it went quiet with it already low, or it
    is night, and it has not been quiet longer than ``MAX_ASLEEP_S``. ``last_live_elev``: the
    sun's elevation when it was last live (None: not seen live since this start)."""
    if not sun_low(elev) or quiet_for >= MAX_ASLEEP_S:
        return False
    return elev < NIGHT_BELOW_DEG or (last_live_elev is not None
                                      and last_live_elev < ASLEEP_BELOW_DEG)


def quiet_is_sleep(dev_cfg, get_template: Callable[[str], Any], quiet_for: Optional[float],
                   sun: Callable[..., Optional[float]] = elevation_at) -> bool:
    """A device quiet for ``quiet_for`` s (None: never read) is asleep. The alerts remember the sun's
    height when it was last live; here it is worked out from the time, so a page that has just been
    opened gives the same answer."""
    if not sleeps_with_sun(dev_cfg, get_template):
        return False
    now = clock.now()
    seen = now - quiet_for if quiet_for is not None else min(_STARTED, now)
    return asleep(sun(dev_cfg.id), sun(dev_cfg.id, seen), now - seen)
