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
"""Write-lease manager — a dead-man switch for Modbus writes.

A *leased* write carries a TTL. If it is not renewed before the TTL expires, the
register is automatically reverted to a declared safe value. This protects the
endpoint from a controller that crashes or hangs while holding a device at a
dangerous setpoint (e.g. an export limit stuck high while the battery fills).

The manager is transport-agnostic: it stores a zero-arg ``revert`` callable per
lease and invokes it once on expiry. The API layer builds that callable so it
resolves the *current* device client at revert time (surviving device restarts).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import weakref
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_Key = Tuple[str, str, int]   # (device_id, register_type, address)

# the shutdown revert's budget, for the thread running it (RC-5): a revert
# that waits for a bus asks how long it may (None: no deadline, the sweeper)
_budget = threading.local()


def revert_budget_s() -> Optional[float]:
    """Seconds left of the clean-shutdown revert budget on this thread, or
    None outside a shutdown revert. A revert that waits for a bus lock waits
    at most this long and raises past it: the lease stays on disk for boot
    recovery."""
    deadline = getattr(_budget, 'deadline', None)
    return None if deadline is None else max(0.0, deadline - time.monotonic())


class LeaseNotKept(RuntimeError):
    """The dead-man of a write cannot be put on disk: the write must not go out."""


class WriteLeaseManager:
    JOIN_S = 2.0          # how long one sweep waits for the reverts it fired
    # every manager made in this process: a test harness stops the sweepers
    # of apps it no longer uses, whose leases would otherwise fire minutes
    # later into the next tests (tests/conftest.py)
    _instances: "weakref.WeakSet[WriteLeaseManager]" = weakref.WeakSet()
    ALERT_AFTER_S = 60.0  # a revert failing (or stuck in its lane) this long since expiry alerts (A9-05)
    WARN_EVERY_S = 300.0  # and says so in the log this often meanwhile
    RETRY_MAX_S = 300.0   # a device that answers with another value is asked again after 3, 6, 12… s, up to this

    def __init__(self, tick_s: float = 1.0, persist_path=None):
        self._leases: Dict[_Key, dict] = {}
        # beside them, the ones of writes that run now (``arm(provisional=True)``): on disk and listed,
        # while the lease that stands on the key goes on as if nothing was asked (QA-H3)
        self._ahead: Dict[_Key, dict] = {}
        self._on_disk: Optional[List[dict]] = None     # the records the file holds, once known
        self._unsaved = ''                # why the last save failed; the sweep tries again
        # the records an earlier run left, until each is armed again or dropped: a second power cut in the
        # middle of the recovery, or one that cannot be read, must not lose them (LEASE-DISK-3)
        self._left: Dict[_Key, dict] = {}
        self._failing: set = set()        # keys whose revert failed at least once (F-59)
        self._inflight: set = set()       # keys whose revert runs now (the sweep does not join)
        # the spell of an expired lease not yet reverted (ADR-0059, A9-05):
        # key → {start, attempts, reason, alerted, warned}
        self._spell: Dict[_Key, dict] = {}
        # the composition root wires these to the alert pipeline; called
        # outside the lock with device/register_type/address/attempts/for_s/reason
        self.on_failing: Optional[Callable[..., None]] = None
        self.on_recovered: Optional[Callable[..., None]] = None
        # …and this one to the quick actions: (device, run, how) once a run's lease is over, however
        # it ended ('ended' | 'taken'), or its command is through ('sent'). Called outside the lock
        self.on_run_over: Optional[Callable[[str, str, str], None]] = None
        self._lock = threading.Lock()
        self._tick = tick_s
        self._gen = 0                 # monotonic generation; bumps on every arm()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        # Declarative leases are mirrored here so a process crash doesn't strand a
        # dangerous setpoint with no revert. Only the *set* of active leases is
        # persisted (device/addr/safe-value), never the callable — on boot the API
        # rebuilds the revert and fires the dead-man immediately.
        self._persist_path: Optional[Path] = Path(persist_path) if persist_path else None
        WriteLeaseManager._instances.add(self)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="write-lease", daemon=True)
        self._thread.start()

    def stop(self, revert_now: bool = True, timeout_s: float = 10.0) -> None:
        """Stop the sweeper. With ``revert_now`` (the clean-shutdown default)
        every live lease is reverted first, best effort within ``timeout_s``:
        a controller that will not survive the restart must not leave its
        limit on the device until boot recovery gets to it (F-28, 3.83.0).
        A revert that fails stays on disk, so boot recovery still fires."""
        self._stop.set()
        if not revert_now:
            return
        self._settle(lambda _k, _v: True, time.monotonic() + max(0.0, timeout_s), "at shutdown")
        with self._lock:
            left = len(self._leases.keys() | self._ahead.keys())
        if left:
            logger.warning("write-lease: %d lease(s) not returned to safe at shutdown, left for boot recovery", left)

    def release(self, device_ids, timeout_s: float = 10.0) -> List[dict]:
        """Return these devices to safe NOW, before they go away (ADR-0062):
        every live lease of theirs is reverted, within ``timeout_s`` in all.
        Answers the leases NOT confirmed (as ``leases_of`` lists them): they
        stay, expired, and the dead-man goes on trying. The caller keeps new
        writes off the devices meanwhile (DeviceRegistry.closing)."""
        ids = set(device_ids)
        self._settle(lambda k, _v: k[0] in ids, time.monotonic() + max(0.0, timeout_s), "before its device goes away")
        return self.leases_of(ids)

    def runs(self, prefix: str) -> List[dict]:
        """The live leases taken by a run whose id starts with ``prefix`` (a quick action's); one whose
        write is not over yet says ``provisional``."""
        now = time.monotonic()
        with self._lock:
            return [self._row(k, v, now) for part in (self._leases, self._ahead)
                    for k, v in sorted(part.items(), key=lambda kv: kv[0]) if self._run_of(v).startswith(prefix)]

    @staticmethod
    def _run_of(lease: dict) -> str:
        return str((lease.get('meta') or {}).get('run') or '')

    def _over_locked(self, key: _Key, lease: Optional[dict], how: str, by: str = '') -> List[tuple]:
        """The runs that end with this lease: its own, and the one of a lease that ran out while this
        one's write was still running (``_sweep``). A renewal by the same action (``by``) ends nothing."""
        owner = by.rpartition(':')[0]
        out = [(run, h) for run, h in ((self._run_of(lease or {}), how),
                                       (self._run_of((lease or {}).get('over') or {}), 'taken')) if run]
        seen: Dict[str, tuple] = {}
        for run, h in out:
            if run.rpartition(':')[0] != owner:
                seen.setdefault(run.rpartition(':')[0], (key[0], run, h))
        return list(seen.values())

    def tell_runs(self, over: List[tuple]) -> None:
        for device, run, how in over if self.on_run_over is not None else ():
            try:
                self.on_run_over(device, run, how)
            except Exception:  # noqa: BLE001 — the dead-man never fails on its messenger
                logger.warning("write-lease: the end of %s on %s was not told", run, device, exc_info=True)

    def end_runs(self, prefix: str, timeout_s: float = 10.0) -> List[dict]:
        """End these runs' leases now: the reverts they would have had at their expiry, on the same
        path; one whose write still runs is waited for. Answers the ones NOT confirmed; the dead-man
        goes on trying those."""
        self._settle(lambda _k, v: self._run_of(v).startswith(prefix), time.monotonic() + max(0.0, timeout_s),
                     "at a person's request")
        return self.runs(prefix)

    def leases_of(self, device_ids) -> List[dict]:
        """The live leases of these devices, with the safe value each holds."""
        ids, now = set(device_ids), time.monotonic()
        with self._lock:
            return [self._row(k, v, now) for k, v in sorted(self._listed_locked().items(), key=lambda kv: kv[0])
                    if k[0] in ids]

    def _listed_locked(self) -> Dict[_Key, dict]:
        """One lease for each key: the one that stands, else the one of the write that runs."""
        return {**self._ahead, **self._leases}

    def _row(self, k: _Key, v: dict, now: float) -> dict:
        meta = v.get('meta') or {}
        return {'device': k[0], 'register_type': k[1], 'address': k[2], 'safe_value': meta.get('safe_value'),
                'command': meta.get('command'), **({'run': meta['run']} if self._run_of(v) else {}),
                'remaining_s': round(max(0.0, v['expiry'] - now), 1),
                **({'provisional': True} if self._ahead.get(k) is v else {}),
                **({'reason': v['why']} if v.get('why') else {})}

    def _settle(self, wanted: Callable[[_Key, dict], bool], deadline: float, when: str) -> None:
        """Expire the wanted leases and run their reverts, each in its own
        thread: one dead device never spends the others' time. A revert the
        sweeper already runs is waited for, then tried here if it failed: the
        key is taken (``_inflight``) and expired in one step under the lock, so
        the sweeper can neither fire it again nor move its expiry meanwhile —
        ``is_current()`` then only says no for a renewal, which wins."""
        tried: set = set()
        threads: List[threading.Thread] = []
        while time.monotonic() < deadline:
            busy, todo = False, []
            with self._lock:
                now = time.monotonic()
                # a write that still runs decides what there is to return: waited for
                busy = any(wanted(k, v) for k, v in self._ahead.items())
                for k, v in self._leases.items():
                    if k in tried or not wanted(k, v):
                        continue
                    if k in self._inflight or k in self._ahead:
                        busy = True
                        continue
                    v['expiry'] = min(v['expiry'], now)
                    self._inflight.add(k)
                    tried.add(k)
                    todo.append((k, v['gen'], v['revert']))
            for k, gen, revert in todo:
                t = threading.Thread(target=self._settle_one, args=(k, gen, revert, deadline, when),
                                     name=f"lease-return-{k[0]}", daemon=True)
                t.start()
                threads.append(t)
            if not busy:
                break
            time.sleep(0.01)
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))

    def _settle_one(self, key: _Key, gen: int, revert: Callable, deadline: float, when: str) -> None:
        _budget.deadline = deadline                  # this thread's: a wait for a bus ends with it
        skipped: List[bool] = []

        def is_current() -> bool:
            ok = self._is_current(key, gen)
            if not ok:
                skipped.append(True)
            return ok
        why, ended, said, over = '', None, None, []
        try:
            said = revert(is_current)
            if said == 'mismatch':
                why = "the device answered with another value than the safe one"
        except Exception as e:  # noqa: BLE001
            why = str(e) or type(e).__name__
        finally:
            with self._lock:
                self._inflight.discard(key)
                cur = self._leases.get(key)
                mine = cur is not None and cur['gen'] == gen
                done = mine and not why and not skipped
                if done:
                    over = self._over_locked(key, self._leases.pop(key), 'taken' if said == 'held' else 'ended')
                    self._failing.discard(key)
                    ended = self._end_spell_locked(key)
                    self._persist_locked()
                elif mine:
                    cur['why'] = why or "nothing was written"
                    cur['expiry'] = time.monotonic() + max(1.0, self._tick * 3)      # the sweeper tries again
        self._tell_recovered(ended)
        self.tell_runs(over)
        if done:
            logger.warning("WRITE-LEASE reverted %s device=%s %s addr=%s", when, *key)
        elif why:
            logger.error("WRITE-LEASE revert %s failed (the lease is kept) device=%s %s addr=%s: %s", when, *key, why)
        else:
            logger.warning("WRITE-LEASE superseded during the revert %s device=%s %s addr=%s (kept)", when, *key)

    def arm(self, device_id: str, register_type: str, address: int,
            lease_ms: int, revert: Callable[[Callable[[], bool]], None],
            meta: Optional[dict] = None, fire_now: bool = False, provisional: bool = False) -> tuple:
        """Set or renew a lease.

        ``revert`` is invoked once if the lease expires. It receives an
        ``is_current()`` predicate and MUST call it immediately before issuing
        its (blocking) safe-write; if it returns False the lease was renewed or
        cleared and the write must be skipped. ``revert`` MUST raise on a failed
        safe-write so the dead-man can retry.

        ``meta`` is the declarative record (device/type/addr/data_type/scale/
        safe_value/lease_ms) mirrored to disk so the lease survives a crash.
        ``fire_now`` (boot recovery) marks the lease already-expired so the next
        sweep reverts to safe immediately — a crash means the renewer is gone.

        ``provisional``: armed before the write it is for, so that a process that dies between the
        two still finds it on disk. It stands BESIDE the lease of the key, which keeps its time, its
        retries and its failing spell until the write is known to have gone out: then the arm that
        follows takes the place of both. The answer is what ``withdraw`` takes when nothing was sent.
        It raises ``LeaseNotKept`` when the disk does not take it: the write must not go out then.
        """
        key: _Key = (device_id, register_type, int(address))
        with self._lock:
            self._gen += 1
            lease = {
                'expiry': time.monotonic() + (0.0 if fire_now else lease_ms / 1000.0),
                'revert': revert,
                'gen': self._gen,
                'lease_ms': int(lease_ms),
                'armed_ts': time.time(),
                'meta': meta,
            }
            token = (key, self._gen)
            if provisional:
                self._ahead[key] = lease
                self._persist_locked()
                if self._unsaved and not self._kept_locked(lease):
                    del self._ahead[key]
                    raise LeaseNotKept(f"its dead-man cannot be saved ({self._unsaved})")
                return token
            self._ahead.pop(key, None)
            self._left.pop(key, None)
            ended = self._end_spell_locked(key)              # a renewal ends a failing spell
            over = self._over_locked(key, self._leases.get(key), 'taken', by=self._run_of(lease))
            self._leases[key] = lease
            self._persist_locked()
        self._tell_recovered(ended)
        self.tell_runs(over)
        return token

    def withdraw(self, token: tuple, restore: bool = True) -> None:
        """Nothing was sent: the provisional lease goes, and the one beside it was never touched. Not
        when it was renewed or cleared since. ``restore=False``: the other one goes too."""
        key, gen = token
        ended, over = None, []
        with self._lock:
            ran_out = (self._leases.get(key) or {}).get('gen') == gen        # its write took longer than its time
            if ran_out:
                stood = self._leases.pop(key).get('over')
                if stood is not None:
                    self._leases[key] = stood
            elif (self._ahead.get(key) or {}).get('gen') == gen:
                del self._ahead[key]
            else:
                return
            if not restore:
                over = self._over_locked(key, self._leases.pop(key, None), 'taken')
            left = self._leases.get(key)
            if left is None or (ran_out and left['expiry'] > time.monotonic()):
                ended = self._end_spell_locked(key)
            self._persist_locked()
        self._tell_recovered(ended)
        self.tell_runs(over)

    def clear(self, device_id: str, register_type: str, address: int, how: str = 'taken') -> None:
        key = (device_id, register_type, int(address))
        with self._lock:
            ended = self._end_spell_locked(key)
            gone = [part.pop(key) for part in (self._leases, self._ahead) if key in part]
            over = [x for lease in gone for x in self._over_locked(key, lease, how)]
            if self._left.pop(key, None) is not None or gone:
                self._persist_locked()
        self._tell_recovered(ended)
        self.tell_runs(over)

    def clear_device(self, device_id: str) -> None:
        """Drop all leases for a device (e.g. on delete) without reverting."""
        with self._lock:
            removed = [k for k in self._listed_locked() if k[0] == device_id]
            ended = [e for e in (self._end_spell_locked(k) for k in removed) if e]
            over = [x for k in removed for part in (self._leases, self._ahead)
                    for x in self._over_locked(k, part.pop(k, None), 'taken')]
            left = [k for k in self._left if k[0] == device_id]
            for k in left:
                del self._left[k]
            if removed or left:
                self._persist_locked()
        for e in ended:
            self._tell_recovered(e)
        self.tell_runs(over)

    def export_mirror(self) -> list:
        """The leases with their records and the time left, for a standby
        partner that may have to keep the dead-man going."""
        now = time.monotonic()
        with self._lock:
            return [{**v['meta'], 'remaining_s': round(max(0.0, v['expiry'] - now), 3)}
                    for v in self._recorded_locked()]

    def drop_persisted(self) -> None:
        """Forget the leases kept on disk without reverting them: the file then
        holds only what this run armed (a standby gateway takes no lease)."""
        with self._lock:
            self._on_disk = None
            self._left.clear()
            self._persist_locked()

    def snapshot(self) -> List[dict]:
        now = time.monotonic()
        with self._lock:
            return [{'device': k[0], 'register_type': k[1], 'address': k[2],
                     'remaining_s': round(max(0.0, v['expiry'] - now), 1),
                     'lease_ms': v['lease_ms'], 'armed_ts': round(v['armed_ts'], 3)}
                    for k, v in self._listed_locked().items()]

    def load_persisted(self) -> List[dict]:
        """Declarative leases left on disk by a previous (possibly crashed) run.
        The API rebuilds a revert for each and re-arms with ``fire_now=True``; one that is not
        armed yet, or cannot be, stays on disk."""
        if not self._persist_path or not self._persist_path.exists():
            return []
        try:
            data = json.loads(self._persist_path.read_text())
            rows = [m for m in data if isinstance(m, dict)] if isinstance(data, list) else []
            with self._lock:
                if self._on_disk is None:                # the start of a run: what it found is its to end
                    self._on_disk = [dict(m) for m in rows]
                    self._left = {self._record_key(m, i): m for i, m in enumerate(rows)}
            return rows
        except Exception as e:  # noqa: BLE001
            logger.error("write-lease: could not read persisted leases %s: %s",
                         self._persist_path, e)
            return []

    @staticmethod
    def _record_key(m: dict, n: int) -> _Key:
        try:
            return str(m['device']), str(m['register_type']), int(m['address'])
        except (KeyError, TypeError, ValueError):
            return str(m.get('device') or ''), 'unreadable', n

    # ── the failing spell (ADR-0059, A9-05) ───────────────────────────────
    def _end_spell_locked(self, key: _Key) -> Optional[dict]:
        """End ``key``'s spell; the record to report when it had alerted.
        Caller holds _lock."""
        sp = self._spell.pop(key, None)
        return {'key': key, **sp} if sp and sp.get('alerted') else None

    def _tell_recovered(self, ended: Optional[dict]) -> None:
        if not ended or self.on_recovered is None:
            return
        k = ended['key']
        try:
            self.on_recovered(device=k[0], register_type=k[1], address=k[2], attempts=ended['attempts'],
                              for_s=round(time.monotonic() - ended['start'], 1), reason=ended.get('reason', ''))
        except Exception:  # noqa: BLE001 — the dead-man never fails on its messenger
            logger.debug("write-lease: on_recovered failed", exc_info=True)

    def _check_spell(self, key: _Key, failed: Optional[str] = None) -> None:
        """Count a failed attempt (``failed`` = why) and alert once the spell
        is ALERT_AFTER_S old — also for a revert stuck in its lane."""
        now = time.monotonic()
        tell = warn = None
        with self._lock:
            sp = self._spell.get(key)
            if sp is None:
                return
            if failed is not None:
                sp['attempts'] += 1
                sp['reason'] = failed
            age = now - sp['start']
            if not sp['alerted'] and age >= self.ALERT_AFTER_S:
                sp['alerted'] = True
                tell = dict(sp)
            if failed is not None and age >= self.WARN_EVERY_S and now - sp['warned'] >= self.WARN_EVERY_S:
                sp['warned'] = now
                warn = dict(sp)
        if warn:
            logger.warning("WRITE-LEASE revert still failing after %d s (%d attempts) device=%s addr=%s: %s",
                           int(now - warn['start']), warn['attempts'], key[0], key[2], warn['reason'])
        if tell and self.on_failing is not None:
            try:
                self.on_failing(device=key[0], register_type=key[1], address=key[2], attempts=tell['attempts'],
                                for_s=round(now - tell['start'], 1),
                                reason=tell['reason'] or 'the revert has not finished')
            except Exception:  # noqa: BLE001
                logger.debug("write-lease: on_failing failed", exc_info=True)

    # ── internals ─────────────────────────────────────────────────────────
    def _recorded_locked(self) -> List[dict]:
        """The leases with a record: those that stand, then those of the writes that run — of two on one
        key the last wins at a start, so a write that may have gone out is the one that is ended."""
        standing = [v for v in self._leases.values() if v.get('meta')]
        return standing + [v for k, v in self._ahead.items()
                           if v.get('meta') and v['meta'] != (self._leases.get(k) or {}).get('meta')]

    def _kept_locked(self, lease: dict) -> bool:
        """Is this lease's record in the file as it is now? One without a record asks for nothing."""
        return not lease.get('meta') or lease['meta'] in (self._on_disk or [])

    def _persist_locked(self) -> None:
        """Atomically mirror the current lease set to disk, when it changed (a renewal changes neither
        the set nor the records). A failure is said and tried again by the sweep; ``_on_disk`` stays
        what the file holds. Caller holds _lock."""
        if not self._persist_path:
            return
        records = [*self._left.values(), *(v['meta'] for v in self._recorded_locked())]
        if records == self._on_disk:
            self._unsaved = ''
            return
        try:
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._persist_path.with_name(self._persist_path.name + ".tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # like the other state files
            with os.fdopen(fd, 'w') as f:
                json.dump(records, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._persist_path)
            self._on_disk, self._unsaved = [dict(m) for m in records], ''
        except Exception as e:  # noqa: BLE001
            if not self._unsaved:                        # once, not at every try
                logger.error("write-lease: could not persist leases to %s: %s", self._persist_path, e)
            self._unsaved = str(e) or type(e).__name__
            return
        try:                                             # the new name too outlives a power cut
            d = os.open(str(self._persist_path.parent), os.O_RDONLY)
            try:
                os.fsync(d)
            finally:
                os.close(d)
        except OSError as e:                             # not every file system takes it
            logger.debug("write-lease: %s is not synced: %s", self._persist_path.parent, e)

    def _run(self) -> None:
        while not self._stop.wait(self._tick):
            self._sweep()

    def _is_current(self, key: _Key, gen: int) -> bool:
        """True iff ``key`` still holds the same expired lease we picked up.

        A renewal bumps ``gen`` and pushes ``expiry`` into the future, so a
        stale revert that checks this right before writing will abort instead of
        clobbering a freshly-renewed setpoint.
        """
        with self._lock:
            cur = self._leases.get(key)
            return cur is not None and cur['gen'] == gen and cur['expiry'] <= time.monotonic()

    def _sweep(self) -> None:
        now = time.monotonic()
        with self._lock:
            if self._unsaved:
                self._persist_locked()
            # a write that never came back (its thread died, or hangs past every time-out) may have
            # gone out: its lease is one like the others now, over the one that stood
            for k in [k for k, v in self._ahead.items() if v['expiry'] <= now]:
                self._leases[k] = {**self._ahead.pop(k), 'over': self._leases.get(k)}
            due = [(k, v['gen'], v['revert']) for k, v in self._leases.items()
                   if v['expiry'] <= now]
        if not due:
            return
        # Fire each due revert in its OWN thread. A revert does blocking I/O
        # (a connect() to an offline device can burn the full timeout) and
        # now waits for its device's lane, so they run concurrently: one stuck
        # device never delays another device's safety revert. The sweep waits
        # for them only a moment (JOIN_S), never for a stuck lane (ADR-0018
        # D4): a revert still running at the next tick is in flight and
        # skipped, never fired twice, and re-checked once it has ended.
        threads = []
        for k, gen, revert in due:
            with self._lock:
                cur = self._leases.get(k)
                if cur is None or cur['gen'] != gen or cur['expiry'] > time.monotonic():
                    continue                         # renewed or cleared since `due` was read
                self._spell.setdefault(k, {'start': now, 'attempts': 0, 'reason': '', 'alerted': False,
                                           'warned': now})
                busy = k in self._inflight
                if not busy:
                    self._inflight.add(k)
            if busy:
                self._check_spell(k)                 # stuck in its lane: the age alone alerts
                continue
            t = threading.Thread(target=self._revert_in_flight, args=(k, gen, revert),
                                 name=f"lease-revert-{k[0]}", daemon=True)
            t.start()
            threads.append(t)
        end = time.monotonic() + self.JOIN_S
        for t in threads:
            t.join(max(0.0, end - time.monotonic()))

    def _revert_in_flight(self, key: _Key, gen: int, revert: Callable) -> None:
        try:
            self._do_revert(key, gen, revert)
        finally:
            with self._lock:
                self._inflight.discard(key)

    def _do_revert(self, key: _Key, gen: int, revert: Callable) -> None:
        if not self._is_current(key, gen):
            return                              # renewed/cleared before we got to it
        ok, why, said, over = False, '', None, []
        try:
            # revert re-checks is_current() right before its safe-write and raises
            # on a failed write; a no-op (renewed) return also lands here as ok=True
            said = revert(lambda _k=key, _g=gen: self._is_current(_k, _g))
            if said == 'mismatch':
                # another value than the safe one is no confirmation, whoever waits for it or not:
                # kept, and tried again (LEASE-END-1)
                raise RuntimeError("the device answered with another value than the safe one")
            ok = True
            recovered = key in self._failing
            self._failing.discard(key)
            with self._lock:
                ended = self._end_spell_locked(key)
            self._tell_recovered(ended)
            logger.warning("WRITE-LEASE expired → reverted device=%s %s addr=%s%s",
                           key[0], key[1], key[2], " (after earlier failures)" if recovered else "")
        except Exception as e:  # noqa: BLE001
            why = str(e) or type(e).__name__
            # first failure at ERROR, the retries every few seconds at DEBUG
            # — an offline device used to produce 20 ERROR lines a minute per
            # lease (F-59, 3.83.0); recovery is logged at WARNING below
            if key in self._failing:
                logger.debug("WRITE-LEASE revert still failing device=%s addr=%s: %s", key[0], key[2], e)
            else:
                self._failing.add(key)
                logger.error("WRITE-LEASE revert FAILED (will retry every few seconds, further "
                             "failures at debug level) device=%s addr=%s: %s", key[0], key[2], e)
            self._check_spell(key, failed=why)
        # Recompute the clock AFTER the (possibly multi-second, blocking) revert so
        # the retry is scheduled relative to now, not to sweep-start — otherwise the
        # backoff lands in the past and a permanently-offline device is retried every
        # tick and log-spams instead of backing off.
        now = time.monotonic()
        with self._lock:
            cur = self._leases.get(key)
            if cur is None or cur['gen'] != gen or cur['expiry'] > now:
                return                          # renewed or cleared during the revert — leave it (its spell ended there)
            if ok:
                # safe value written (or renewal took over) — done
                over = self._over_locked(key, self._leases.pop(key), 'taken' if said == 'held' else 'ended')
                self._persist_locked()
            else:
                # keep the dead-man alive: retry until the register reaches its safe
                # value (a stuck setpoint is exactly what we guard against)
                # — more and more seldom when the device answers, and holds another value
                n = cur['other'] = cur.get('other', 0) + 1 if said == 'mismatch' else 0
                cur['expiry'] = now + min(self.RETRY_MAX_S, max(1.0, self._tick * 3) * 2 ** min(max(0, n - 1), 10))
                cur['why'] = why                # as a return somebody waited for: it is past its time
        self.tell_runs(over)
