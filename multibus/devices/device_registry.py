# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Device registry — owns the (DeviceConfig, client) pairs + per-device stores.

Extracted from ``create_api()`` where these lived as a bare ``device_list``
list, a ``device_values`` dict and a ``_devices_lock``, mutated inline by the
device CRUD routes. The registry gives that state a name and atomic methods;
behavior is byte-identical (golden tests pin the store aliasing and routing).

Concurrency model (same as before the extraction): mutating methods take the
internal lock — device CRUD runs in FastAPI's threadpool, so two concurrent
admin calls must not interleave a find-index with a pop/replace. Read paths
are lock-free snapshots (list/dict iteration is safe under the GIL; worst case
a snapshot misses an in-flight change, exactly like the old code).

Store semantics (the invisible-migration contract):
* the PRIMARY device's store IS the legacy ``current_values`` dict — the same
  object, registered as an alias, so the UI/vmeters/api keep reading it;
* ``store_for(primary_id)`` answers even when the primary was never registered
  (legacy single-device mode constructs no device pairs).

Applied wire (ADR-0042): ``applied_wire[id]`` is the wire-identity the RUNNING client of a
device was built with. The registry keeps it because it is the one place every client is
paired with a config: a pair given a client records the config's wire, a pair that loses its
client (or is removed) forgets it, and a swap that KEEPS the client leaves it alone — that
gap between the kept wire and the live config is the retarget the write heads refuse.
"""
from __future__ import annotations

import contextlib
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

_KEEP = object()          # sentinel: replace() keeps the running client


def _maps(dev) -> tuple:
    # the writer's map by itself: two sources that exchange their templates keep the same list (WRITE-SRC-2)
    from multibus.core.config.models import writing_template
    return (dev.template or '', writing_template(dev), tuple(sorted(str(getattr(s, 'template', '') or '') for s in (dev.sources or []))))


def lease_ends(old, new) -> bool:
    """Whether going from ``old`` to ``new`` (None: removed) leaves the device's
    leases without their revert: it stops, answers on another wire (the revert
    would write to other hardware) or is read by another map (whose registers and
    commands are not the ones the lease was taken on)."""
    from multibus.core.config.models import device_wire_identity
    return (new is None or (old.enabled and not new.enabled)
            or device_wire_identity(old) != device_wire_identity(new) or _maps(old) != _maps(new))


class DeviceRegistry:
    def __init__(self, primary_id: str, primary_store: Dict[int, Dict]):
        self._primary_id = primary_id
        self._primary_store = primary_store
        self._pairs: List[Tuple[Any, Any]] = []      # (DeviceConfig, client|None)
        self.values: Dict[str, Dict[int, Dict]] = {} # device_id -> live store
        self.applied_wire: Dict[str, tuple] = {}     # device_id -> wire its client was built with
        self.state_since: Dict[str, tuple] = {}      # device_id -> (its last state, monotonic since)
        self.lock = threading.Lock()
        # devices being removed or moved to another wire: the write heads refuse
        # everything but a return to safe (ADR-0062 D4)
        self.closing: Set[str] = set()
        self._writing: Dict[str, int] = {}           # device_id -> writes running now

    @contextlib.contextmanager
    def writing(self, device_id: str):
        """Held by a write head from its first check to the lease it arms;
        yields False (write nothing) for a device in ``closing``."""
        with self.lock:
            open_ = device_id not in self.closing
            if open_:
                self._writing[device_id] = self._writing.get(device_id, 0) + 1
        try:
            yield open_
        finally:
            if open_:
                with self.lock:
                    n = self._writing.get(device_id, 1) - 1
                    if n > 0:
                        self._writing[device_id] = n
                    else:
                        self._writing.pop(device_id, None)

    def is_closing(self, device_id: str) -> bool:
        with self.lock:
            return device_id in self.closing

    def still_as(self, dev_cfg) -> bool:
        """Whether this device is still the one ``dev_cfg`` describes: a write that
        ran while its device was removed, switched off, moved or given another map
        arms no dead-man and no refresh (ADR-0062 D8)."""
        _i, cur, _c = self.find(dev_cfg.id)
        return cur is not None and (cur is dev_cfg or not lease_ends(dev_cfg, cur))

    def writes_ended(self, device_ids, timeout: float) -> bool:
        """Wait for the writes that run on these devices; False past ``timeout``."""
        end = time.monotonic() + max(0.0, timeout)
        while True:
            with self.lock:
                if not any(d in self._writing for d in device_ids):
                    return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)

    def client_rebuilt(self, dev_cfg) -> None:
        """A client that was reconnected IN PLACE onto ``dev_cfg``'s wire (the primary's
        ``update_config`` + ``reconnect``): same client object, new applied wire."""
        with self.lock:
            self._note_client(dev_cfg, True)

    def _note_client(self, dev_cfg, client) -> None:
        """Record (or forget) the wire ``client`` was built with for ``dev_cfg`` (ADR-0042)."""
        if client is None:
            self.applied_wire.pop(dev_cfg.id, None)
        else:
            from multibus.core.config.models import device_wire_identity
            self.applied_wire[dev_cfg.id] = device_wire_identity(dev_cfg)

    # ── construction / seeding ─────────────────────────────────────────────
    def register(self, dev_cfg, client) -> None:
        """Boot-time add (no lock: create_api runs single-threaded)."""
        self._pairs.append((dev_cfg, client))
        self.values[dev_cfg.id] = (self._primary_store if dev_cfg.primary else {})
        self._note_client(dev_cfg, client)

    # ── reads (lock-free snapshots) ────────────────────────────────────────
    def __iter__(self) -> Iterator[Tuple[Any, Any]]:
        return iter(list(self._pairs))

    def __len__(self) -> int:
        return len(self._pairs)

    def __bool__(self) -> bool:
        return bool(self._pairs)

    def pairs(self) -> List[Tuple[Any, Any]]:
        return list(self._pairs)

    def find(self, device_id: str):
        """(index, cfg, client) for a device id, or (None, None, None)."""
        for i, (cfg_d, client) in enumerate(list(self._pairs)):
            if cfg_d.id == device_id:
                return i, cfg_d, client
        return None, None, None

    def has(self, device_id: str) -> bool:
        return any(cfg_d.id == device_id for cfg_d, _ in list(self._pairs))

    def store_for(self, device_id: str) -> Optional[Dict[int, Dict]]:
        """A device's live value store, or None if unknown. The primary answers
        even in legacy mode (no registered pairs) — its store is the alias."""
        if device_id == self._primary_id:
            return self._primary_store
        return self.values.get(device_id)

    def ensure_store(self, device_id: str) -> Dict[int, Dict]:
        """setdefault semantics — used by the poller-callback factory so a
        device created at runtime gets a store even before/without register()."""
        if device_id == self._primary_id:
            return self._primary_store
        return self.values.setdefault(device_id, {})

    # ── atomic mutations ───────────────────────────────────────────────────
    def add(self, dev_cfg, client) -> None:
        with self.lock:
            self._pairs.append((dev_cfg, client))
            self.values.setdefault(dev_cfg.id,
                                   self._primary_store if dev_cfg.primary else {})
            self._note_client(dev_cfg, client)

    def replace(self, device_id: str, new_cfg, client=_KEEP,
                add_if_missing: bool = False) -> None:
        """Swap a device's config (and optionally its client) by id.

        ``client`` omitted → the running client is kept (config-only edits:
        http-output / rest-push toggles). Missing id: appended when
        ``add_if_missing`` (device-update race with a concurrent delete),
        silently ignored otherwise — both exactly the pre-registry behavior.
        """
        with self.lock:
            for i, (cfg_d, c) in enumerate(self._pairs):
                if cfg_d.id == device_id:
                    self._pairs[i] = (new_cfg, c if client is _KEEP else client)
                    # a kept client still writes its old wire — and a caller that hands back
                    # the SAME client object has kept it, whatever it meant (R2D-AW-1: a
                    # config-only edit passing `client=<the running one>` used to re-record
                    # the wire and erase a pending retarget). Only a DIFFERENT client is a
                    # rebuild; an in-place reconnect says so with client_rebuilt().
                    if client is not _KEEP and client is not c:
                        self._note_client(new_cfg, client)
                    return
            if add_if_missing:
                client = None if client is _KEEP else client
                self._pairs.append((new_cfg, client))
                self.values.setdefault(new_cfg.id,
                                       self._primary_store if new_cfg.primary else {})
                self._note_client(new_cfg, client)

    def remove(self, device_id: str) -> None:
        """Drop a device's pair AND its value store (one atomic step)."""
        with self.lock:
            for i, (cfg_d, _c) in enumerate(self._pairs):
                if cfg_d.id == device_id:
                    self._pairs.pop(i)
                    break
            self.values.pop(device_id, None)
            self.applied_wire.pop(device_id, None)
            self.state_since.pop(device_id, None)

    def resync(self, device_cfgs, primary_client) -> None:
        """Re-sync every pair against freshly rebuilt DeviceConfigs (a primary
        edit reruns config._build_devices(), which rebuilds EVERY DeviceConfig):
        clients are matched by id so pollers and config.get_device() never
        diverge on derived fields. One atomic step, like the old
        ``device_list[:] = ...`` under the lock. Value stores are untouched —
        ids don't change on a resync."""
        with self.lock:
            clients = {cfg_d.id: c for cfg_d, c in self._pairs}
            self._pairs[:] = [
                (dev, primary_client if dev.primary else clients.get(dev.id))
                for dev in device_cfgs]
            # a device dropped from the pairs has no client here any more; a KEPT client's
            # record stays as built (ADR-0042 — a retarget must keep reading as one)
            kept = {cfg_d.id for cfg_d, c in self._pairs if c is not None}
            for gone in [i for i in self.applied_wire if i not in kept]:
                del self.applied_wire[gone]


