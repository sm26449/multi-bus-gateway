# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Virtual BMS — the in-process executor (ADR-0037).

``VbmsManager`` is to the Virtual BMS what ``VirtualMeterManager`` is to the virtual meters: it
reads ``config.virtual_bms`` instances, builds a ``VirtualBms`` + ``VbmsControl`` per instance,
sources each one's **live** measured fields from the real pack devices MBG reads (through an
injected ``read_value``, so the value-store format stays out of here), applies the EMS control
plane, and — **only for an armed instance** — runs a ``VbmsRuntime`` loop on a thread through a
``SocketCanTx``.

Safety: an instance is **disarmed by default**; nothing transmits until ``arm(id)``. The host
must take the CAN interface out of listen-only (``SocketCanTx`` refuses otherwise). The pure
pieces (aggregation, control, encoding) are already tested; this wires them to live data and a
thread. The MQTT subscription that calls ``handle_command``, the config schema/validation, and
the arm-from-UI endpoint are thin wiring around this (lifecycle lot).
"""
from __future__ import annotations

import copy
import json
import logging
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple

from multibus.vbms.vbms import VbmsRuntime, VirtualBms
from multibus.codec.can_signal import _get, wire_name
from multibus.vbms.vbms import rows_by_can_id
from multibus.vbms.vbms_admission import (CURRENT_LIMITS, RECOVERY_DEFAULTS, LimitRamp, PackAdmission,
                                             derate, flag_bits)
from multibus.vbms.vbms_bank import SENT_AS, PackValues, aggregate_bank
from multibus.vbms.vbms_control import CONTROL_FIELDS, VbmsControl

logger = logging.getLogger(__name__)

# aggregate_bank key  →  the names the battery templates give it (same unit and sign in all of
# them). An instance without its own ``field_map`` takes, for each pack, the first name that this
# pack's driver reads: by what it is SET to read, never by what is fresh now, so one key never
# jumps between two readings (ADR-0097).
PACK_FIELDS: Dict[str, Tuple[str, ...]] = {
    "soc": ("soc",), "soh": ("soh",),
    "voltage": ("pack_voltage",), "current": ("battery_current", "current"),
    "cell_v_max": ("max_cell_voltage",), "cell_v_min": ("min_cell_voltage",),
    "temp_max": ("temp_max", "max_cell_temp"), "temp_min": ("temp_min", "min_cell_temp"),
    "capacity_total": ("total_capacity",),
    # the pack's own limits: one that says "0 A" is obeyed without anybody mapping it
    "ccl": ("maxchgcurt", "charge_current_limit"), "dcl": ("maxdiscurt", "discharge_current_limit"),
    # more than one: this "pack" is a bank
    "modules": ("module_count", "modules_online"),
    # the words of the CAN profile itself, from a source that speaks it
    "protection_flags": ("protection_flags",), "alarm_flags": ("alarm_flags",),
}
# read only where the pack has them; every other key is asked of every pack
_WHERE_GIVEN = frozenset({"ccl", "dcl", "modules", "protection_flags", "alarm_flags"})
# a pack whose own sensors fail measures nothing that can be trusted (design §4.3)
SENSOR_FAULTS = frozenset({"failure_afe", "failure_ntc", "failure_voltage_sensor", "failure_current_sensor"})


class PackMap(NamedTuple):
    """What is read from one pack: ``{pack field: bank key}``, the fields it is asked for and is
    not set to read, its sensor failures, and whether the names were found (no map of the user's)."""
    fields: Dict[str, str]
    absent: Tuple[str, ...] = ()
    faults: Tuple[str, ...] = ()
    by_name: bool = False


def pack_field_map(own: Optional[Dict[str, str]], selected: Optional[Iterable[str]]) -> PackMap:
    """One pack's map: the instance's own as written, else by name. ``selected`` None: what the
    pack reads is not known, and the first name of each key is tried."""
    have = None if selected is None else set(selected)
    faults = tuple(sorted(SENSOR_FAULTS & (have or set())))
    if own:
        return PackMap(dict(own), faults=faults)
    fields, absent = {}, []
    for key, names in PACK_FIELDS.items():
        name = next((n for n in names if n in have), None) if have is not None else names[0]
        if name is not None and (have is not None or key not in _WHERE_GIVEN):
            fields[name] = key
        elif key not in _WHERE_GIVEN:
            absent.append(names[0])
    return PackMap(fields, tuple(absent), faults, by_name=True)


def _is_set(v: Any) -> bool:
    """A failure bit as read: set, and also when it says something that is not a number."""
    try:
        return float(v) != 0
    except (TypeError, ValueError):
        return True


_FLAGS = ("protection_flags", "alarm_flags")

# what a bank that cannot be vouched for is allowed to do: nothing, on either side
_NO_FLOW = {"charge_current_limit": 0, "discharge_current_limit": 0,
            "charge_enable": 0, "discharge_enable": 0}


_LIMIT_KEYS = frozenset(key for _field, key in CURRENT_LIMITS)
# this long without one whole frame set on the bus, an inverter may have dropped its BMS
LOST_AFTER_S = 3.0


def _amps(v: Any) -> Optional[float]:
    """A pack's own current limit as a number, or None: not given, or not a usable one."""
    try:
        a = float(v)
    except (TypeError, ValueError):
        return None
    return a if math.isfinite(a) and a >= 0 else None


def _close(a: Any, b: Any, tol: float) -> bool:
    """Both present and within ``tol`` — for the inverter cross-check (what we send vs what it read)."""
    try:
        return a is not None and b is not None and abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def _bounds(raw: Any) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
    out: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    for field, pair in (raw or {}).items():
        lo, hi = (list(pair) + [None, None])[:2] if pair is not None else (None, None)
        out[field] = (lo, hi)
    return out


class VbmsGateClosed(RuntimeError):
    """Arming was refused: the live transmit gate is closed (the reason is the message)."""


def _stored(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """An instance's config as stored — without ``armed``, which is runtime state only."""
    return {k: v for k, v in cfg.items() if k != "armed"}


class VbmsInstance:
    def __init__(self, cfg: Dict[str, Any], rows: List[Any]):
        # the schema is enforced HERE too, not only by the routes: whatever brought this
        # config (the UI, an import, a restore, a hand edit read at boot), an instance that
        # fails it is never built — so it can never be armed (R2D-VBMS-2)
        from multibus.vbms.vbms_registry import structural_errors
        errs = structural_errors(cfg)
        if errs:
            raise ValueError("invalid virtual_bms instance: " + "; ".join(errs))
        self.cfg = _stored(cfg)                    # what it was built from (reconcile compares)
        self.rows = copy.deepcopy(list(rows))      # … and the profile (arm compares)
        self.id = cfg["id"]
        self.channel = cfg.get("channel", "can0")
        self.packs: List[str] = list(cfg.get("packs") or [])
        self.period_s = float(cfg.get("period_s", 1.0))
        self.own_map: Dict[str, str] = dict(cfg.get("field_map") or {})      # empty: by name, per pack
        self.manufacturer = cfg.get("manufacturer", "SHEnergy")
        self.inverter = cfg.get("inverter")        # optional: the inverter device it feeds (cross-check)
        fields = cfg.get("fields") or {}
        self.vbms = VirtualBms(rows, name=self.id,
                               send_optional=bool(fields.get("send_optional", True)))
        self.control = VbmsControl(_bounds(cfg.get("bounds")), dict(cfg.get("floor") or {}),
                                   max_age_s=float(cfg.get("command_max_age_s", 60)))
        # Can the bank be vouched for? (design §4.1, WK7-SAFE-2.) Fewer than `min_packs`
        # eligible packs is a DATA failure: both limits and enables go to 0 for `hold_s`,
        # then the executor is silent until enough packs are back. Default max(1, N-1).
        n = len(self.packs)
        mp = cfg.get("min_packs")
        self.min_packs = max(1, int(mp)) if mp is not None else max(1, n - 1)
        self.hold_s = float((cfg.get("fallback") or {}).get("hold_s", 5))
        self._fail_since: Optional[float] = None
        # which packs the bank may count on, and how fast its limits may rise (R2D-VBMS-3,
        # design §4.1/§4.6/§4.9): limits from the ADMITTED packs only, a slow return, a
        # flapping hold, and a ramp after every (re)start
        rec = {**RECOVERY_DEFAULTS, **(cfg.get("recovery") or {})}
        self.pack_limits: Dict[str, Any] = dict(cfg.get("pack_limits") or {})
        self.admission = PackAdmission(self.packs, return_after_s=rec["return_after_s"],
                                       flap_drops=rec["flap_drops"],
                                       flap_window_s=rec["flap_window_s"])
        self.ramp = LimitRamp(rec["slew_a_per_s"], max_dt_s=self.period_s + 1.0,
                              lost_after_s=max(LOST_AFTER_S, 3 * self.period_s))
        # the wire width of each alarm/protection field, so a garbage flag fails safe AND fits
        self.flag_widths: Dict[str, int] = {}
        for rs in rows_by_can_id(rows).values():
            for r in rs:
                name, bl = _get(r, "name"), _get(r, "bit_length")
                if name in _FLAGS and isinstance(bl, int) and bl > 0:
                    self.flag_widths[name] = min(self.flag_widths.get(name, bl), bl)
        # the temperatures and the current this instance puts on the wire: one a pack does not give
        # would go out as 0 °C or 0 A (its bits stay zero), a real reading to an inverter (AUD-VBMS-2)
        sent = {_get(r, "name") for rs in self.vbms._active_frames().values() for r in rs}
        self.needed = {k for k, fields in (("temp_max", {"max_cell_temp", "battery_temperature"}),
                                                 ("temp_min", {"min_cell_temp"}),
                                                 ("current", {"battery_current"}))
                             if fields & sent}            # mapped or not: the inverter reads the bits
        self.limits_owed: Dict[str, frozenset] = {}      # per pack: the limits it gave while armed
        self._lock = threading.Lock()              # the executor, telemetry and the API all observe
        self._thread: Optional[threading.Thread] = None
        self._stop: Optional[threading.Event] = None
        self.runtime: Any = None                   # the last executor (its refused / failures)
        # ALWAYS built disarmed: `armed` is runtime state, set only by an explicit arm. A
        # hand-written `armed: true` in the file must not arm anything at boot or on a reload.

    def missing_temps(self, pack: Dict[str, Any]) -> List[str]:
        """The temperatures sent to the inverter that this pack does not give."""
        return [k for k in self._missing(pack) if k != "current"]

    def _missing(self, pack: Dict[str, Any]) -> List[str]:
        return sorted(k for k in self.needed if pack.get(k) is None)

    def left_out(self, pack: PackValues) -> List[Dict[str, Any]]:
        """Why this pack may not be counted, in every reason that holds now; [] when it may."""
        out: List[Dict[str, Any]] = []
        beside = pack.by_name and len(self.packs) > 1
        # a sensor failure or a module count that stopped coming is not "none": it is not known
        gone = ([k for k in ("soc", "voltage") if pack.get(k) is None] + self._missing(pack)
                + pack.unknown_faults + (["modules"] if beside and "modules" in pack.asked and "modules" not in pack else []))
        if gone:
            out.append({"why": "not_read", "fields": gone})
        if pack.faults:
            out.append({"why": "sensor_fault", "fields": list(pack.faults)})
        # beside others only: a bank read as one source is what a one-source instance is for
        if beside and pack.get("modules", 1) > 1:
            out.append({"why": "is_a_bank", "modules": pack["modules"]})
        return out

    @property
    def armed(self) -> bool:
        return self.vbms.armed

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


class VbmsManager:
    """Owns the configured Virtual BMS instances and their executor threads."""

    def __init__(self, config: Any,
                 read_value: Callable[[str, str], Any],
                 load_profile: Callable[[str], List[Any]], *,
                 tx_factory: Optional[Callable[[str], Any]] = None,
                 gate: Optional[Callable[[], Optional[str]]] = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time,
                 state_path: Optional[Path] = None,
                 selected: Optional[Callable[[str], Optional[Iterable[str]]]] = None):
        self.read_value = read_value          # (device_id, store_field) -> value | None
        self._selected = selected or (lambda _dev: None)     # device_id -> the fields it is set to read
        self.load_profile = load_profile      # profile name -> CAN rows
        self._tx_factory = tx_factory         # channel -> CanTx (default: SocketCanTx)
        self._clock = clock
        self._wall = wall
        # where each instance's flap/hold state is kept across rebuilds and restarts
        # (R2D-VBMS-3 review): a held pack must not come back by a restart
        self._state_path = Path(state_path) if state_path is not None else None
        self._persist_lock = threading.Lock()
        # None (may transmit) or the reason it may not — read LIVE: when arming and before
        # every frame set of a running executor (WK7-SAFE-1)
        self.gate = gate
        self._frozen: Optional[str] = None    # why nothing may be armed right now (a reload)
        self._arm_lock = threading.RLock()    # arm / revoke / freeze / reconcile never interleave
        self.instances: Dict[str, VbmsInstance] = {}
        # configured but not built: {id: (its config, why)} — shown on the page, never only logged
        self.unbuilt: Dict[str, Tuple[Dict[str, Any], str]] = {}
        self.configure(config)

    @staticmethod
    def _instances_cfg(config: Any) -> List[Dict[str, Any]]:
        if isinstance(config, dict):
            return list(config.get("virtual_bms") or [])
        return list(getattr(config, "virtual_bms", None) or [])

    def configure(self, config: Any) -> None:
        for cfg in self._instances_cfg(config):
            if isinstance(cfg, dict) and cfg.get("id") in self.instances:
                logger.error("virtual_bms: the id %r is configured twice — the first one is used", cfg["id"])
                continue
            try:
                self._check(cfg)
                rows = self.load_profile(cfg["profile"])
                self.instances[cfg["id"]] = self._build(cfg, rows)
            except Exception as e:  # noqa: BLE001 — a bad instance must not stop the others
                self._refused(cfg, e)

    @staticmethod
    def _check(cfg: Any) -> None:
        """Refuse by words, before a profile is looked up or a key is missed."""
        from multibus.vbms.vbms_registry import structural_errors
        errs = structural_errors(cfg)
        if errs:
            raise ValueError("; ".join(errs))

    def _refused(self, cfg: Any, e: Exception) -> None:
        iid = cfg.get("id") if isinstance(cfg, dict) else None
        logger.error("virtual_bms instance %r failed to configure: %s", iid, e, exc_info=True)
        if isinstance(iid, str) and iid:
            self.unbuilt[iid] = (cfg, str(e) if isinstance(e, ValueError) and str(e)
                                 else f"{type(e).__name__}: {e}")

    def reconcile(self, config: Any) -> Dict[str, List[str]]:
        """Bring the running instances in line with ``config.virtual_bms`` after the config
        was reloaded or applied (WK7-LIFE-1) — until now only boot and the CRUD routes did:

        * an instance no longer configured is stopped and dropped;
        * one whose stored config changed is stopped and rebuilt **disarmed**;
        * a new one is built disarmed;
        * one whose config is identical is left exactly as it is, armed or not.

        Returns ``{removed, changed, added, kept}``. A config that cannot be built is logged
        and left out (its old instance, if any, is stopped) — never half-applied."""
        with self._arm_lock:
            return self._reconcile(config)

    def _reconcile(self, config: Any) -> Dict[str, List[str]]:
        wanted = {c.get("id"): c for c in self._instances_cfg(config) if isinstance(c, dict)}
        self.unbuilt.clear()
        out: Dict[str, List[str]] = {"removed": [], "changed": [], "added": [], "kept": []}
        for iid in [i for i in self.instances if i not in wanted]:
            self.remove(iid)
            out["removed"].append(iid)
        for iid, cfg in wanted.items():
            old = self.instances.get(iid)
            if old is not None and old.cfg == _stored(cfg):
                out["kept"].append(iid)
                continue
            try:
                self._check(cfg)
                self.add_or_replace(cfg)
                out["changed" if old is not None else "added"].append(iid)
            except Exception as e:  # noqa: BLE001 — one bad instance must not stop the others
                self._refused(cfg, e)
                if old is not None:
                    why = self.unbuilt.get(iid)
                    self.remove(iid)
                    if why is not None:
                        self.unbuilt[iid] = why          # still configured: gone, but not forgotten
                    out["removed"].append(iid)
        if out["removed"] or out["changed"] or out["added"]:
            logger.warning("virtual BMS reconciled: +%s ~%s -%s (changed and new are disarmed)",
                           out["added"], out["changed"], out["removed"])
        return out

    # ── persisted admission (flap drops + held), R2D-VBMS-3 ─────────────
    def _load_saved(self) -> Dict[str, Any]:
        if self._state_path is None:
            return {}
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            logger.error("virtual BMS: pack admission state %s unreadable (%s) — starting "
                         "without it", self._state_path, e)
            return {}
        return data if isinstance(data, dict) else {}

    def _build(self, cfg: Dict[str, Any], rows: List[Any]) -> VbmsInstance:
        inst = VbmsInstance(cfg, rows)
        now = self._clock()
        inst.admission.started = now
        inst.admission.restore(self._load_saved().get(inst.id), now, self._wall())
        return inst

    def _persist(self) -> None:
        """Write every instance's admission state (atomic: tmp + fsync + replace). Called
        only when a drop, a hold or a clear changed it; a failure is logged, never raised —
        the in-memory state still holds the pack out."""
        if self._state_path is None:
            return
        now, wall = self._clock(), self._wall()
        doc: Dict[str, Any] = {}
        for inst in list(self.instances.values()):
            with inst._lock:
                inst.admission.dirty = False
                kept = inst.admission.export(now, wall)
            if kept:
                doc[inst.id] = kept
        with self._persist_lock:
            tmp = self._state_path.with_suffix(".json.tmp")
            try:
                self._state_path.parent.mkdir(parents=True, exist_ok=True)
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(doc, f, sort_keys=True)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self._state_path)
            except OSError as e:
                logger.error("virtual BMS: could not save pack admission state (%s)", e)

    # ── live values (measured aggregation + EMS control) ──────────────────
    def map_of(self, own: Optional[Dict[str, str]], dev: str) -> PackMap:
        return pack_field_map(own, self._selected(dev))

    def _read_packs(self, inst: VbmsInstance) -> Dict[str, PackValues]:
        """``{pack device: its canonical values}`` for every configured pack, also one that gave nothing."""
        out = {}
        for dev in inst.packs:
            p = out[dev] = self._read_pack(self.map_of(inst.own_map, dev), dev)
            # while it is armed, a limit the pack gave stays owed: taking the measurement off the
            # pack must not raise the bank to what is left
            p.mapped |= inst.limits_owed.get(dev, frozenset()) if inst.armed else frozenset()
            inst.limits_owed[dev] = p.mapped
        return out

    def _read_pack(self, pm: PackMap, dev: str) -> PackValues:
        p = PackValues(asked=pm.fields.values(), mapped=_LIMIT_KEYS & set(pm.fields.values()), by_name=pm.by_name)
        p.not_read = list(pm.absent)
        limits: Dict[str, List[Optional[float]]] = {}
        for field, key in pm.fields.items():
            v = self.read_value(dev, field)
            if key in _LIMIT_KEYS:
                v = _amps(v)
                limits.setdefault(key, []).append(v)
            elif key == "modules":
                v = _amps(v)                     # a count, as a number whatever register it comes from
                if v is not None:
                    p[key] = int(v)
            elif v is not None:
                p[key] = v
            if v is None:
                p.not_read.append(field)
        # a pack's own limit: the lowest of its mapped readings, and none at all unless every
        # one of them is there and is a number — absent means 0 (``derate``), and is said. One that
        # reads 0 is a "no" whatever the others say
        p.update({k: 0.0 if 0 in vs else min(vs) for k, vs in limits.items() if 0 in vs or None not in vs})
        for f in pm.faults:
            v = self.read_value(dev, f)
            if v is None:
                p.unknown_faults.append(f)
            elif _is_set(v):
                p.faults.append(f)
        return p

    def pack_values(self, inst: VbmsInstance) -> List[Dict[str, Any]]:
        return [p for p in self._read_packs(inst).values() if p]

    def _evaluate(self, inst: VbmsInstance,
                  by_dev: Dict[str, Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]], float]:
        """One observation: advance the pack admission (§4.1), then judge the bank on the
        ADMITTED packs. Returns ``(data_state, admitted packs, now)``.

        ``ok`` (enough admitted packs — the bank is vouched for), ``hold`` (a data failure
        inside its ``hold_s``: frames still go out, with both limits and both enables at 0) or
        ``silent`` (the failure outlasted the hold: nothing is sent). The failure clock starts
        at the first failing read by ANY caller, armed or not — an instance armed on a bank it
        cannot vouch for goes straight to what the elapsed time says. A pack that dropped comes
        back only after ``return_after_s`` (R2D-VBMS-3), and the limits ramp up from 0."""
        with inst._lock:
            now = self._clock()
            fresh = [d for d, p in by_dev.items() if not inst.left_out(p)]
            admitted = inst.admission.observe(fresh, now)
            changed = inst.admission.dirty
            if len(admitted) >= inst.min_packs:
                inst._fail_since = None
                state = "ok"
            else:
                if inst._fail_since is None:
                    inst._fail_since = now
                state = "hold" if (now - inst._fail_since) < inst.hold_s else "silent"
        if changed:
            self._persist()
        return state, [by_dev[d] for d in admitted], now

    @staticmethod
    def _vetoes(by_dev: Dict[str, Dict[str, Any]], admitted: List[Dict[str, Any]]) -> Dict[str, List[str]]:
        """``{limit: [packs]}``: packs that are not counted and still say "0 A". A pack that lost another
        of its readings is not known to have left the bus, so its "no" stands (ADR-0097, amended)."""
        out = {field: [d for d, p in by_dev.items() if p.get(key) == 0 and not any(p is a for a in admitted)]
               for field, key in CURRENT_LIMITS}
        return {f: ds for f, ds in out.items() if ds}

    def _compose(self, inst: VbmsInstance, by_dev: Dict[str, Dict[str, Any]],
                 admitted: List[Dict[str, Any]], data_state: str = "ok") -> Dict[str, Any]:
        """Measured fields of the ADMITTED packs + the resolved (clamped, fresh-or-floor)
        control fields, capped to what those packs can carry + the manufacturer — the
        ``values`` the frame builder and telemetry both use. On a data failure the limits and
        enables are forced to 0: no EMS command and no configured floor may keep a bank that
        cannot be vouched for charging or discharging. Alarm/protection bits are OR-ed over
        every pack that reported them, admitted or not: an alarm is never hidden."""
        control = inst.control.resolve()
        if data_state != "ok":
            control.update(_NO_FLOW)
        else:
            derate(control, admitted, len(inst.packs), inst.pack_limits)
            control.update({f: 0 for f in self._vetoes(by_dev, admitted) if control.get(f) is not None})
        measured = aggregate_bank([{k: v for k, v in p.items() if k not in _FLAGS}
                                   for p in admitted])
        for field in _FLAGS:
            bits = [p[field] for p in by_dev.values() if field in p]
            if bits:
                width = inst.flag_widths.get(field, 16)
                acc = 0
                for b in bits:
                    acc |= flag_bits(b, width)
                measured[field] = acc
        return {**measured, **control, "manufacturer": inst.manufacturer}

    def _snapshot(self, inst: VbmsInstance) -> Tuple[str, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        """``(data_state, values, every pack's values, the admitted ones)`` for telemetry and previews — the limits
        no higher than what the executor last sent (the ramp is not advanced here)."""
        by_dev = self._read_packs(inst)
        state, admitted, _now = self._evaluate(inst, by_dev)
        vals = self._compose(inst, by_dev, admitted, state)
        if state == "ok":
            with inst._lock:
                vals = inst.ramp.view(vals)
        return state, vals, by_dev, admitted

    def values(self, inst: VbmsInstance) -> Dict[str, Any]:
        """The full ``values`` dict for this instance now (telemetry / preview)."""
        return self._snapshot(inst)[1]

    def tx_values(self, inst: VbmsInstance) -> Optional[Dict[str, Any]]:
        """What the executor sends this tick — or None for SILENCE (data failure past its
        hold). The current limits ramp up from 0 after every failure (§4.9)."""
        by_dev = self._read_packs(inst)
        state, admitted, now = self._evaluate(inst, by_dev)
        if state == "silent":
            with inst._lock:
                inst.ramp.reset()
            return None
        vals = self._compose(inst, by_dev, admitted, state)
        with inst._lock:
            if state != "ok":
                inst.ramp.reset()
                return vals
            return inst.ramp.apply(vals, now)

    def _after_cycle(self, inst: VbmsInstance, went_out: bool) -> None:
        with inst._lock:
            inst.ramp.sent() if went_out else inst.ramp.failed(self._clock())

    @staticmethod
    def _health(inst: VbmsInstance, data: str, by_dev: Dict[str, Dict[str, Any]],
                admitted: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Whether the frames go out, for the page, the API and MQTT alike (ADR-0069):
        ``transmitting`` (whole sets reach the CAN interface; whether the inverter took them is not
        known), ``last_error`` (why the last cycle sent nothing — also after the executor ended) and
        ``limits_missing`` (packs whose own mapped limit is absent: that side is held at 0) and
        ``limits_vetoed`` (packs not counted that still say 0 A: that side is 0 for the bank too) and
        ``left_out`` (packs that may not be counted, each with every reason) and ``temps_missing`` (those
        of them that do not give a temperature sent to the inverter)."""
        rt = inst.runtime
        error = getattr(rt, "revoked", None) or getattr(rt, "refused", None)
        sent_at = getattr(rt, "sent_at", None)
        ago = None if sent_at is None else round(time.monotonic() - sent_at, 1)
        missing = {field: [d for d in inst.packs
                           if any(by_dev.get(d) is a for a in admitted) and key in by_dev[d].mapped
                           and key not in by_dev[d]]
                   for field, key in CURRENT_LIMITS}
        return {"transmitting": bool(inst.running and not error and data != "silent" and ago is not None
                                     and ago <= max(LOST_AFTER_S, 3 * inst.period_s)),
                "sent_ago_s": ago, "last_error": error,
                "limits_missing": {f: ds for f, ds in missing.items() if ds},
                "limits_vetoed": VbmsManager._vetoes(by_dev, admitted),
                "left_out": {d: why for d in inst.packs for why in [inst.left_out(by_dev[d])] if why},
                "temps_missing": {d: gone for d in inst.packs if by_dev[d]
                                  for gone in [inst.missing_temps(by_dev[d])] if gone}}

    def state(self, inst: VbmsInstance) -> Dict[str, Any]:
        """A telemetry snapshot for one instance: the ``values`` it is sending (what the inverter
        obeys), whether it is armed/running, its channel, and how many source packs are
        admitted (``packs_live``) with each pack's admission state."""
        data, vals, by_dev, admitted = self._snapshot(inst)
        with inst._lock:
            admission = inst.admission.snapshot(self._clock())
        return {"values": vals, "armed": inst.armed,
                "running": inst.running, "channel": inst.channel,
                "packs_total": len(inst.packs), "packs_live": len(admitted),
                "min_packs": inst.min_packs, "data_state": data, "admission": admission,
                **self._health(inst, data, by_dev, admitted)}

    def clear_pack(self, instance_id: str, pack: str) -> bool:
        """Readmit a pack held out for flapping (design §3.4). It still serves its
        ``return_after_s`` and enters through the ramp. Returns whether it was held."""
        inst = self.instances[instance_id]
        with inst._lock:
            cleared = inst.admission.clear(pack)
        if cleared:
            self._persist()
            logger.warning("virtual BMS %s: pack %s cleared by the operator — it returns after "
                           "return_after_s", instance_id, pack)
        return cleared

    def preview(self, inst: VbmsInstance) -> Dict[str, Any]:
        """A transparency snapshot (ADR-0045 L2): each source pack's contributed canonical values
        and whether it is eligible (has SOC + voltage + the temperatures sent), plus the aggregated values the instance
        sends. Lets the operator see WHAT is aggregated and FROM WHERE before/while configured."""
        # ONE snapshot: the per-pack columns and the sent values come from the same read, so
        # the table never shows a pack value next to a sum computed a moment later
        by_dev = self._read_packs(inst)
        data, admitted, now = self._evaluate(inst, by_dev)
        sends = self._compose(inst, by_dev, admitted, data)
        with inst._lock:
            if data == "ok":
                sends = inst.ramp.view(sends)
            admission = inst.admission.snapshot(now)
        packs = []
        for dev in inst.packs:
            vals = by_dev[dev]
            packs.append({"id": dev, "values": vals,
                          "eligible": not inst.left_out(vals), "left_out": inst.left_out(vals),
                          "not_read": sorted(vals.not_read),
                          "admission": admission[dev]["state"]})
        out = {"packs": packs, "sends": sends,
               "sent_as": dict(SENT_AS),                     # pack key → the sent field it feeds
               "control": {f: sends.get(f) for f in CONTROL_FIELDS},   # what the inverter obeys
               "packs_total": len(inst.packs),
               "packs_live": len(admitted),
               "min_packs": inst.min_packs,
               "data_state": data,
               "transmitting": bool(inst.armed and inst.running and data != "silent"),
               "send_optional": inst.vbms.send_optional,
               "frames": [wire_name(c) for c in inst.vbms.can_ids()]}
        if inst.inverter:                           # cross-check: what we send vs what it received
            sent_soc, sent_v = sends.get("soc"), sends.get("pack_voltage")
            got_soc = self.read_value(inst.inverter, "bms_soc")
            got_v = self.read_value(inst.inverter, "bms_voltage")
            out["inverter_check"] = {
                "inverter": inst.inverter,
                "soc": {"sent": sent_soc, "received": got_soc,
                        "match": _close(sent_soc, got_soc, 2)},
                "voltage": {"sent": sent_v, "received": got_v,
                            "match": _close(sent_v, got_v, 1)}}
        return out

    def handle_command(self, instance_id: str, topic: str, payload: Any) -> float:
        return self.instances[instance_id].control.handle_command(topic, payload)

    def command(self, instance_id: str, field: str, payload: Any) -> float:
        """Apply one EMS command to a control field (clamped to the safe envelope). Mutates only
        the control plane; it transmits nothing — an armed executor picks the value up on its next
        cycle, a disarmed one simply stores it. Raises KeyError for an unknown instance, ValueError
        for an uncontrollable field."""
        return self.instances[instance_id].control.command(field, payload)

    def command_topics(self, topic_pattern: str = "mbg/devices/{device}") -> Dict[str, Tuple[str, str]]:
        """``{topic: (instance_id, field)}`` for every control field of every instance — the
        ``<base>/cmd/<field>`` set an EMS drives, where ``<base>`` comes from the configured device
        topic pattern (no hardcoding: the pattern is config-owned)."""
        out: Dict[str, Tuple[str, str]] = {}
        for inst in self.instances.values():
            base = topic_pattern.format(device=inst.id)
            for field in CONTROL_FIELDS:
                out[f"{base}/cmd/{field}"] = (inst.id, field)
        return out

    # ── executor threads (armed only) ────────────────────────────────────
    def _new_tx(self, channel: str) -> Any:
        if self._tx_factory is not None:
            return self._tx_factory(channel)
        from multibus.transports.can.can_tx import SocketCanTx
        return SocketCanTx(channel)

    def start_instance(self, inst: VbmsInstance) -> bool:
        """Run the executor loop for an armed instance. No-op if disarmed or already running."""
        if not inst.armed or inst.running:
            return False
        inst._stop = threading.Event()
        with inst._lock:
            inst.ramp.reset()                      # a (re)arm enters through the ramp (§4.9)
        rt = VbmsRuntime(inst.vbms, self._new_tx(inst.channel),
                         lambda inst=inst: self.tx_values(inst), period_s=inst.period_s,
                         gate=lambda: self.gate() if self.gate is not None else None,
                         on_failed=lambda inst=inst: self._after_cycle(inst, False),
                         on_sent=lambda inst=inst: self._after_cycle(inst, True))
        inst.runtime = rt

        def _run(stop=inst._stop, rt=rt, inst=inst):
            try:
                rt.run(stop)
            except BaseException as e:  # noqa: BLE001 — never an unhandled trace in the thread
                # the loop CRASHED (its own per-cycle handling did not hold): the instance
                # is not transmitting and will not start again by itself — say so (disarmed)
                # instead of "armed" for ever. A transmitter that would not OPEN is not this
                # case: run() returns, the instance stays armed-but-not-running (the UI's
                # "Armed · not transmitting", with the cause in last_error) — the operator's
                # cue to take the port out of listen-only.
                logger.exception("virtual BMS %s executor crashed — disarmed", inst.id)
                rt.refused = f"the executor crashed: {type(e).__name__}: {e}"
                if inst.vbms.armed:
                    inst.vbms.disarm()
        inst._thread = threading.Thread(target=_run,
                                        name=f"vbms-{inst.id}", daemon=True)
        inst._thread.start()
        logger.warning("virtual BMS %s executor started on %s", inst.id, inst.channel)
        return True

    def stop_instance(self, inst: VbmsInstance) -> None:
        if inst._stop is not None:
            inst._stop.set()
        if inst._thread is not None:
            inst._thread.join(timeout=inst.period_s + 2)
        inst._thread = inst._stop = None
        with inst._lock:
            inst.ramp.reset()

    # ── live reconfigure (UI CRUD, ADR-0045) ─────────────────────────────
    def add_or_replace(self, cfg: Dict[str, Any]) -> VbmsInstance:
        """Add one instance from its config dict, or replace an existing one — built **disarmed**.
        An existing instance is stopped first. The profile rows are resolved through load_profile."""
        iid = cfg["id"]
        old = self.instances.get(iid)
        if old is not None:
            self.stop_instance(old)
        self.instances[iid] = self._build(cfg, self.load_profile(cfg["profile"]))
        self.unbuilt.pop(iid, None)
        return self.instances[iid]

    def remove(self, instance_id: str) -> bool:
        """Stop and drop one instance. Returns whether it existed."""
        inst = self.instances.pop(instance_id, None)
        self.unbuilt.pop(instance_id, None)
        if inst is not None:
            self.stop_instance(inst)
        return inst is not None

    def arm(self, instance_id: str) -> None:
        """Arm and start one instance. Refused (``VbmsGateClosed``) while the live gate is
        closed — the same gate the running loop obeys."""
        with self._arm_lock:
            inst = self.instances[instance_id]
            reason = self._frozen or (self.gate() if self.gate is not None else None)
            if reason:
                raise VbmsGateClosed(reason)
            inst = self._with_saved_profile(inst)
            inst.vbms.arm()
            self.start_instance(inst)

    def _with_saved_profile(self, inst: VbmsInstance) -> VbmsInstance:
        """The instance about to be armed, on its profile as it is SAVED: one edited since the
        instance was built is read again (built disarmed, like any edit) — it would have sent the
        frames of the old one (R2D-LIFE-1). A profile that is gone or no longer builds is not
        armed. An instance that already transmits is never touched."""
        if inst.armed or inst.running:
            return inst
        try:
            if list(self.load_profile(inst.cfg["profile"])) == inst.rows:
                return inst
            return self.add_or_replace(inst.cfg)
        except Exception as e:  # noqa: BLE001 — whatever is wrong with it, it does not transmit
            raise VbmsGateClosed(f"its profile {inst.cfg.get('profile')!r} cannot be used as saved: {e}") from e

    def freeze(self, reason: str) -> List[str]:
        """Disarm everything AND refuse every arm until ``thaw()`` — for the whole of a config
        import/restore. A revoke alone leaves a window: an arm that lands while the reload is
        still running would survive it (R2D-LIFE-1)."""
        with self._arm_lock:
            self._frozen = reason
            return self.revoke(reason)

    def thaw(self) -> None:
        with self._arm_lock:
            self._frozen = None

    def revoke(self, reason: str) -> List[str]:
        """Disarm and stop EVERY armed instance, now — the synchronous half of the live gate,
        called the moment the gateway turns standby or the master write switch goes off (the
        loop's own check at each frame set is the backstop for every other path). Returns the
        ids it disarmed; they stay disarmed until an explicit re-arm."""
        out = []
        with self._arm_lock:
            for inst in list(self.instances.values()):
                if inst.armed or inst.running:
                    inst.vbms.disarm()
                    self.stop_instance(inst)
                    out.append(inst.id)
        if out:
            logger.warning("virtual BMS: %s disarmed — %s", ", ".join(out), reason)
        return out

    def disarm(self, instance_id: str) -> None:
        inst = self.instances[instance_id]
        inst.vbms.disarm()
        self.stop_instance(inst)      # loop stops → tx closes → inverter sees safe BMS-loss

    def start_all(self) -> None:
        for inst in self.instances.values():
            self.start_instance(inst)

    def stop_all(self) -> None:
        for inst in self.instances.values():
            self.stop_instance(inst)

    def status(self) -> Dict[str, Any]:
        out = {}
        for i in self.instances.values():
            # the state only: status must answer even when a pack value would not aggregate
            by_dev = self._read_packs(i)
            data, admitted, _now = self._evaluate(i, by_dev)
            with i._lock:
                admission = i.admission.snapshot(self._clock())
            out[i.id] = {"armed": i.armed, "running": i.running, "channel": i.channel,
                         "packs": i.packs, "packs_live": len(admitted), "admission": admission,
                         "min_packs": i.min_packs, "data_state": data,
                         **self._health(i, data, by_dev, admitted)}
        for iid, (cfg, why) in list(self.unbuilt.items()):
            if iid in out:                      # never in place of one that lives
                continue
            packs = cfg.get("packs")
            out[iid] = {"armed": False, "running": False, "channel": cfg.get("channel"),
                        "packs": [p for p in packs if isinstance(p, str)] if isinstance(packs, list) else [],
                        "packs_live": 0, "admission": {}, "min_packs": None, "data_state": "silent",
                        "transmitting": False, "sent_ago_s": None, "last_error": None,
                        "limits_missing": {}, "limits_vetoed": {}, "temps_missing": {}, "left_out": {}, "not_built": why}
        return out
