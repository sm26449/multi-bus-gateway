# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A device that goes away is first returned to safe (ADR-0062, CX-FLOW-01).

A write lease promises that a value set on a device ends. The promise needs the
device: its revert finds the running client when it fires. So before a device is
removed, switched off or moved to another wire, its leases are reverted while it
is still there, and what the device did not confirm stops the change — unless
the caller says ``force``, and then what was left behind is said out loud.
"""
from __future__ import annotations

import contextlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List

from fastapi import HTTPException

from multibus.devices.device_registry import lease_ends

logger = logging.getLogger("multibus.api")


@dataclass
class Left:
    """What a forced change left on the devices."""
    dropped: List[Dict[str, Any]] = field(default_factory=list)

    def tell(self, answer: Dict[str, Any]) -> Dict[str, Any]:
        """The answer of the request, with the leases it dropped (when any)."""
        return {**answer, "leases_dropped": self.dropped} if self.dropped else answer


def ending(old_devices: Iterable, new_devices: Iterable) -> List[str]:
    """The ids whose leases a new device list ends; a component reads and writes
    through its parent's connection and goes with it."""
    new = {d.id: d for d in new_devices}
    old = list(old_devices)
    out = {d.id for d in old if lease_ends(d, new.get(d.id))}
    return sorted(out | {d.id for d in old if d.component_of and d.component_of in out})


class SafeReturn:
    """Returns devices to safe before they go away."""
    BUDGET_S = 10.0          # everything: the running write, then the reverts (the device lock is held)

    def __init__(self, *, app, registry, lease_mgr, dispatch, stop_refreshes=lambda _id: None):
        self.app, self.registry, self.leases, self.dispatch = app, registry, lease_mgr, dispatch
        self.stop_refreshes = stop_refreshes

    def live(self, ids: Iterable[str]) -> List[Dict[str, Any]]:
        return self.leases.leases_of(ids)

    @contextlib.contextmanager
    def leaving(self, ids: Iterable[str], what: str, force: bool = False, hold: Iterable[str] = ()):
        """Around the change itself. While it lasts the devices take no write but
        a return to safe. On entry: what waits is cancelled, what runs is waited
        for, the leases are reverted. Not all confirmed: 409, and nothing has
        been changed — or, with ``force``, they are dropped and it goes on.
        ``hold``: devices that stay, but take no write either until the change is
        in effect (their settings are the ones of before)."""
        ids = set(ids)
        held = ids | set(hold)
        if not held:
            yield Left()
            return
        with self.registry.lock:
            ids_marked = held - self.registry.closing
            self.registry.closing |= ids_marked
        try:
            left = Left(self._return(ids, what, force) if ids else [])
            try:
                yield left
            except Exception:
                logger.warning("%s: not done, but %s went back to safe and no longer repeat a command by themselves",
                               what, ', '.join(sorted(ids)))
                raise
            if force:
                self._no_refresh(ids)            # one armed by a write that was still running
                # what a write that was still running armed meanwhile was for the
                # device as it was: its revert would go to the new wire
                late = self.leases.leases_of(ids)
                for did in sorted(ids):
                    self.leases.clear_device(did)
                self._tell(late, what)
        finally:
            with self.registry.lock:
                self.registry.closing -= ids_marked

    def _return(self, ids: set, what: str, force: bool) -> List[Dict[str, Any]]:
        end = time.monotonic() + self.BUDGET_S

        def left_s() -> float:
            return max(0.0, end - time.monotonic())
        # half of the time at most: the reverts need theirs
        quiet = self.dispatch.quiesce(ids, self.BUDGET_S / 2)
        quiet = self.registry.writes_ended(ids, max(0.0, left_s() - self.BUDGET_S / 2)) and quiet
        before = self.leases.leases_of(ids)
        kept = self.leases.release(ids, left_s()) if before else []
        if not kept and quiet:
            self._no_refresh(ids)
            return []
        keys = {(x['device'], x['register_type'], x['address']) for x in kept}
        reverted = [x for x in before if (x['device'], x['register_type'], x['address']) not in keys]
        if not force:
            errors = [f"{what}: {self._say(x)}" for x in kept]
            if not quiet:
                errors.append(f"{what}: a write to it is still running")
            raise HTTPException(status_code=409, detail={
                "errors": errors + ["nothing was changed — try again, or go on with ?force=true and set the safe "
                                    "value on the device by hand"],
                "leases": kept, "reverted": reverted, "busy": not quiet})
        for did in sorted(ids):
            self.leases.clear_device(did)
        self._no_refresh(ids)
        self._tell(kept, what)
        return kept

    def _no_refresh(self, ids: set) -> None:
        """A command the gateway repeats by itself ends with the device it was
        given to: on another wire it would set other hardware, with no lease."""
        for did in sorted(ids):
            self.stop_refreshes(did)

    @staticmethod
    def _say(x: Dict[str, Any]) -> str:
        reg = f"command {x['command']}" if x.get('command') else f"{x['register_type']} {x['address']}"
        return (f"{x['device']} did not confirm its safe value {x['safe_value']!r} ({reg})"
                + (f": {x['reason']}" if x.get('reason') else ''))

    def _tell(self, kept: List[Dict[str, Any]], what: str) -> None:
        st = self.app.state
        for x in kept:
            msg = f"{what}: {self._say(x)} — the lease was dropped; check the device by hand"
            logger.error("WRITE-LEASE dropped without its safe value: %s", msg)
            try:
                st.alert_mgr.fire('error', f"lease:{x['device']}:{x['address']}", 'lease', msg, transition=True,
                                  context={'device_id': x['device']})
                st.audit_log.append(user='lease', ip='-', action='write lease dropped', status='failed',
                                    target=f"{x['device']} {x['register_type']}@{x['address']}",
                                    detail={'safe_value': x['safe_value'], 'command': x.get('command'), 'why': what,
                                            'reason': x.get('reason')})
            except Exception:  # noqa: BLE001 — telling never stops the change
                logger.exception("telling about a dropped lease")
