# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Device and sink up/down alerts, out of the harvester loop (ADR-0053).

A device poll can miss once (TCP reconnect, one timeout) and recover on the next poll; every
such blink is noise. The transition is logged at once; the "down" alert fires only if the link
is still down after ``DOWN_GRACE_S``, and the recovery only if a down alert was sent. Each pair
is a Klopot episode: ``dev:<id>`` for a device, ``sink:mqtt`` / ``sink:influx`` for a sink.

A device that sleeps with the sun (``sun_sleep``, NIGHT-DEV-1) going quiet while it is asleep
fires nothing, and its grace starts only once it is no longer asleep (dawn). While the sun is
low, a recovery is announced only after the device has stayed live ``UP_HOLD_LOW_SUN_S``: an
episode opened by day stays open through the night instead of closing and reopening on every
night wake of the datalogger.
"""
from __future__ import annotations

import time
from typing import Callable, Dict, Optional, Set

from multibus.outputs.alerting import sun_sleep

DOWN_GRACE_S = 45.0


class LinkAlertTracker:
    def __init__(self, fire: Callable[..., None], event_log, clock: Callable[[], float] = time.time,
                 sun: Optional[Callable[[str], Optional[float]]] = None):
        self._fire = fire            # AlertManager.fire
        self.event_log = event_log
        self._clock = clock
        # (link) -> the sun's elevation at a device that sleeps with it, else None
        self._sun = sun
        self.prev: Dict[str, Optional[bool]] = {}
        self.down_since: Dict[str, float] = {}
        self.up_since: Dict[str, float] = {}
        self.live_elev: Dict[str, float] = {}     # the sun's elevation when last live
        self.quiet_since: Dict[str, float] = {}   # when it last went quiet (never refreshed)
        self.alerted_down: Set[str] = set()

    def _elevation(self, pk: str) -> Optional[float]:
        if self._sun is None or not pk.startswith("dev:"):
            return None
        try:
            return self._sun(pk)
        except Exception:  # noqa: BLE001 — no sun, no sleep
            return None

    @staticmethod
    def episode(pk: str) -> str:
        return pk if pk.startswith("dev:") else f"sink:{pk}"

    def update(self, pk: str, src: str, connected: bool, signal: str, enabled: bool) -> None:
        """One observation of link ``pk`` (``dev:<id>``, ``mqtt``, ``influx``). ``enabled``:
        the signal (``alerts.signals.device`` / ``sink``) is on."""
        now = self._clock()
        elev = self._elevation(pk)
        quiet_for = now - self.quiet_since.get(pk, now)
        asleep = not connected and sun_sleep.asleep(elev, self.live_elev.get(pk), quiet_for)
        if self.prev.get(pk) is not None and connected != self.prev[pk]:
            if asleep:
                self.event_log.add('info', src, 'asleep — the sun is down', 'transition')
            else:
                self.event_log.add('info' if connected else 'error', src,
                                   'connected' if connected else 'disconnected', 'transition')
            if not connected:
                self.down_since[pk] = now
                self.quiet_since[pk] = now
                self.up_since.pop(pk, None)
            else:
                self.down_since.pop(pk, None)
                self.quiet_since.pop(pk, None)
                self.up_since[pk] = now
        if connected:
            self.up_since.setdefault(pk, now)
            if elev is not None:
                self.live_elev[pk] = elev
        elif asleep and pk in self.down_since:
            self.down_since[pk] = now            # asleep is not down: the grace starts at dawn
        if enabled:
            # device_id for alertd per-device routing/rules (ADR-0043 C)
            ctx = {'device_id': pk[4:]} if signal == 'device' and pk.startswith('dev:') else None
            if (not connected and pk in self.down_since and pk not in self.alerted_down
                    and now - self.down_since[pk] >= DOWN_GRACE_S):
                self.alerted_down.add(pk)
                self._fire('error', f'{pk}:down', src, 'down — not responding', context=ctx,
                           episode=self.episode(pk))
            elif connected and pk in self.alerted_down and (
                    not sun_sleep.sun_low(elev)
                    or now - self.up_since[pk] >= sun_sleep.UP_HOLD_LOW_SUN_S):
                self.alerted_down.discard(pk)
                self._fire('info', f'{pk}:up', src, 'recovered — connected', context=ctx,
                           episode=self.episode(pk), resolves=True)
        self.prev[pk] = connected

    def live_for(self, pk: str) -> Optional[float]:
        """How long link ``pk`` has been live without a break (None: not live)."""
        if not self.prev.get(pk) or pk not in self.up_since:
            return None
        return self._clock() - self.up_since[pk]

    def forget(self, pk: str) -> None:
        """Its episode was closed without a recovery (signal off, removed, standby): a link
        still down is detected and announced again."""
        self.alerted_down.discard(pk)

    def drop_devices(self) -> None:
        """A standby: forget every device link (becoming active starts clean); sinks stay."""
        for k in [k for k in self.prev if not k.startswith(('mqtt', 'influx'))]:
            self.prev.pop(k, None)
            self.down_since.pop(k, None)
            self.up_since.pop(k, None)
            self.live_elev.pop(k, None)
            self.quiet_since.pop(k, None)
            self.alerted_down.discard(k)
