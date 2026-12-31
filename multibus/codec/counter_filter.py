# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Monotonic-counter hygiene for cumulative energy registers.

A cumulative energy counter (Wh/kWh/varh…) only ever grows. A single corrupt
Modbus read that decodes *lower* than the last good value looks to every
downstream consumer — the Home Assistant Energy Dashboard, Victron's own
accounting, an InfluxDB `difference()` — like a **counter reset**, which
silently injects a huge phantom delta and poisons the day's totals.

`MonotonicFilter` sits on the poll path for registers flagged ``monotonic: true``
and lets a *lower* value through only when it is a **genuine** reset (meter
replaced / rebooted), not a one-read glitch:

* value ≥ last accepted  → accept (normal growth; flat is fine).
* value < last, transient → **drop** (hold the last value; the read is treated
  as missing, so the cache keeps serving the last-good counter).
* value < last by a SMALL step (less than ``small_drop_frac`` of the baseline,
  default 1 %) → **hold**: the last good value is published again and the
  filter keeps waiting. Such a back-step is a meter re-sync / a read after a
  stall (250375.44 → 250373.06, say), never a reset; adopting it made every downstream consumer — a virtual meter feeding
  a Fronius DataManager in whole Wh — see energy run backwards (CNT-1). The
  counter recovers on its own once it grows past the held value. Only if the
  lower value PERSISTS for ``reset_hold_s`` (default 1 h) is it adopted.
* value < last by a LARGE step (≥ ``small_drop_frac``: a fall to near zero, a
  replaced meter), sustained and coherent for ``reset_confirm`` consecutive
  reads → accept it as a real reset and adopt the new, lower baseline.

The guard is per register and lives on the poller, so it resets (re-seeds on the
first read) whenever the device is reloaded — no persistence, no surprises.
Non-numeric values pass through untouched.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional, Tuple