def client_is_live(client) -> bool:
    """THE liveness verdict for a southbound client — one definition, used by
    the alert harvester, the MQTT availability/runtime leaves and the endpoint
    unit census, so the product never contradicts itself.

    A device is alive when its acquisition pipeline is PRODUCING, not when a
    socket happens to be open. ``client.connected`` is a transport flag that
    survives a vanished endpoint (it clears only on an explicit disconnect or
    the wedge backstop's forced reopen), so a datalogger that went dark
    overnight kept reporting "online" to Home Assistant, to MQTT and to the
    alert log while its data froze. ``data_health()`` already owns the
    freshness verdict (``ok`` / ``degraded`` / ``down``) and every client type
    implements it; ``degraded`` still counts as alive — it means slow or
    partially stale, not gone.

    One exception runs the other way: ``data_health()`` also answers ``ok``
    when NOTHING has been polled yet (a cold start, or a client whose pollers
    never started because the endpoint refused the first connection). It cannot
    tell that apart from healthy, so a client that has never produced a reading
    defers to the transport flag — otherwise an endpoint of unreachable units
    reports three green units underneath an ``offline`` endpoint.

    Falls back to the transport flag if a client cannot answer, and never
    raises: a health probe must not be able to kill its caller.
    """
    if client is None:
        return False
    try:
        health = client.data_health()
    except Exception:  # noqa: BLE001 — liveness must never break the caller
        return bool(getattr(client, 'connected', False))
    # ``stale`` is a listen-only client (an RTU tap, Seplos listen, CAN) that
    # hears nothing — never heard its unit, or went quiet. Its transport flag
    # only says "port open", so it is not live either (A2-03, ADR-0060): the
    # device-down alert, MQTT availability and the endpoint census follow.
    if health.get('status') in ('down', 'idle', 'stale'):
        return False
    if health.get('last_success_ts') is None:
        return bool(getattr(client, 'connected', False))
    return True


