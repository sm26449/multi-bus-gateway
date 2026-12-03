# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Close the Klopot episodes no tracker will close (ADR-0053 D7/D7a/D8).

Once per harvest round: every open episode is probed (``episode_probes.probe``). Evidence
closes an episode no tracker holds — *carried* (opened by an earlier run, not fired again since)
or dropped by its tracker without a clear (a meter restarted, a device rebuilt); ``held`` says
which (harvester-thread families only; None = unknown = held). Any open episode is closed when
its object left the configuration, its signal is off or this gateway is standby — and then its
tracker forgets it, so an outage still there is announced again; except a sink that is gone:
the harvester still judges it, and forgetting would re-announce it every round. Evidence is
gathered with no lock held; the close rechecks under the ledger's lock ("still open", and for
evidence "still carried"), so a re-fire in between wins. The reconciler
appends the resolve op itself — it never calls ``AlertManager.fire`` (MQTT and the webhook are
not told; nothing there was ever an episode).
"""
from __future__ import annotations

import logging
import time
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)


class EpisodeReconciler:
    def __init__(self, alert_mgr, probe: Callable[[dict], tuple],
                 forget: Optional[Callable[[dict], None]] = None,
                 held: Optional[Callable[[dict], Optional[bool]]] = None, clock=time.time):
        self.am = alert_mgr
        self.probe = probe
        self.forget = forget
        self.held = held
        self.clock = clock

    def _unheld(self, e: dict) -> bool:
        if self.held is None:
            return False
        try:
            return self.held(e) is False
        except Exception:  # noqa: BLE001
            return False

    def run_once(self) -> List[tuple]:
        led = self.am.episodes
        closes = []
        for e in led.entries():
            if e.get("state") != "open":
                continue
            try:
                verdict, message = self.probe(e)
            except Exception:  # noqa: BLE001 — an unreadable source is "unknown", never "gone"
                logger.debug("episode probe %s failed", e.get("key"), exc_info=True)
                continue
            if verdict == "keep":
                continue
            carried = e.get("boot") != led.boot
            if verdict == "good" and not carried and not self._unheld(e):
                continue                         # its tracker holds it and will close it
            closes.append((e, verdict, message, carried))
        closes.sort(key=lambda c: c[1] != "standby")
        done = []
        for e, verdict, message, carried in closes:
            ctx = dict(e.get("context") or {}, message=message, severity="info",
                       ts=round(self.clock(), 1))
            # a carried close rechecks "still carried" under the ledger lock: a re-fire wins
            if not led.note_resolve(e["key"], ctx, only_if_carried=(verdict == "good" and carried)):
                continue
            done.append((e["key"], verdict))
            if (verdict != "good" and not carried and self.forget
                    and not (verdict == "gone" and e.get("family") == "sink")):
                try:
                    self.forget(e)
                except Exception:  # noqa: BLE001
                    logger.debug("forget %s failed", e.get("key"), exc_info=True)
        if done:
            sender = getattr(self.am, "sender", None)
            if sender is not None:
                sender.wake()
        return done