class MonotonicFilter:
    """Stateful reject-on-regression guard for one cumulative counter.

    ``reset_confirm`` consecutive below-baseline reads are required before a
    downward step is believed (a real meter reset), so a lone glitch never
    propagates. ``noise`` absorbs sub-unit float jitter from scale division so a
    counter that is momentarily flat is not mistaken for a regression.
    """

    __slots__ = ("reset_confirm", "noise", "small_drop_frac", "reset_hold_s",
                 "_clock", "_last", "_regressions", "_reset_first",
                 "_hold_since", "just_reset", "reset_reason")

    def __init__(self, reset_confirm: int = 3, noise: float = 0.0,
                 small_drop_frac: float = 0.01, reset_hold_s: float = 3600.0,
                 clock: Callable[[], float] = time.monotonic):
        # at least 1 confirming read; 1 = accept every downward step immediately
        self.reset_confirm = max(1, int(reset_confirm))
        self.noise = abs(float(noise))
        # CNT-1: a back-step smaller than this share of the baseline is held
        # (last good value re-published), never confirmed by read count. 1 %
        # of a mature counter is days to months of energy — no re-sync or
        # stalled read steps back that far, while a real reset (to ~0) or a
        # replaced meter falls by far more. 0 disables the hold (old rule).
        self.small_drop_frac = min(max(float(small_drop_frac), 0.0), 1.0)
        # a held small back-step that persists this long is adopted anyway
        # (a genuinely re-based counter must not be frozen forever)
        self.reset_hold_s = max(0.0, float(reset_hold_s))
        self._clock = clock
        self._last: Optional[float] = None
        self._regressions = 0
        self._reset_first: Optional[float] = None
        self._hold_since: Optional[float] = None
        # set for exactly one feed() when a reset was ADOPTED — the caller
        # logs it with register context (an adopted reset used to be the one
        # transition that left no trace at all)
        self.just_reset = False
        self.reset_reason = ""

    def restore(self, value: Optional[float]) -> None:
        """Go back to a baseline known to be right (None: none yet, the next read seeds)."""
        self._last = value
        self._regressions = 0
        self._reset_first = None
        self._hold_since = None
        self.just_reset = False

    def feed(self, value):
        """Return the value to publish, or ``None`` to drop it (hold last).

        A small back-step returns the held last good value itself (CNT-1)."""
        self.just_reset = False
        # bool is an int subclass — exclude it; non-numerics are not counters
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return value

        if self._last is None:                     # first sample seeds the baseline
            self._last = value
            return value

        if value >= self._last - self.noise:       # grew, flat, or within noise
            # SYMMETRY (external audit): a corrupt read is as likely to jump
            # UP as down — a flipped high word turns 1,000,000 Wh into 2.1e9,
            # and accepting it both records a phantom mega-delta AND poisons
            # the baseline so the next correct reads look like a "reset". An
            # implausible upward step (>50% above baseline, beyond noise) now
            # needs the same coherent confirmation as a downward one; real
            # post-gap catch-up growth confirms in reset_confirm reads.
            if (self._last > 0 and value > self._last * 1.5 + self.noise):
                # Coherence here is ASCENDING continuation, not tight spread:
                # a real counter that grows >50 % per read (freshly reset, an
                # EV session counter near zero) keeps climbing, while a
                # flipped-word glitch falls back on the next read and restarts
                # the count. The old spread test (±5 % of the value) could
                # never be satisfied by steady growth >5 %/read, so the
                # baseline froze FOREVER on a fast-growing counter (audit
                # 2026-10-01, verified by execution: 100, 210, 440, 920 … →
                # every read after the first dropped, indefinitely).
                if (self._regressions and self._reset_first is not None
                        and value >= self._reset_first - self.noise):
                    self._regressions += 1         # still climbing → coherent
                else:
                    self._regressions = 1          # first suspect, or fell back
                self._reset_first = value          # next read must not be below this
                if self._regressions >= self.reset_confirm:
                    return self._adopt(value, f"{self.reset_confirm} coherent "
                                              f"ascending reads after a jump")
                return None                        # implausible jump → hold
            if value > self._last:
                self._last = value                 # never let the baseline slip down
            self._regressions = 0
            self._reset_first = None
            self._hold_since = None                # recovered: no back-step pending
            return value

        # CNT-1: a SMALL back-step is held, not counted towards a reset — the
        # last good value is served again (fresh, so freshness-bound readers
        # such as a virtual meter keep it), until the counter grows past it or
        # the lower value has persisted for reset_hold_s.
        now = self._clock()
        if self._hold_since is None:
            self._hold_since = now
        if (self.small_drop_frac > 0
                and self._last - value < self.small_drop_frac * abs(self._last)):
            self._regressions = 0
            self._reset_first = None
            if now - self._hold_since >= self.reset_hold_s:
                return self._adopt(value, f"lower value persisted "
                                          f"{now - self._hold_since:.0f}s")
            return self._last

        # Below baseline — glitch until proven a reset. A REAL reset produces
        # a COHERENT low sequence: the post-reset counter grows by tiny
        # increments compared to the size of the drop itself, so the SPREAD of
        # the confirming reads must stay small relative to that drop (5%, or
        # the noise band). A burst of unrelated corrupt reads — even an
        # ascending one — spreads on the same order as the drop and never
        # confirms (audit DP-10: three random garbage values could previously
        # be adopted as a baseline, the exact phantom-delta this filter
        # exists to stop).
        if self._regressions == 0 or self._reset_first is None:
            self._reset_first = value
            self._regressions = 1
        else:
            spread = value - self._reset_first
            allowed = max(self.noise, 0.05 * (self._last - self._reset_first))
            if -self.noise <= spread <= allowed:
                self._regressions += 1             # coherent continuation
            else:
                self._reset_first = value          # incoherent → restart the count
                self._regressions = 1
        if self._regressions >= self.reset_confirm:
            # sustained + coherent → adopt
            return self._adopt(value, f"{self.reset_confirm} coherent low reads")
        return None                                # transient → drop, keep last-good

    def _adopt(self, value, reason: str):
        self._last = value
        self._regressions = 0
        self._reset_first = None
        self._hold_since = None
        self.just_reset = True
        self.reset_reason = reason
        return value


def part_rule(v: Any) -> Optional[dict]:
    """A row's ``part_of`` as ``{'total': name, 'others': [names]}``, or None when it is not one."""
    if not isinstance(v, dict):
        return None
    total, others = v.get('total'), v.get('others')
    if not (isinstance(total, str) and total and isinstance(others, list) and others
            and all(isinstance(o, str) and o for o in others)):
        return None
    return {'total': total, 'others': list(others)}


