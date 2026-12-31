# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One unit, several ways of reaching it.

A master device offers the same slave over more than one protocol. A Fronius
DataManager answers Modbus TCP (complete: power factor, reactive power, event
flags, MPPT strings — measured 1945-2376 ms a read) and a Solar API over HTTP
(partial, but 54 ms and it does not disturb the Modbus side). Both are the SAME
inverter, so both must land on the same identity: one topic prefix, one bucket,
one device tag, one history.

``MultiSourceClient`` is that unit. It holds one real driver per source, feeds
them all into one value store, and resolves collisions through a
:class:`~multibus.source_arbiter.FieldArbiter` — first source to offer a field
owns it, a later one fills in only once the owner has gone quiet.

It deliberately presents the SAME surface as a single driver (``connect``,
``start_polling``, ``disconnect``, ``get_stats``, ``data_health``,
``write_value``, ``reload_registers``, ``connection``), so the registry, the API,
the alert harvester and the virtual meters keep working unchanged. A device with
one source is still wrapped, so there is one code path in production rather than
a rare second one that only runs on the unusual config.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.core import role as gateway_role, why
from multibus.transports.health import health
from .source_arbiter import FieldArbiter, field_of


logger = logging.getLogger(__name__)


_source_sleeper: Optional[Callable[[str, Any, Optional[float]], bool]] = None


def set_source_sleeper(fn: Optional[Callable[[str, Any, Optional[float]], bool]]) -> None:
    """How a unit learns that a source of its own sleeps with the sun: ``fn(device id, source,
    seconds quiet or None)``. None: no source ever sleeps."""
    global _source_sleeper
    _source_sleeper = fn