def client_health(client) -> str:
    """``client``'s acquisition-health word (``ok`` / ``degraded`` / ``down``),
    or ``idle`` when there is no client to ask — or when the client has
    nothing selected to read, which its own ``data_health()`` reports.

    A device that is not connected can never read ``ok``: the status dot must
    not contradict the connection text, and ``data_health()`` answers ``ok`` on
    a cold start. The device list has always applied this rule; sharing it here
    keeps the endpoint page from disagreeing with it."""
    return client_verdict(client)[0]


def health_verdict(hv: Optional[dict], connected) -> Tuple[str, Optional[str]]:
    """``(word, cause)`` from one ``data_health()`` answer (ADR-0054).

    The word is the client's, gated on the connection (an ``ok`` that is not
    connected reads ``degraded``). ``cause`` says why a ``degraded`` is
    degraded, so the operator can tell three different things apart:

    - ``reconnecting`` — the transport is not connected (a Modbus/MQTT
      session, or an HTTP fetch that failed and is retried);
    - ``partial`` — some of it still delivers and some does not: one source
      of a multi-source unit (or one meter of a meter-only device) is down or
      stale, or some — not all — of a client's poll groups stopped;
    - ``slow`` — otherwise: the last success is late (past half the staleness
      threshold) but within it.

    ``sources`` values are words (``multi_source``, ``meter_only``); a dict
    ``{status: …}`` is read too. A multi-source unit's answer is its best
    source's, so when every source is degraded the best one's own fields
    decide. An ``ok`` of a device that has given no reading yet (a start: alarms
    wait, ADR-0054) has the cause ``waiting``, so that no page says it is being
    read. Any other word has no cause (``None``)."""
    hv = hv or {}
    word = str(hv.get('status') or 'idle')
    if word == 'ok' and not connected:
        word = 'degraded'
    if word == 'ok' and hv.get('staleness_age_s', 0) is None:
        return word, 'waiting'
    if word != 'degraded':
        return word, None
    if not connected:
        return word, 'reconnecting'

    def _w(v):
        return str((v.get('status') if isinstance(v, dict) else v) or 'idle')
    words = [w for w in (_w(v) for v in (hv.get('sources') or {}).values()) if w not in ('idle', 'asleep')]
    # a source lost, or one fine beside one that is not (a Modbus side
    # reconnecting while HTTP still delivers): only part of it is collected
    if any(w in ('down', 'stale') for w in words) or ('ok' in words and any(w != 'ok' for w in words)):
        return word, 'partial'
    stale = hv.get('stale_groups') or []
    running = hv.get('groups_running')
    if stale and (running is None or len(stale) < running):
        return word, 'partial'
    return word, 'slow'