_ENERGY = ('wh', 'varh', 'vah')
_PREFIX = {'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9}      # not 'm': mWh is not MWh (ICHECK-1)


def energy_unit(unit: Any) -> Tuple[str, float]:
    """``(kind, factor)`` of a unit: ('wh', 1000.0) for kWh; an unknown one is its own kind."""
    u = str(unit or '').strip()
    if u.lower() in _ENERGY and not u.startswith('m'):
        return u.lower(), 1.0
    if u[:1] in _PREFIX and u[1:].lower() in _ENERGY:
        return u[1:].lower(), _PREFIX[u[0]]
    return u, 1.0


class PartGuard:
    """A counter that is one part of a total (``part_of``, ADR-0098).

    While it wakes up or falls asleep a Fronius inverter answers the energy of its first
    string with the energy of the whole inverter, for minutes or for an hour and a half. No
    filter on the counter alone can tell: the step may be small enough to pass, and it lasts.
    The other counters can: a part equals the total only when the other parts are zero.

    ``known`` is what the device's pollers last read, by name, shared by its poll groups:
    ``(value in base units, monotonic time, poll interval)``. ``check`` says ``ok``, ``repeat``
    (it is the total), ``wait`` (what it is held against is missing or old) or ``unproved``
    (still so after ``WAIT_S`` of reading: a register that never answers must not hide this one
    for good). ``good`` is the last value that was proved: the one to give meanwhile, and the
    one to go back to if an unproved value turns out to be the total.
    """

    __slots__ = ("rule", "good", "_known", "_clock", "_since", "_seen", "_floor", "_factor", "_pause", "unproved")

    SHARE = 0.0001        # the total is read by another poll group, a little earlier or later
    FLOOR = 1000.0        # 1 kWh
    WAIT_S = 900.0
    FRESH_S = 180.0       # how old what it is held against may be: this, or three of its own polls

    def __init__(self, rule: dict, known: dict, unit: str = 'Wh', interval: float = 0.0,
                 clock: Callable[[], float] = time.monotonic):
        self.rule = rule
        self.good: Optional[float] = None
        self.unproved = False                      # one was let in, and nothing was proved since
        self._known = known
        self._clock = clock
        self._since: Optional[float] = None
        self._seen: Optional[float] = None
        kind, self._factor = energy_unit(unit)
        self._floor = self.FLOOR if kind in _ENERGY else 0.0
        self._pause = max(self.FRESH_S, 3 * float(interval or 0))      # longer without a read: it slept

    def _fresh(self, k: Optional[tuple], now: float) -> bool:
        return k is not None and now - k[1] <= max(self.FRESH_S, 3 * k[2])

    def check(self, value: float) -> str:
        now, value = self._clock(), value * self._factor
        if self._seen is not None and now - self._seen > self._pause:
            self._since = None                     # the wait counts reading, not a night of sleep
        self._seen = now
        # each once: another poll group may write a newer one meanwhile
        others = [k[0] for k in map(self._known.get, self.rule['others']) if self._fresh(k, now)]
        total = self._known.get(self.rule['total'])
        if len(others) == len(self.rule['others']):
            if total is not None:
                # an old total still convicts; only a fresh one acquits
                near = max(self._floor, self.SHARE * abs(total[0]))
                # parts smaller than twice this are not judged: they may equal the total by chance
                if abs(value - total[0]) <= near and sum(others) > 2 * near:
                    self._since = None
                    return 'repeat'
            if self._fresh(total, now):
                self._since = None
                return 'ok'
        if self._since is None:
            self._since = now
        return 'wait' if now - self._since < self.WAIT_S else 'unproved'


# which day it is where the plant is: core/clock.py puts the installation's own here (ui.timezone);
# alone, the machine's. A container on UTC changes day at dusk in America, at 02:00 in Bucharest.
local_day = lambda: time.localtime()[:3]  # noqa: E731


class DayKnown:
    """What is known of one day counter: the highest it reached and on which local day.

    It outlives the filter (an edit or a new register set makes new filters) and can be told
    what the history says after a restart (devices/day_memory.py). ``pending``: an answer
    from the history is on its way; a poller's first read waits for it until ``deadline``
    (monotonic, one for all the counters asked together).
    """

    __slots__ = ("held", "pending", "deadline", "_lock")

    def __init__(self):
        self.held: Optional[Tuple[float, Any]] = None      # (value, day)
        self.pending: Optional[threading.Event] = None
        self.deadline = 0.0
        self._lock = threading.Lock()

    def get(self, wait: bool = False) -> Optional[Tuple[float, Any]]:
        if wait and self.pending is not None and self.held is None:
            self.pending.wait(max(0.0, self.deadline - time.monotonic()))
        return self.held

    def note(self, value: float, day: Any, saw: Optional[Tuple[float, Any]] = None) -> None:
        """What was read. ``saw``: what ``get`` had answered; an answer of the history that came
        in between stands, the next read takes it."""
        with self._lock:
            if self.held is saw or self.held is None or self.held[1] != day or value > self.held[0]:
                self.held = (value, day)

    def recall(self, value: float, day: Any, reset_below: float = 0.02) -> None:
        """The history's word: it counts only for the day in course, only when higher than
        what was read since, and not when the counter has begun again."""
        with self._lock:
            now = self.held
            if day != local_day() or (now is not None and now[1] == day
                                      and (now[0] >= value or now[0] <= value * reset_below)):
                return
            self.held = (value, day)


def known_of(driver: Any, reg: Any) -> Optional[DayKnown]:
    """What ``driver`` was given for this day counter (a preview's or a test's was given nothing)."""
    of = getattr(driver, "day_known", None)
    return of(reg) if callable(of) else None


class DailyCounterFilter:
    """Hold-the-day's-maximum guard for a *day* counter that a source
    recomputes from whatever is awake.

    The Fronius Solar API's ``Site.E_Day`` is the SUM of the inverters' own
    day counters, taken over the inverters that still answer: as they fall
    asleep one by one at sunset the sum drops (240 → 175 → 121 → 110 kWh),
    and Home Assistant's ``total_increasing`` statistics read every drop as a meter reset. Within a day the true value never decreases,
    so a lower read is HELD (the last maximum keeps being served) unless it is
    a real reset — the counter fell to (near) zero at midnight, below
    ``reset_below`` (2 %) of the held maximum — which is adopted at once. A
    plant with one of four inverters still awake reads ~25 % of the day's sum
    at dusk, never 2 %; the midnight value is 0 exactly.

    Non-numeric values pass through untouched. Per register, on the poller. With
    ``known`` (DayKnown) the maximum outlives the filter: a gateway restarted at
    dusk does not take the partial sum for the day's (EO-NIGHT-3). Without it the
    first read seeds, as in MonotonicFilter.
    """

    __slots__ = ("reset_below", "_max", "just_reset", "_day", "_low", "_known", "_wait", "_said")

    def __init__(self, reset_below: float = 0.02, known: Optional[DayKnown] = None, wait: bool = False):
        self.reset_below = min(max(float(reset_below), 0.0), 1.0)
        self._max: Optional[float] = None
        self.just_reset = False
        self._day = None                       # the local day the held maximum was REACHED on
        self._low: Optional[float] = None      # the last value held back, on a later day
        self._known = known
        self._wait = wait                      # a poller's own thread may wait; one that serves others may not
        self._said = False                     # the present maximum was given to be published

    def feed(self, value):
        """Return the value to publish, or ``None`` to hold the day's maximum."""
        self.just_reset = False
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return value
        today = local_day()
        held = self._known.get(self._wait) if self._known is not None else None
        # a day that is over says nothing of this one
        if held is not None and held[1] == today and (self._max is None or held[0] > self._max):
            (self._max, self._day), self._low, self._said = held, None, False
        out = self._judge(value, today)
        if out is None and not self._said and self._day == today:
            out = self._max                    # nothing else would say the day's total until it grows
        if out is not None:
            self._said = True
            if self._known is not None and held != (self._max, self._day):
                self._known.note(self._max, self._day, held)
        return out

    def _judge(self, value, today):
        if self._max is None or value > self._max:
            self._max, self._day, self._low = value, today, None
            return value
        if value == self._max:                 # yesterday's total, still served after midnight, stays yesterday's
            self._low = None
            return value
        if today != self._day:
            # the reset itself was never seen (the link was down over midnight). On another day a
            # lower counter that COUNTS is the new day; one that stands still is still yesterday's
            # partial sum (AUD-ACQ-4)
            if self._low is not None and value > self._low:
                self._max, self._day, self._low = value, today, None
                self.just_reset = True
                return value
            self._low = value
        if value <= self._max * self.reset_below:        # a new day: adopt the reset
            self._max, self._day, self._low = value, today, None
            self.just_reset = True
            return value
        return None                                       # sunset: hold the maximum