class MultiSourceClient:
    """A unit fed by an ordered list of sources."""

    def __init__(self, device_id: str, parts: List[Tuple[Any, Any]],
                 tap_factories: Optional[Dict[str, Callable[[], Any]]] = None):
        """`parts` is [(SourceConfig, driver), …] in DECLARATION ORDER, which is
        precedence order — index 0 wins ties. `tap_factories`: for a source
        polled on an RTU bus, how to LISTEN to that bus instead — what the
        source does while the gateway is standby."""
        self.device_id = device_id
        self.parts = parts
        self._tap_factories = dict(tap_factories or {})
        self._standby_taps: Dict[str, Any] = {}
        self.arbiter = FieldArbiter()
        # Per-source (monotonic, ok, failed) snapshots, taken on the stats path
        # (the harvester runs it every few seconds). A since-boot counter says
        # nothing about NOW; the difference across the last five minutes does.
        self._rate_hist: Dict[str, deque] = {}
        self._publish_callback: Optional[Callable] = None
        self._lock = threading.Lock()
        # A source changing state is an EVENT, not just a number. The whole
        # danger of reading a unit two ways is that one way dies quietly while
        # the other keeps the lights green — so every transition is recorded,
        # lands in the device's log, and reaches the alert harvester.
        self.events: deque = deque(maxlen=200)
        self._seen: Dict[str, str] = {}
        for rank, (src, drv) in enumerate(parts):
            drv.publish_callback = self._make_filter(rank, src)

    # ── the gate every value passes through ─────────────────────────────────

    def _make_filter(self, rank: int, src) -> Callable:
        """Wrap one source's callback so its values are checked for ownership
        before they reach the store, MQTT or InfluxDB.

        Suppression happens HERE, before any sink, so a losing source is
        genuinely silent — not writing a shadow value that a later reader
        stumbles on.
        """
        sid = src.id
        stale = float(getattr(src, 'stale_after_s', 0.0) or 0.0)

        def _filtered(poll_group: str, data: Dict[int, Dict]):
            cb = self._publish_callback
            if cb is None:
                return
            kept = {}
            for addr, item in data.items():
                field = field_of(item)
                if not field:
                    # No name to compete under (a raw/unnamed read): let it
                    # through rather than silently dropping data.
                    kept[addr] = item
                    continue
                if self.arbiter.claim(field, rank, sid, stale, item.get('mono')):
                    # Stamp provenance on the value itself: "why does it say
                    # 1404 W" must have an answer at the point of use.
                    item = dict(item, source=sid)
                    kept[addr] = item
            if kept:
                cb(poll_group, kept)

        return _filtered

    @property
    def publish_callback(self):
        return self._publish_callback

    @publish_callback.setter
    def publish_callback(self, cb):
        self._publish_callback = cb

    # ── the single-driver surface ───────────────────────────────────────────

    @property
    def sources(self) -> List:
        return [src for src, _drv in self.parts]

    @property
    def registers(self) -> List:
        """What all its sources read, in their order. Every device is built from sources, so without
        this the limits of its measurements were never judged (LIMIT-DEAD-1)."""
        return [r for _s, drv in self.parts for r in list(getattr(drv, 'registers', None) or [])]

    @property
    def reader(self):
        """The driver ``read_register`` asks: the first that can write."""
        return next((drv for _s, drv in self.parts if callable(getattr(drv, 'write_value', None))), None)

    @property
    def primary(self):
        """The first source's driver — what `connection`, writes and register
        reloads address, because rank 0 is the authoritative view of the unit."""
        return self.parts[0][1] if self.parts else None

    @property
    def connection(self):
        return getattr(self.primary, 'connection', None)

    def _live_parts(self):
        """The sources that run now: all of them on an active gateway, only
        the listening ones (a bus tap, an MQTT subscription) on a standby."""
        if gateway_role.wire_allowed():
            return list(self.parts)
        return [(s, d) for s, d in self.parts if gateway_role.source_listens(s)]

    def standby(self) -> None:
        """The gateway became standby: stop every source that talks to the
        device; the listening ones go on, and an RTU bus it polled it now
        listens to (the active partner is the master there)."""
        for src, drv in self.parts:
            if not gateway_role.source_listens(src):
                try:
                    drv.disconnect()
                except Exception as e:  # noqa: BLE001
                    logger.debug("device %s source %s: standby — %s", self.device_id, src.id, e)
        self._start_taps()

    def _start_taps(self) -> None:
        for rank, (src, _drv) in enumerate(self.parts):
            make = self._tap_factories.get(src.id)
            if make is None or src.id in self._standby_taps:
                continue
            try:
                tap = make()
                tap.publish_callback = self._make_filter(rank, src)
                tap.connect()
                self._standby_taps[src.id] = tap
            except Exception as e:  # noqa: BLE001 — listening is a bonus, never a fault
                logger.warning("device %s source %s: cannot listen to the bus on standby — %s",
                               self.device_id, src.id, e)

    def _stop_taps(self) -> None:
        for sid, tap in list(self._standby_taps.items()):
            try:
                tap.disconnect()
            except Exception as e:  # noqa: BLE001
                logger.debug("device %s source %s: stopping the standby tap — %s", self.device_id, sid, e)
        self._standby_taps.clear()

    def resume(self) -> None:
        """The gateway became active: stop listening (the port is the poller's
        again) and start the sources a standby had stopped."""
        if self.__dict__.get('_retired'):               # let go meanwhile (ADR-0062 D6)
            return
        self._stop_taps()
        for src, drv in self.parts:
            if gateway_role.source_listens(src):
                continue
            try:
                drv.connect()
                drv.start_polling()
            except Exception as e:  # noqa: BLE001
                logger.warning("device %s source %s: resume failed — %s", self.device_id, src.id, e)
        if self.__dict__.get('_retired'):               # let go while it resumed: closed again
            self.disconnect()

    def connect(self) -> bool:
        """Connected when ANY source is. One transport being down must not make
        the unit look absent while another is delivering."""
        ok = False
        if not gateway_role.wire_allowed():
            self._start_taps()                     # booting as a standby: listen
        for src, drv in self._live_parts():
            try:
                ok = bool(drv.connect()) or ok
            except Exception as e:  # noqa: BLE001 — one source must not stop another
                logger.warning("device %s source %s: connect failed — %s",
                               self.device_id, src.id, e)
        return ok

    def start_polling(self) -> None:
        for src, drv in self._live_parts():
            try:
                drv.start_polling()
            except Exception as e:  # noqa: BLE001
                logger.warning("device %s source %s: start failed — %s",
                               self.device_id, src.id, e)

    def disconnect(self) -> None:
        self._stop_taps()
        for src, drv in self.parts:
            try:
                drv.disconnect()
            except Exception as e:  # noqa: BLE001
                logger.debug("device %s source %s: disconnect — %s",
                             self.device_id, src.id, e)
            self.arbiter.forget(src.id)

    def update_registers(self, registers, poll_groups=None, source_id: str = ""):
        """Hand a new register selection to ONE source, or to the only one.

        Every source has its own map — the SunSpec view of an inverter reads
        holding registers, the Solar API view reads JSON paths — so pushing one
        source's selection into all of them would have each polling addresses
        that mean nothing to it. Without `source_id` this is only safe when
        there is exactly one source, and with several it is refused rather than
        applied to the wrong one.
        """
        for src, drv in self.parts:
            if source_id and src.id != source_id:
                continue
            if not source_id and len(self.parts) > 1:
                logger.warning("device %s: register update without a source, but "
                               "it has %d — refusing rather than guessing",
                               self.device_id, len(self.parts))
                return
            fn = getattr(drv, 'update_registers', None)
            if callable(fn):
                fn(registers, poll_groups)
            # a source whose map changed must forget what it owned: the fields
            # it no longer reads should fall to whoever else offers them
            self.arbiter.forget(src.id)

    def reload_registers(self, *a, **kw):
        for _src, drv in self.parts:
            fn = getattr(drv, 'reload_registers', None)
            if callable(fn):
                try:
                    fn(*a, **kw)
                except Exception as e:  # noqa: BLE001
                    logger.warning("device %s: reload failed — %s", self.device_id, e)

    def write_value(self, *a, **kw):
        """Writes go to the first source that can perform them.

        A Solar API is read-only; the SunSpec side is where a setpoint lands. If
        no source can write, say so plainly rather than failing obscurely.
        """
        for src, drv in self.parts:
            fn = getattr(drv, 'write_value', None)
            if callable(fn):
                return fn(*a, **kw)
        return False, f"device {self.device_id}: no source supports writing", None

    def read_register(self, *a, **kw):
        """A write's read-back, from the source the write went to (the first
        that can write and read). Without it a raw write on any unit built
        from `sources` was never verified, nor refreshed (RP-14)."""
        for src, drv in self.parts:
            if callable(getattr(drv, 'write_value', None)):
                fn = getattr(drv, 'read_register', None)
                return fn(*a, **kw) if callable(fn) else None
        return None

    def read_registers_batch(self, *a, **kw):
        """Manual reads, from the source a single one uses, else the first that can (QUERY-BATCH-MS-1)."""
        able = [d for _s, d in self.parts if callable(getattr(d, 'read_registers_batch', None))]
        if not able:
            return {}
        return next((d for d in able if callable(getattr(d, 'write_value', None))), able[0]).read_registers_batch(*a, **kw)

    # ── health and telemetry ────────────────────────────────────────────────

    def _source_health(self, *a, **kw) -> List[Tuple[Any, Dict]]:
        out = []
        for src, drv in self.parts:
            fn = getattr(drv, 'data_health', None)
            if not callable(fn):
                # A driver with no verdict of its own (a push input) is judged
                # by its socket rather than skipped: skipping would let a
                # broken source hide behind a healthy sibling, which is the one
                # failure this whole two-level scheme exists to prevent.
                out.append((src, {"status": "ok" if getattr(drv, 'connected', False)
                                  else "down"}))
                continue
            try:
                out.append((src, fn(*a, **kw) or {}))
            except Exception:  # noqa: BLE001
                out.append((src, {"status": "down"}))
        return out

    def _sleeping(self, parts: List[Tuple[Any, Dict]], alone: bool = False) -> set:
        """The sources that are quiet because the sun is down while another still answers.

        A PV inverter in standby answers over SunSpec all evening and gives no phase values over
        the Solar API: nothing is lost, there is nothing to read (NIGHT-SRC-1). With no source
        left the unit itself is quiet, and the unit's own night rule says what that means. ``alone``: also then, for the event log:
        a datalogger that wakes for a minute is no fault that comes and goes."""
        drivers = {src.id: drv for src, drv in self.parts}
        answers = any(h.get('status') not in ('down', 'idle') and getattr(drivers.get(src.id), 'connected', False)
                      and (h.get('staleness_age_s') is not None or h.get('last_success_ts'))
                      for src, h in parts)           # one that has read, not one that has just started
        if _source_sleeper is None or not (answers or alone):
            return set()
        out = set()
        for src, h in parts:
            if h.get('status') != 'down':
                continue
            quiet = h.get('staleness_age_s')
            if quiet is None and h.get('last_success_ts'):
                quiet = max(0.0, time.time() - h['last_success_ts'])
            try:
                if _source_sleeper(self.device_id, src, quiet):
                    out.add(src.id)
            except Exception:  # noqa: BLE001 — not known: it does not sleep
                continue
        return out

    def data_health(self, *a, **kw) -> Dict:
        """The unit's verdict, and it does NOT hide a dead source.

        A unit read two ways is ``ok`` only when EVERY source is ok. If one has
        fallen over while another still delivers, the unit is ``degraded`` — not
        ``ok`` — because the loss is real: when the Modbus side of an inverter
        dies we still get power and frequency over HTTP, but we have silently
        stopped collecting power factor, reactive power, the event flags and the
        MPPT strings. A green light there would be a lie.

        Only when nothing is left is the unit ``down``. A single-source device
        behaves exactly as it always did: its one source's verdict IS the unit's.
        """
        parts = self._source_health(*a, **kw)
        if not parts:
            return health("down", stale=True, staleness_age_s=None,
                          last_success_ts=None, connected=False, sources={})
        # A source with nothing selected to read is idle: it is not broken, it
        # is not delivering either, so it does not vote. A unit whose every
        # source is idle is idle itself — never green.
        # One asleep with the sun does not vote either: what it reads does not exist now.
        sleeping = self._sleeping(parts)
        voting = [(s, h) for s, h in parts if h.get('status') != 'idle' and s.id not in sleeping]
        if not voting:
            out = dict(parts[0][1])
            out.update({'status': 'idle',
                        'sources': {src.id: 'idle' for src, _h in parts},
                        'sources_down': []})
            return out
        order = {"ok": 0, "degraded": 1, "down": 2}
        best = min(voting, key=lambda p: order.get(p[1].get('status'), 3))[1]
        worst = max(order.get(h.get('status'), 3) for _s, h in voting)
        status = best.get('status', 'down')
        if status == 'ok' and worst > 0:
            status = 'degraded'
        out = dict(best)
        out['status'] = status
        # each source's word as the unit's own is shown (client_health): a
        # source that never connected is not ``ok`` — its driver answers ok on
        # a cold start, and the unit row said "degraded" beside a green
        # source (QA-R1-12)
        drivers = {src.id: drv for src, drv in self.parts}
        out['sources'] = {src.id: ('asleep' if src.id in sleeping else 'degraded' if h.get('status', 'down') == 'ok'
                                   and not getattr(drivers.get(src.id), 'connected', False)
                                   else h.get('status', 'down'))
                          for src, h in parts}
        out['sources_down'] = [src.id for src, h in parts
                               if h.get('status') == 'down' and src.id not in sleeping]
        if sleeping:
            out['sources_asleep'] = sorted(sleeping)
        # the reason belongs to the source that fails, not to the best one
        out.pop('reason', None)
        if status != 'ok':
            bad = [(s, h) for s, h in voting if h.get('status') != 'ok' and h.get('reason')]
            if bad:
                src, h = max(bad, key=lambda p: order.get(p[1].get('status'), 3))
                out['reason'] = (h['reason'] if len(voting) == 1
                                 else why.Reason(f"{src.id}: {h['reason']}", getattr(h['reason'], 'code', ''),
                                                 **{**getattr(h['reason'], 'params', {}), 'source': src.id}))
        return out

    def note_source_transitions(self) -> None:
        """Record a source changing state.

        Driven from the stats path, which the health harvester already runs on a
        timer, so a transition is noticed without a thread of its own. Every
        source is sampled ONCE per call: asking twice could report a source as
        both down and alive within one message.

        Edge-triggered, so a source that stays down is one entry rather than a
        stream — and a source that flaps says so, which is the signal.
        """
        parts = self._source_health()
        live = [s.id for s, h in parts if h.get('status') != 'down']
        sleeping = self._sleeping(parts, alone=True)
        new_events = []
        # check-then-set under the lock: several API threads call get_stats()
        # concurrently and would otherwise both see the transition and log it
        with self._lock:
            for src, h in parts:
                now = 'asleep' if src.id in sleeping else h.get('status', 'down')
                was = self._seen.get(src.id)
                if was == now:
                    continue
                self._seen[src.id] = now
                if was is None:
                    continue      # first observation is not a transition
                lvl = {'ok': 'info', 'asleep': 'info', 'degraded': 'warn'}.get(now, 'error')
                others = [x for x in live if x != src.id]
                detail = (f"source {src.id} {was} -> {now}"
                          + (f"; still reading through {', '.join(others)}"
                             if others and now == 'down' else ""))
                ev = {"ts": round(time.time(), 3), "level": lvl,
                      "kind": "source_" + now, "message": detail,
                      "source": src.id}
                self.events.append(ev)
                new_events.append((lvl, detail))
        for lvl, detail in new_events:      # log outside the lock
            logger.log(logging.WARNING if lvl != 'info' else logging.INFO,
                       "device %s: %s", self.device_id, detail)

    @property
    def connected(self) -> bool:
        return any(bool(getattr(drv, 'connected', False)) for _s, drv in self.parts)

    WINDOW_S = 300.0
    _WINDOW_STEP_S = 5.0

    def _window(self, source_id: str, ok, failed, now: float = None):
        """(reads, failed) over the last ``WINDOW_S`` seconds for one source.

        Snapshots the cumulative counters at most every ``_WINDOW_STEP_S`` and
        reports the difference to the oldest snapshot inside the window. Until a
        full window has passed the difference covers what there is — honest,
        and never a counter since boot dressed up as a rate.
        """
        if not isinstance(ok, (int, float)) or not isinstance(failed, (int, float)):
            return None, None
        now = time.monotonic() if now is None else now
        hist = self._rate_hist.setdefault(source_id, deque(maxlen=int(
            self.WINDOW_S / self._WINDOW_STEP_S) + 2))
        if not hist or now - hist[-1][0] >= self._WINDOW_STEP_S:
            hist.append((now, ok, failed))
        # keep ONE sample at or beyond the window's edge as the baseline, so
        # the difference always spans the whole window once it has one
        while len(hist) > 1 and now - hist[1][0] >= self.WINDOW_S:
            hist.popleft()
        t0, ok0, f0 = hist[0]
        return int(max(0, ok - ok0 + failed - f0)), int(max(0, failed - f0))

    def get_stats(self) -> Dict:
        """One unit's statistics, with every source's contribution kept legible.

        Counters sum (the unit did that much work), the freshest success wins
        (the unit was last heard from then), and `sources` carries the per-source
        breakdown plus `provenance` — which source currently owns each field.
        Everything is plain JSON so a Node-RED http-request node can read it
        without unwrapping anything.
        """
        merged: Dict[str, Any] = {}
        per_source, groups, events = [], [], []
        for rank, (src, drv) in enumerate(self.parts):
            try:
                st = drv.get_stats() or {}
            except Exception:  # noqa: BLE001
                st = {}
            reads_5m, failed_5m = self._window(src.id, st.get('successful_reads'),
                                               st.get('failed_reads'))
            per_source.append({
                'id': src.id, 'rank': rank, 'protocol': src.protocol,
                'template': src.template,
                'stale_after_s': getattr(src, 'stale_after_s', 0.0),
                'connected': bool(st.get('connected')),
                'successful_reads': st.get('successful_reads'),
                'failed_reads': st.get('failed_reads'),
                'reads_5m': reads_5m,
                'failed_5m': failed_5m,
                'last_latency_ms': st.get('last_latency_ms'),
                'last_success_ts': st.get('last_success_ts'),
                'staleness_age_s': st.get('staleness_age_s'),
                'poll_rate': st.get('poll_rate'),
                'error_counts': st.get('error_counts') or {},
            })
            for g in (st.get('poll_groups_detail') or []):
                groups.append({**g, 'source': src.id})
            for e in (st.get('events') or []):
                events.append({**e, 'source': src.id})
            if not merged:
                merged = dict(st)
            else:
                for k in ('successful_reads', 'failed_reads', 'total_polls',
                          'total_registers', 'poll_rate'):
                    a, b = merged.get(k), st.get(k)
                    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                        merged[k] = round(a + b, 3)
                for k in ('last_success_ts', 'last_failure_ts'):
                    a, b = merged.get(k), st.get(k)
                    if b and (not a or b > a):
                        merged[k] = b
        self.note_source_transitions()
        events.extend(self.events)
        merged['connected'] = self.connected
        merged['poll_groups_detail'] = groups
        events.sort(key=lambda e: e.get('ts') or 0)
        merged['events'] = events
        merged['sources'] = per_source
        merged['provenance'] = self.arbiter.snapshot()
        merged['field_handovers'] = self.arbiter.handovers
        return merged