def client_verdict(client) -> Tuple[str, Optional[str], dict]:
    """``(word, cause, data_health answer)`` for ``client``, asking it once.
    No client: ``idle``. A client that cannot answer is judged by its
    transport flag (``ok`` / ``idle``) — never raises."""
    if client is None:
        return 'idle', None, {}
    connected = bool(getattr(client, 'connected', False))
    try:
        hv = client.data_health() or {}
    except Exception:  # noqa: BLE001
        return ('ok' if connected else 'idle'), None, {}
    word, cause = health_verdict(hv, connected)
    return word, cause, hv


def purge_deselected(store: dict, registers) -> int:
    """Drop live-store entries whose ADDRESS is no longer in the selected set
    (audit 2026-08-14 M2). A template re-select that moves a register to a new
    address while keeping its canonical name left the OLD entry frozen in the
    store; name-based lookup (vmeter sources) binds the first match in
    insertion order, so rows read the ghost's frozen timestamp and fail-stop
    the whole meter until a process restart. Synthetic calc addresses have
    their own purge in CalcEngine.load() and are left alone here. Returns the
    number of entries dropped."""
    from .calc_engine import CALC_ADDR_BASE
    from multibus.core.config import store_key
    keep = {store_key(r.address, getattr(r, 'register_type', '') or 'holding') for r in (registers or [])}
    stale = [a for a in list(store)
             if isinstance(a, int) and a < CALC_ADDR_BASE and a not in keep]
    for a in stale:
        store.pop(a, None)
    return len(stale)
