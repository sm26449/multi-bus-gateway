# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Rules — the declarative controller (docs/rules-design.md).

A rule decides WHEN a command runs and with WHAT parameters. This module is
the pure part: definitions, validation, and a state machine that takes one
sample (the signal, its age, the read-back and its age) and returns one
Decision. No clock, no I/O, no store — the runtime wires those, so every
branch here is unit-testable with plain numbers.

Two guarantees live here, not in the caller:

* **fail closed** — a stale signal never relaxes a want; a stale read-back
  asks for a sweep instead of a blind write;
* **closed loop** — a want is re-commanded only when the read-back drifts
  from it for longer than ``reassert_s``, never on a heartbeat.
"""
from __future__ import annotations

import math
import re
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.core import clock

MODES = ('shadow', 'armed')
KINDS = ('steps', 'condition', 'trim', 'schedule')
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
# several rules on one target (phase 3): the layer a rule speaks from, and its
# default priority — the higher wins a channel; `priority` may set its own
LAYERS = {'safety': 90, 'manual': 70, 'schedule': 50, 'optimize': 30}
MANUAL = LAYERS['manual']           # a forced rule speaks at least as manual
MAX_FORCE_S = 86400.0             # a forced value lasts at most a day
ON_STALE = ('hold', 'safe')      # or a number: the value to ask for while the signal is stale (fail closed)
ON_DISABLE = ('safe', 'hold')
_ID_RE = re.compile(r'^[a-z][a-z0-9_-]{0,47}$')
NORMAL = 'normal'
STALE = 'stale'


# ── definitions ──────────────────────────────────────────────────────────────

@dataclass
class Step:
    at: float
    value: float
    label: str = ''
    fast: bool = False                      # no debounce: the emergency path


@dataclass
class Timing:
    every_s: float = 2.0
    debounce: int = 3
    min_interval_s: float = 30.0
    reassert_s: float = 120.0
    # a change must also be wanted for this long (seconds), not only for
    # `debounce` samples — "over 55 °C for 5 minutes"
    for_s: float = 0.0
    # how long a change to the OFF value must be wanted; absent = for_s, as in
    # the other direction (ADR-0075: stop at once, start after ten minutes)
    off_for_s: Optional[float] = None
    # on/off timers: "on" is any want other than the rule's off value
    min_on_s: float = 0.0          # once started, run at least this long
    min_off_s: float = 0.0         # once stopped, stay off at least this long
    max_on_s: float = 0.0          # after this long on, stop and rest min_off_s
    max_starts_per_h: int = 0      # starts in any 60 minutes, at most
    # with `keep_on_while` (ADR-0086): how long that condition may hold a stop
    keep_on_max_s: float = 1200.0
    # steps only, opt-in (absent = 0 = today's behaviour, ADR-0012):
    # after a restart, wait up to this long for the device's read-back before
    # sending a NORMAL want (a step or an urgent want never waits)
    boot_wait_s: float = 0.0
    # an urgent want (a fast step, a stale safe/fixed value) that could not go
    # out (queued behind the device's last command, or failed) is sent again
    # this many times, URGENT_RETRY_GAP_S apart, instead of at the rate limit
    urgent_retries: int = 0
    # steps only, opt-in (OV-STEPDOWN-1): a step DOWN (to a less curtailed
    # step) waits until no sample has reached the current step's threshold
    # minus step_down_margin for this long; a step up never waits
    step_down_hold_s: float = 0.0

    TIMERS = ('for_s', 'min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h')
    TUNING = ('boot_wait_s', 'urgent_retries', 'step_down_hold_s')

    def to_dict(self) -> Dict:
        d = {'every_s': self.every_s, 'debounce': self.debounce,
             'min_interval_s': self.min_interval_s, 'reassert_s': self.reassert_s}
        d.update({k: getattr(self, k) for k in self.TIMERS if getattr(self, k)})
        if self.off_for_s is not None:          # 0 says something: at once
            d['off_for_s'] = self.off_for_s
        d.update({k: getattr(self, k) for k in self.TUNING if getattr(self, k)})
        return d

    def onoff(self) -> bool:
        return bool(self.min_on_s or self.min_off_s or self.max_on_s or self.max_starts_per_h)


@dataclass
class RuleDef:
    id: str
    label: str = ''
    enabled: bool = True
    mode: str = 'shadow'
    target: Dict[str, Any] = field(default_factory=dict)      # {device|endpoint+group, command, param}
    kind: str = 'steps'
    signal: str = ''                                          # steps: numeric expression
    # what the signal's number means, shown next to it ("W under the cap"):
    # a sum such as `20000 + meter.power` reads as nothing without it
    signal_unit: str = ''
    signal_valid: Dict[str, float] = field(default_factory=dict)
    stale_after_s: float = 60.0
    steps: List[Step] = field(default_factory=list)
    release_below: Optional[float] = None
    # params when no step matches; None = no opinion (the rule lets a lower
    # layer drive the channel while the signal is under the steps)
    normal: Optional[Dict[str, Any]] = field(default_factory=dict)
    params: Dict[str, Any] = field(default_factory=dict)      # fixed params sent with every want
    when: str = ''                                            # condition: boolean expression
    # condition with hysteresis: once `when` holds, the rule stays on `then`
    # until `release` holds (on under 25 °C, off only over 35 °C) — without
    # it, `else` follows the moment `when` turns false
    release: str = ''
    # opt-in, any kind with an off value (ADR-0086): while this holds, the rule
    # does not stop its target — a heat pump in the middle of a defrost
    keep_on_while: str = ''
    then: Optional[Dict[str, Any]] = None                     # {params: {...}} or None
    otherwise: Optional[Dict[str, Any]] = None                # `else` in YAML
    # trim: nudge the value up while the signal is over `above`, down while it
    # is under `below`, by `step` (or gain × the distance past the threshold,
    # at most `step`), within [min, max]; `off_value` (YAML `off_value`, never a bare
    # `off`, which YAML reads as false) is what it asks for under min
    above: Optional[float] = None
    below: Optional[float] = None
    step: Optional[float] = None
    gain: Optional[float] = None
    vmin: Optional[float] = None                              # `min` in YAML
    vmax: Optional[float] = None                              # `max` in YAML
    start: Optional[float] = None
    off: Optional[float] = None
    # schedule: [{days: [1..7], at: "HH:MM", value | params, label}] — the last
    # entry already reached (up to a week back) says what to ask for
    schedule: List[Dict[str, Any]] = field(default_factory=list)
    layer: str = ''                                           # safety | manual | schedule | optimize
    priority: Optional[int] = None                            # overrides the layer's

    def prio(self) -> int:
        """The priority it speaks with on its channel."""
        if self.priority is not None:
            return int(self.priority)
        return LAYERS.get(self.layer or 'schedule', LAYERS['schedule'])
    timing: Timing = field(default_factory=Timing)
    on_stale: Any = 'hold'                  # 'hold' | 'safe' | a number (param value while stale)
    on_disable: str = 'safe'
    # steps only, opt-in: after a restart, a device already holding a step's
    # value resumes that step instead of starting from nothing (ADR-0012)
    resume_on_boot: bool = False
    # steps only, opt-in (OV-STEPDOWN-1): the signal must fall this far under
    # the current step's threshold before the rule steps down to a lower step
    # (release under release_below is not affected)
    step_down_margin: float = 0.0
    # bound from the command the target offers (the runtime fills these in)
    param: str = 'value'
    safe_params: Dict[str, Any] = field(default_factory=dict)
    tolerance: float = 1.0
    # the command's reading of what is written in the rule ("05:55" is 555); what is written stays as it is
    takes: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None
    default: Optional[float] = None               # what the command takes when a want leaves the parameter out

    def numbers(self, params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """An outcome's params as the command takes them (RULE-CLOCK-1)."""
        return self.takes(params or {}) if self.takes is not None else (params or {})

    def asked(self, want: Optional[Dict[str, Any]]) -> Optional[float]:
        """The number a want asks for on the rule's parameter: its default when it leaves it out."""
        v = (want or {}).get(self.param)
        v = self.default if v is None else v
        return v if isinstance(v, (int, float)) else None

    def must_go_out(self) -> Optional[float]:
        """The value no ceiling may exclude: the off value it declares, or the one its rest asks for."""
        return self.off_value() if self.timing.max_on_s else self.off

    def to_dict(self) -> Dict:
        d = {'id': self.id, 'label': self.label or self.id, 'enabled': self.enabled, 'mode': self.mode,
             'target': {k: v for k, v in self.target.items() if not k.startswith('_')},   # the binding stays private
             'kind': self.kind, 'stale_after_s': self.stale_after_s,
             'params': dict(self.params), 'timing': self.timing.to_dict(),
             'on_stale': self.on_stale, 'on_disable': self.on_disable}
        if self.signal_unit and self.kind in ('steps', 'trim'):
            d['signal_unit'] = self.signal_unit
        if self.kind == 'steps':
            d.update({'signal': self.signal, 'signal_valid': dict(self.signal_valid),
                      'steps': [{'at': s.at, 'value': s.value, 'label': s.label, 'fast': s.fast} for s in self.steps],
                      'release_below': self.release_below,
                      'normal': dict(self.normal) if self.normal is not None else None})
        elif self.kind == 'schedule':
            d['schedule'] = [{k: v for k, v in e.items() if not k.startswith('_')} for e in self.schedule]
            if self.when:
                d['when'] = self.when
        elif self.kind == 'trim':
            d.update({'signal': self.signal, 'signal_valid': dict(self.signal_valid),
                      'above': self.above, 'below': self.below, 'step': self.step,
                      'min': self.vmin, 'max': self.vmax})
            for k, v in (('gain', self.gain), ('start', self.start)):
                if v is not None:
                    d[k] = v
        else:
            d.update({'when': self.when, 'then': self.then, 'else': self.otherwise})
            if self.release:
                d['release'] = self.release
        if self.off is not None:
            d['off_value'] = self.off
        if self.keep_on_while:
            d['keep_on_while'] = self.keep_on_while
            d['timing']['keep_on_max_s'] = self.timing.keep_on_max_s
        if self.layer:
            d['layer'] = self.layer
        if self.resume_on_boot:
            d['resume_on_boot'] = True
        if self.step_down_margin:
            d['step_down_margin'] = self.step_down_margin
        if self.priority is not None:
            d['priority'] = self.priority
        return d

    def off_value(self) -> Optional[float]:
        """The command parameter's value that means "off" — for the on/off
        timers and the counters: `off_value` when given, else what the rule asks
        for at rest (a condition's `else`, a steps rule's `normal`)."""
        if self.off is not None:
            return self.off
        rest = (self.otherwise or {}).get('params') if self.kind == 'condition' and isinstance(self.otherwise, dict) \
            else ((self.normal or {}) if self.kind == 'steps' else None)
        return _f(self.numbers(rest).get(self.param))

    def output_values(self) -> List[float]:
        """The values of its parameter this rule itself can ask for — its steps
        and `normal`, a condition's `then`/`else`, a schedule's entries, plus
        its fixed `params` (merged under every want), its stale value,
        `off_value` and the command's safe value. A trim rule
        asks for a continuum: none."""
        if self.kind == 'trim':
            return []
        p = self.param
        out = [self.off, _f(self.numbers(self.safe_params).get(p)), _f(self.numbers(self.params).get(p))]
        if not isinstance(self.on_stale, str):
            out.append(_f(self.on_stale))
        out += [s.value for s in self.steps] + [_f(self.numbers(self.normal).get(p))]
        for o in (self.then, self.otherwise):
            if isinstance(o, dict) and isinstance(o.get('params'), dict):
                out.append(_f(self.numbers(o['params']).get(p)))
        for e in self.schedule:
            out.append(_f(self.numbers(e.get('params')).get(p)) if 'params' in e else _f(e.get('value')))
        return [v for v in out if v is not None]

    def readback_tolerance(self, tolerance: float, allowed: Optional[list] = None) -> float:
        """How far a read-back may sit from the want and still count as "the
        device holds it" when the command declares no verify tolerance
        (RULE-TOL-1, ADR-0055): the default, never as wide as half the gap
        between two values the rule (or the parameter's allowed set) can ask
        for. A declared tolerance is the device's resolution and is kept. A 0/1 command under the
        default 1.0 read every want as already held — an armed on/off rule
        never sent anything."""
        vals = sorted(set(self.output_values() + [v for v in (_f(x) for x in (allowed or [])) if v is not None]))
        gaps = [b - a for a, b in zip(vals, vals[1:])]
        return min(tolerance, min(gaps) / 2) if gaps else tolerance


def _f(x, default=None):
    """A finite float, or ``default`` — NaN and ±inf are not setpoints,
    thresholds or clamps (F-30, 3.83.0)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


class Unlike(str):
    """What a device holds when no value of the rule's parameter is written like that: known, read,
    and not what the rule wants. Its text says which register holds what."""


def _num(x: Any) -> Optional[float]:
    """A read-back as a number, or None — a state register decoded to text
    ("On") that the runtime could not map back to its code is not a number,
    and must not be compared as one."""
    if isinstance(x, bool):
        return float(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _on_stale(v: Any) -> Any:
    """'hold' | 'safe' | a float (the value to ask for while the signal is stale)."""
    if isinstance(v, bool) or v is None:
        return 'hold'
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else str(v)   # 'inf'/'nan' fail validation
    t = str(v).strip()
    if re.fullmatch(r'-?\d+(\.\d+)?', t):
        return float(t)
    return t or 'hold'


# ── the opt-in tuning keys (ADR-0012) ────────────────────────────────────────
# Read by total functions: whatever a hand-edited rules.yaml holds, a bad value
# is OFF and never an exception -- load() parses every rule, and one raising
# parser would take every armed rule down (SR-M1 class). They are judged only
# on API saves (tuning_errors, ADR-0006).
TUNING_TIMING_KEYS = ('boot_wait_s', 'urgent_retries', 'step_down_hold_s')
TUNING_RULE_KEYS = ('resume_on_boot', 'step_down_margin')
BOOT_WAIT_MAX_S = 600.0
STEP_DOWN_HOLD_MAX_S = 3600.0
URGENT_RETRIES_MAX = 5
URGENT_RETRY_GAP_S = 5.0          # a resend of an urgent want, at the earliest
KEEP_ON_MAX_S = 1200.0             # keep_on_while without its own limit (ADR-0086)
PROVE_WAIT_S = 30.0                # a value read back waits this long for the rest of its command to be read
KEEP_GRACE_S = 30.0                # a condition that did not hold for this long is over
HOLD_TAG = 'quickhold:'          # a pause a switch asked for: it has no lease, and ends at its time (ADR-0082)
# a channel's pace that keeps a rule's drift from being corrected longer than
# this is said: on the rule's state, the listing and the status page (ADR-0022)
DRIFT_HELD_WARN_S = 300.0
# a channel's pace: what makes the referee hold a write by time (ADR-0019)
PACE_KEYS = ('min_interval_s', 'min_on_s', 'min_off_s', 'max_starts_per_h')


def _is_steps(raw: Dict) -> bool:
    return raw.get('kind', 'steps') in (None, '', 'steps')


def _tuning_num(x: Any, hi: float) -> float:
    """A number in [0, hi], else 0 (off): a bool, text, a list, NaN, an
    infinity, a negative or a value over the bound is off."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return 0.0
    v = float(x)
    return v if math.isfinite(v) and 0.0 <= v <= hi else 0.0


def _tuning_parse(raw: Dict, t: Any) -> Dict[str, Any]:
    steps = _is_steps(raw)
    if not steps or not isinstance(t, dict):
        t = {}
    retries = _tuning_num(t.get('urgent_retries'), URGENT_RETRIES_MAX)
    return {'boot_wait_s': _tuning_num(t.get('boot_wait_s'), BOOT_WAIT_MAX_S),
            'urgent_retries': int(retries) if retries == int(retries) else 0,
            'resume_on_boot': steps and raw.get('resume_on_boot') is True,
            'step_down_hold_s': _tuning_num(t.get('step_down_hold_s'), STEP_DOWN_HOLD_MAX_S),
            'step_down_margin': _tuning_num(raw.get('step_down_margin'), _margin_max(raw)) if steps else 0.0}


def _margin_max(raw: Dict) -> float:
    """The largest step_down_margin a steps rule may take: its highest step
    minus release_below (inf when those are not readable — validate_rule_def
    says what is wrong with them)."""
    steps = raw.get('steps') if isinstance(raw.get('steps'), list) else []
    ats = [_f(s.get('at')) for s in steps if isinstance(s, dict)]
    ats = [a for a in ats if a is not None]
    rb = _f(raw.get('release_below'))
    return max(0.0, max(ats) - rb) if ats and rb is not None else math.inf


def _bad_num(v: Any, hi: float, whole: bool = False) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return True
    f = float(v)
    return not math.isfinite(f) or not 0 <= f <= hi or (whole and f != int(f))


def tuning_errors(raw: Dict) -> List[str]:
    """The opt-in keys, judged on an API save (never at load, ADR-0006): a
    key only a steps rule has, a value out of range, a wrong type."""
    raw = raw or {}
    t = raw.get('timing') if isinstance(raw.get('timing'), dict) else {}
    present = [f'timing.{k}' for k in TUNING_TIMING_KEYS if k in t] + [k for k in TUNING_RULE_KEYS if k in raw]
    if not present:
        return []
    if not _is_steps(raw):
        return [f'{k}: only a steps rule has it' for k in present]
    errs = []
    if 'boot_wait_s' in t and _bad_num(t['boot_wait_s'], BOOT_WAIT_MAX_S):
        errs.append(f'timing.boot_wait_s: seconds from 0 to {BOOT_WAIT_MAX_S:g}')
    if 'urgent_retries' in t and _bad_num(t['urgent_retries'], URGENT_RETRIES_MAX, whole=True):
        errs.append(f'timing.urgent_retries: a whole number from 0 to {URGENT_RETRIES_MAX}')
    if 'resume_on_boot' in raw and not isinstance(raw.get('resume_on_boot'), bool):
        errs.append('resume_on_boot: true or false')
    if 'step_down_hold_s' in t and _bad_num(t['step_down_hold_s'], STEP_DOWN_HOLD_MAX_S):
        errs.append(f'timing.step_down_hold_s: seconds from 0 to {STEP_DOWN_HOLD_MAX_S:g}')
    if 'step_down_margin' in raw and _bad_num(raw['step_down_margin'], _margin_max(raw)):
        errs.append(f'step_down_margin: a number from 0 to {_margin_max(raw):g} '
                    f'(the highest step minus release_below)')
    return errs


def tuning_of(raw: Optional[Dict]) -> Dict[str, Any]:
    """The tuning keys as written (for "did this save change them"): a key
    present but off still differs from a key absent, so a save can remove it."""
    raw = raw or {}
    t = raw.get('timing') if isinstance(raw.get('timing'), dict) else {}
    out = {f'timing.{k}': t[k] for k in TUNING_TIMING_KEYS if k in t}
    out.update({k: raw[k] for k in TUNING_RULE_KEYS if k in raw})
    return out


def _canon(v: Any) -> Any:
    """A raw value as a save compares it: mappings by key, 10.0 == 10."""
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0]))}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def same_definition(a: Optional[Dict], b: Optional[Dict]) -> bool:
    """Whether a save of ``b`` over ``a`` changes nothing at all (ADR-0051):
    what the runtime reads (its parsed form and the tuning keys as written)
    AND every other key as written — a `description`, a schedule entry's own
    note. ``mode``/``enabled`` are compared as the rule reads them, so an
    absent ``enabled`` equals ``enabled: true``."""
    if a is None or b is None:
        return False
    pa, pb = parse_rule_def(a), parse_rule_def(b)
    if pa.to_dict() != pb.to_dict() or tuning_of(a) != tuning_of(b):
        return False
    norm = lambda raw, p: _canon({**raw, 'mode': p.mode, 'enabled': p.enabled})   # noqa: E731
    return norm(a, pa) == norm(b, pb)


def parse_rule_def(raw: Dict) -> RuleDef:
    """A definition from YAML/JSON. Lenient on types (validate_rule_def is the
    judge); missing fields take their defaults."""
    raw = raw or {}
    # a timing that is not a mapping is refused by validate_rule_def; here it
    # must not raise — load() parses every rule, an exception took them all down
    t = raw.get('timing') if isinstance(raw.get('timing'), dict) else {}
    tune = _tuning_parse(raw, t)
    timing = Timing(every_s=_f(t.get('every_s'), 2.0), debounce=int(_f(t.get('debounce'), 3)),
                    min_interval_s=_f(t.get('min_interval_s'), 30.0), reassert_s=_f(t.get('reassert_s'), 120.0),
                    for_s=_f(t.get('for_s'), 0.0), min_on_s=_f(t.get('min_on_s'), 0.0),
                    min_off_s=_f(t.get('min_off_s'), 0.0), max_on_s=_f(t.get('max_on_s'), 0.0),
                    max_starts_per_h=int(_f(t.get('max_starts_per_h'), 0)), off_for_s=_f(t.get('off_for_s')),
                    keep_on_max_s=_f(t.get('keep_on_max_s'), KEEP_ON_MAX_S),
                    boot_wait_s=tune['boot_wait_s'], urgent_retries=tune['urgent_retries'],
                    step_down_hold_s=tune['step_down_hold_s'])
    steps = []
    for s in raw.get('steps') or []:
        s = s or {}
        steps.append(Step(at=_f(s.get('at'), 0.0), value=_f(s.get('value'), 0.0),
                          label=str(s.get('label', '') or ''), fast=bool(s.get('fast', False))))
    steps.sort(key=lambda s: s.at)
    for i, s in enumerate(steps):
        if not s.label:
            s.label = f'step {i + 1}'
    return RuleDef(
        id=str(raw.get('id', '') or ''), label=str(raw.get('label', '') or ''),
        enabled=raw.get('enabled', True) is True, mode=str(raw.get('mode', 'shadow') or 'shadow'),
        target=dict(raw.get('target') or {}), kind=str(raw.get('kind', 'steps') or 'steps'),
        signal=str(raw.get('signal', '') or ''), signal_valid=dict(raw.get('signal_valid') or {}),
        signal_unit=str(raw.get('signal_unit', '') or '').strip(),
        stale_after_s=_f(raw.get('stale_after_s'), 60.0), steps=steps,
        release_below=_f(raw.get('release_below')),
        normal=None if ('normal' in raw and raw.get('normal') is None) else dict(raw.get('normal') or {}),
        layer=str(raw.get('layer', '') or ''),
        priority=int(_f(raw.get('priority'))) if _f(raw.get('priority')) is not None else None,
        params=dict(raw.get('params') or {}), when=str(raw.get('when', '') or ''),
        release=str(raw.get('release', '') or ''),
        keep_on_while=str(raw.get('keep_on_while', '') or '').strip(),
        then=raw.get('then'), otherwise=raw.get('else'), timing=timing,
        above=_f(raw.get('above')), below=_f(raw.get('below')), step=_f(raw.get('step')),
        gain=_f(raw.get('gain')), vmin=_f(raw.get('min')), vmax=_f(raw.get('max')),
        start=_f(raw.get('start')), off=_f(raw.get('off_value')),
        schedule=_schedule_entries(raw.get('schedule')),
        on_stale=_on_stale(raw.get('on_stale', 'hold')),
        on_disable=str(raw.get('on_disable', 'safe') or 'safe'),
        resume_on_boot=tune['resume_on_boot'],
        step_down_margin=tune['step_down_margin'],
        param=str((raw.get('target') or {}).get('param', 'value') or 'value'),
    )


def validate_rule_def(raw: Dict, *, validate_expr=None) -> List[str]:
    """Structural errors, in words. ``validate_expr(expr) -> error or None``
    lets the caller plug the expression grammar in (kept out of here so the
    engine has no dependency on the store)."""
    errors: List[str] = []
    if not isinstance(raw, dict):
        return ['a rule must be an object']
    t0 = raw.get('timing')
    # (the timing's keys only when it IS a mapping: `for k in (x or {}) if …`
    # filtered the keys, not the mapping — `timing: true` raised, and load()
    # validates every rule, so one such line took every rule down)
    if any(isinstance(k, bool) for k in raw) or any(isinstance(k, bool) for k in (t0 if isinstance(t0, dict) else {})):
        # YAML 1.1 reads a bare on/off/yes/no as a boolean: `off: 0` arrives
        # as {False: 0} and the field would be silently lost
        errors.append("a key reads as true/false: YAML turns a bare `off`, `on`, `yes` or `no` into a "
                      "boolean — write `off_value` (or quote the key)")
    rid = str(raw.get('id', '') or '')
    if not _ID_RE.match(rid):
        errors.append("id: use a-z 0-9 - _ (1-48 chars, starts with a letter)")
    if not isinstance(raw.get('enabled', True), bool):
        errors.append("enabled: true or false")
    if raw.get('mode', 'shadow') not in MODES:
        errors.append(f"mode: one of {', '.join(MODES)}")
    kind = raw.get('kind', 'steps')
    if kind not in KINDS:
        errors.append(f"kind: one of {', '.join(KINDS)}")
    tgt = raw.get('target') or {}
    if not isinstance(tgt, dict) or not tgt.get('command'):
        errors.append("target.command: required")
    if isinstance(tgt, dict) and not (tgt.get('device') or (tgt.get('endpoint') and tgt.get('group'))):
        errors.append("target: a device, or an endpoint and a group")
    _os = raw.get('on_stale', 'hold')
    if not (_os in ON_STALE
            or (isinstance(_os, (int, float)) and not isinstance(_os, bool) and math.isfinite(_os))
            or (isinstance(_os, str) and re.fullmatch(r'-?\d+(\.\d+)?', _os.strip() or 'x'))):
        errors.append(f"on_stale: one of {', '.join(ON_STALE)}, or a number (the value to ask for while stale)")
    if raw.get('on_disable', 'safe') not in ON_DISABLE:
        errors.append(f"on_disable: one of {', '.join(ON_DISABLE)}")
    su = raw.get('signal_unit')
    if su is not None and (not isinstance(su, str) or len(su) > 40):
        errors.append("signal_unit: a short text, at most 40 characters (\"W under the cap\")")
    t = raw.get('timing') or {}
    if not isinstance(t, dict):
        errors.append("timing: must be an object")
        t = {}
    if _f(t.get('every_s', 2)) is None or not (0.5 <= _f(t.get('every_s', 2)) <= 3600):
        errors.append("timing.every_s: 0.5..3600 seconds")
    if _f(t.get('debounce', 3)) is None or not (1 <= _f(t.get('debounce', 3)) <= 100):
        errors.append("timing.debounce: 1..100 samples")
    if _f(t.get('min_interval_s', 30)) is None or not (0 <= _f(t.get('min_interval_s', 30)) <= 86400):
        errors.append("timing.min_interval_s: 0..86400 seconds")
    if _f(t.get('reassert_s', 120)) is None or not (0 <= _f(t.get('reassert_s', 120)) <= 86400):
        errors.append("timing.reassert_s: 0..86400 seconds (0 = never)")
    if _f(raw.get('stale_after_s', 60)) is None or not (1 <= _f(raw.get('stale_after_s', 60)) <= 86400):
        errors.append("stale_after_s: 1..86400 seconds")
    if t.get('off_for_s') is not None:
        probe = parse_rule_def(raw) if isinstance(raw.get('timing'), dict) else None
        if raw.get('kind') == 'trim':
            errors.append("timing.off_for_s: not for a trim rule")
        elif probe is not None and probe.off_value() is None:
            errors.append("timing.off_for_s: needs the value that means off — set `off_value` "
                          "(a condition takes its `else`, a steps rule its `normal`)")
    for k in ('for_s', 'off_for_s', 'min_on_s', 'min_off_s', 'max_on_s'):
        if t.get(k) is not None and (_f(t.get(k)) is None or not (0 <= _f(t.get(k)) <= 7 * 86400)):
            errors.append(f"timing.{k}: 0..604800 seconds (0 = off)")
    if t.get('max_starts_per_h') is not None and (_f(t.get('max_starts_per_h')) is None
                                                   or not (0 <= _f(t.get('max_starts_per_h')) <= 3600)):
        errors.append("timing.max_starts_per_h: 0..3600 (0 = no limit)")
    keep, kmax = str(raw.get('keep_on_while') or '').strip(), t.get('keep_on_max_s')
    if keep:
        e = validate_expr(keep) if validate_expr else None
        if e:
            errors.append(f"keep_on_while: {e}")
        probe = parse_rule_def(raw) if isinstance(raw.get('timing', {}), dict) else None
        if probe is not None and probe.off_value() is None:
            errors.append("keep_on_while: needs the value that means off — set `off_value` "
                          "(a condition takes its `else`, a steps rule its `normal`)")
    if kmax is not None and (_f(kmax) is None or isinstance(kmax, bool) or not 60 <= _f(kmax) <= 7200):
        errors.append("timing.keep_on_max_s: 60..7200 seconds (a target is never kept on without an end)")
    if raw.get('layer') not in (None, '') and raw.get('layer') not in LAYERS:
        errors.append(f"layer: one of {', '.join(LAYERS)}")
    if raw.get('priority') is not None and (_f(raw.get('priority')) is None or isinstance(raw.get('priority'), bool)
                                            or not 0 <= _f(raw.get('priority')) <= 100):
        errors.append("priority: 0..100 (the higher wins the target)")
    if raw.get('off_value') is not None and _f(raw.get('off_value')) is None:
        errors.append("off_value: a number (the value that means off)")
    if any(_f(t.get(k)) for k in ('min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h')):
        probe = parse_rule_def(raw) if isinstance(raw.get('timing'), dict) else None
        if probe is not None and probe.off_value() is None:
            errors.append("off_value: the on/off timers need the value that means off — set `off_value` "
                          "(a condition takes its `else`, a steps rule its `normal`)")
        if _f(t.get('max_on_s')) and not _f(t.get('min_off_s')):
            errors.append("timing.min_off_s: max_on_s rests the target for min_off_s — give it a rest (> 0)")
        if _f(t.get('max_on_s')) and _f(t.get('min_on_s')) and _f(t.get('max_on_s')) <= _f(t.get('min_on_s')):
            errors.append("timing.max_on_s: must be over min_on_s")
    if kind in ('steps', 'trim'):
        if not str(raw.get('signal', '') or '').strip():
            errors.append(f"signal: required for a {kind} rule")
        elif validate_expr:
            e = validate_expr(raw['signal'])
            if e:
                errors.append(f"signal: {e}")
        sv = raw.get('signal_valid')
        if sv is not None and (not isinstance(sv, dict) or any(_f(sv.get(k)) is None for k in sv)
                               or any(k not in ('min', 'max', 'max_step') for k in sv)):
            errors.append("signal_valid: {min, max, max_step} numbers")
        elif sv and _f(sv.get('max_step')) is not None and _f(sv.get('max_step')) <= 0:
            errors.append("signal_valid.max_step: the largest plausible change between two samples, > 0")
    if kind == 'trim':
        errors.extend(_trim_errors(raw))
    elif kind == 'schedule':
        errors.extend(_schedule_errors(raw, validate_expr))
    elif kind == 'steps':
        steps = raw.get('steps')
        if not isinstance(steps, list) or not steps:
            errors.append("steps: at least one step")
        else:
            ats = []
            for i, s in enumerate(steps):
                if not isinstance(s, dict) or _f(s.get('at')) is None or _f(s.get('value')) is None:
                    errors.append(f"steps[{i}]: needs a numeric `at` and `value`")
                    continue
                ats.append(_f(s['at']))
            if len(set(ats)) != len(ats):
                errors.append("steps: two steps share the same `at`")
            rb = _f(raw.get('release_below'))
            if rb is None:
                errors.append("release_below: required (the signal must fall under it to return to normal)")
            elif ats and rb > min(ats):
                errors.append(f"release_below: must be at or under the first step ({min(ats):g})")
        if not ('normal' in raw and raw.get('normal') is None) and (not isinstance(raw.get('normal'), dict)
                                                                      or not raw.get('normal')):
            errors.append("normal: the parameters asked for when no step matches (e.g. {value: 100}), "
                          "or null for no opinion (a lower layer drives the target meanwhile)")
    else:
        if not str(raw.get('when', '') or '').strip():
            errors.append("when: required for a condition rule")
        elif validate_expr:
            e = validate_expr(raw['when'])
            if e:
                errors.append(f"when: {e}")
        if str(raw.get('release', '') or '').strip() and validate_expr:
            e = validate_expr(raw['release'])
            if e:
                errors.append(f"release: {e}")
        for k in ('then', 'else'):
            v = raw.get(k)
            if v is not None and (not isinstance(v, dict) or not isinstance(v.get('params', {}), dict)):
                errors.append(f"{k}: null or {{params: {{...}}}}")
        if raw.get('then') is None and raw.get('else') is None:
            errors.append("then/else: at least one outcome")
    if raw.get('params') is not None and not isinstance(raw.get('params'), dict):
        errors.append("params: an object")
    return errors


def _days_of(v) -> Optional[List[int]]:
    """[1..7] from a list of numbers or names, "1-5", "Mon-Fri" or "all"; None if unreadable."""
    if v is None or v == 'all':
        return list(range(1, 8))
    names = {d.lower(): i + 1 for i, d in enumerate(DAYS)}

    def one(x):
        if isinstance(x, bool):
            return None
        if isinstance(x, int):
            return x if 1 <= x <= 7 else None
        return names.get(str(x).strip().lower()[:3]) or (int(x) if str(x).strip().isdigit() and 1 <= int(x) <= 7 else None)
    if isinstance(v, str):
        out = []
        for part in v.split(','):
            if '-' in part:
                a, b = (one(x) for x in part.split('-', 1))
                if a is None or b is None or b < a:
                    return None
                out.extend(range(a, b + 1))
            elif part.strip():
                d = one(part)
                if d is None:
                    return None
                out.append(d)
        return sorted(set(out)) or None
    if isinstance(v, list):
        out = [one(x) for x in v]
        return None if (not out or any(d is None for d in out)) else sorted(set(out))
    return None


def _schedule_entries(raw) -> List[Dict[str, Any]]:
    out = []
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        days = _days_of(e.get('days'))
        try:
            hours = clock.hours_of(e.get('at'))
        except (ValueError, TypeError, AttributeError):
            continue
        if days is None or hours >= 24:
            continue
        ent = {'days': days, 'at': str(e.get('at')).strip()}
        if isinstance(e.get('params'), dict):
            ent['params'] = dict(e['params'])
        else:
            ent['value'] = _f(e.get('value'))
        if e.get('label'):
            ent['label'] = str(e['label'])
        ent['_h'] = hours
        out.append(ent)
    return out


def days_text(days: List[int]) -> str:
    """[1, 2, 3, 4, 5] → "Mon-Fri"; all seven → "every day"."""
    if days == list(range(1, 8)):
        return 'every day'
    runs, start = [], None
    for i, d in enumerate(days):
        if start is None:
            start = d
        if i + 1 == len(days) or days[i + 1] != d + 1:
            runs.append(DAYS[start - 1] if start == d else f'{DAYS[start - 1]}-{DAYS[d - 1]}')
            start = None
    return ','.join(runs)


def current_entry(entries: List[Dict[str, Any]], now: datetime) -> Optional[Dict[str, Any]]:
    """The schedule entry in force at ``now`` (local, aware): the latest one
    whose day and time have been reached, looking back up to a week."""
    best, best_at = None, None
    for back in range(8):
        day = now - timedelta(days=back)
        for e in entries:
            if day.isoweekday() not in e['days']:
                continue
            h, m = divmod(int(round(e['_h'] * 60)), 60)
            at = day.replace(hour=h, minute=m, second=0, microsecond=0)
            # reached by the clock on the wall, or by the time that passed: in the hour the clock repeats in
            # autumn, what was reached once stays reached
            reached = at <= now or at.replace(fold=0).timestamp() <= now.timestamp()
            if reached and (best_at is None or at > best_at):
                best, best_at = e, at
        if best is not None:
            break                                    # any entry further back is older
    return best


def _schedule_errors(raw: Dict, validate_expr) -> List[str]:
    errors: List[str] = []
    entries = raw.get('schedule')
    if not isinstance(entries, list) or not entries:
        return ["schedule: at least one entry {days, at, value}"]
    if len(entries) > 100:
        errors.append("schedule: at most 100 entries")
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            errors.append(f"schedule[{i}]: an object {{days, at, value}}")
            continue
        if _days_of(e.get('days')) is None:
            errors.append(f"schedule[{i}].days: 1-7 (1 = Monday), names (Mon-Fri), a list, or all")
        try:
            if clock.hours_of(e.get('at')) >= 24:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            errors.append(f"schedule[{i}].at: a time of day \"HH:MM\", 00:00-23:59")
        if isinstance(e.get('params'), dict):
            if not e['params']:
                errors.append(f"schedule[{i}].params: at least one parameter")
        elif _f(e.get('value')) is None and not ('value' in e and e.get('value') is None):
            errors.append(f"schedule[{i}]: a numeric `value` (or `params`, or `value: null` for no opinion)")
    if str(raw.get('when', '') or '').strip():
        if validate_expr:
            e = validate_expr(raw['when'])
            if e:
                errors.append(f"when: {e}")
        if _f(raw.get('off_value')) is None:
            errors.append("off_value: a schedule with `when` asks for it while `when` is false")
    return errors


def _trim_errors(raw: Dict) -> List[str]:
    """A trim rule's own fields: a band, a step, the limits."""
    errors: List[str] = []
    num = {k: _f(raw.get(k)) for k in ('above', 'below', 'step', 'gain', 'min', 'max', 'start', 'off_value')}
    for k in ('above', 'below', 'step', 'min', 'max'):
        if num[k] is None:
            errors.append(f"{k}: a number, required for a trim rule")
    for k in ('gain', 'start', 'off_value'):
        if raw.get(k) is not None and num[k] is None:
            errors.append(f"{k}: a number")
    if num['above'] is not None and num['below'] is not None and num['below'] >= num['above']:
        errors.append("below: must be under above (between the two the rule holds — the dead band)")
    if num['step'] is not None and num['step'] <= 0:
        errors.append("step: the largest change in one adjustment, > 0")
    if num['gain'] is not None and num['gain'] <= 0:
        errors.append("gain: > 0 (value units per signal unit past the threshold)")
    if num['min'] is not None and num['max'] is not None:
        if num['min'] >= num['max']:
            errors.append("min: must be under max")
        if num['start'] is not None and not (num['min'] <= num['start'] <= num['max']):
            errors.append("start: within min..max")
        if num['off_value'] is not None and num['off_value'] >= num['min']:
            errors.append("off_value: under min (what the rule asks for below the lowest working value, e.g. 0 = stop)")
    return errors


# ── the state machine ────────────────────────────────────────────────────────

@dataclass
class Decision:
    """One evaluation's outcome. ``action`` is what the runtime does:
    run / reassert (a command), shadow (would have), hold, stale, idle,
    ignored, sweep (ask for a read-back)."""
    ts: float
    action: str
    reason: str
    state: str
    signal: Any = None
    want: Optional[Dict[str, Any]] = None
    actual: Any = None
    changed: bool = False                    # state or want changed this tick

    def to_dict(self) -> Dict:
        return {'ts': round(self.ts, 3), 'action': self.action, 'reason': self.reason, 'state': self.state,
                'signal': self.signal, 'want': self.want, 'actual': self.actual, 'changed': self.changed}


class RuleState:
    """The live state of one rule on one target unit. Feed it samples; it
    answers Decisions. Its clock is the ``now`` you pass."""

    def __init__(self, rule: RuleDef):
        self.rule = rule
        self.state: str = NORMAL
        self.want: Optional[Dict[str, Any]] = None      # what the rule asks for
        self.since: Optional[float] = None
        self.commanded: Optional[Dict[str, Any]] = None  # the last want sent (or would-have in shadow)
        # the device answered `commanded` (or read it back): a release may
        # trust it — a sent want can fail, and a shadow one never left
        self.confirmed: bool = False
        self.last_cmd_ts: Optional[float] = None
        self.pending: bool = False                       # a want not yet sent (rate limit)
        # interval-clock instant before which a read-back cannot show what the
        # rule last wrote (RULE-RB-1): the runtime raises it while the rule's
        # write is in flight and when its answer comes back. Never mirrored —
        # last_cmd_ts (mirrored) is the floor a partner keeps
        self.readback_floor: Optional[float] = None
        self._deb_target: Optional[tuple] = None
        self._deb_count: int = 0
        self.last_valid_ts: Optional[float] = None
        self.last_signal: Any = None
        self.ignored: int = 0
        self.stale_since: Optional[float] = None
        self.clamp: Optional[Dict[str, float]] = None    # {max, expires_at}
        # a ceiling cut the want outside a decision: to be said with the next act (CLAMP-1); and, for a
        # trim, what it cut: (clamp, want, value, pending, commanded, the cut want), never mirrored
        self._cut_now: bool = False
        self._before_cut: Optional[tuple] = None
        self._refused: Optional[Dict[str, Any]] = None   # the want of a trim that its command does not take
        self._read_new = False                           # this evaluation's read-back is from after the last send
        self.paused_until: Optional[float] = None        # override by another face
        self.paused_by: Optional[str] = None             # the run (a sequence, a quick action) it ends with
        self.paused_before: Optional[tuple] = None       # what that run found: (until, by[, what was under it])
        self.failures: int = 0
        self.drift_since: Optional[float] = None
        self._pre_stale: Optional[tuple] = None          # (state, want) to return to
        self._base: Optional[Dict[str, Any]] = None      # the last desired base params (pre clamp)
        # plausibility guard (signal_valid.max_step): the last accepted sample,
        # the sample held as suspect, and the identity of the sample last seen
        self._accepted: Optional[float] = None
        self._suspect: Optional[float] = None
        self._suspect_reason: str = ''
        self._accepted_in: Dict[str, Tuple[Any, Optional[float]]] = {}     # the inputs of each, for `_guard`
        self._suspect_in: Dict[str, Tuple[Any, Optional[float]]] = {}
        self._sample_ts: Optional[float] = None
        self._deb_sample_ts: Optional[float] = None      # the sample the debounce last counted
        self.guarded: int = 0                            # samples held by the guard
        # display/absolute-time clock for this evaluation (see evaluate():
        # `now` measures intervals, `_wall` stamps Decisions and compares the
        # wall-persisted absolutes paused_until / clamp.expires_at)
        self._wall: float = 0.0
        # the current want came from a `fast` step or an on_stale safe value —
        # the emergency path is exempt from the min_interval rate limit
        self._urgent: bool = False
        # trim: the value it is at, the direction being debounced and its count
        self._trim: Optional[float] = None
        self._trim_dir: int = 0
        self._trim_count: int = 0
        self._trim_since: Optional[float] = None
        # a group's trim moves as one: every unit but the first follows the
        # first one's value (the runtime sets this each tick; never mirrored)
        self.leader: Optional['RuleState'] = None
        self._deb_since: Optional[float] = None          # when the debounced want was first seen (for_s)
        # on/off: when the target was last started / stopped, the starts of the
        # last hour, a forced rest (max_on_s) and the counters
        self.on_since: Optional[float] = None
        self.off_since: Optional[float] = None
        self._starts: deque = deque()
        self._rest_until: Optional[float] = None
        self.on_today_s: float = 0.0
        self.on_total_s: float = 0.0
        self.starts_today: int = 0
        self.day: Optional[str] = None
        self._acc_ts: Optional[float] = None
        # a forced want for a while ("run for an hour"): {params, until (wall)}
        self.forced: Optional[Dict[str, Any]] = None
        # the channel's referee (rules phase 3), set by the runtime:
        # gate(want, urgent) -> None | ('yield', why, winner) | ('hold', why, '')
        self.gate: Optional[Any] = None
        # after a switch's pause (ADR-0082 D), never mirrored: the channel's on/off as the runtime gives it,
        # what it was found at (until this rule writes), and what is still to be done
        self.channel: Optional[Any] = None
        self.after_hold: bool = False
        self._was_paused: bool = False                 # by anybody, at the last evaluation
        self._found_on: Optional[bool] = None
        self._ask_again: bool = False
        self._switched: Optional[tuple] = None          # (on, since) by the value the switch wrote
        self.holds: Optional[Any] = None            # (want) -> False: another register of the command disagrees
        self.proves: Optional[Any] = None           # (want) -> True: every register of the command says it is held; None: not read
        self._unproven_since: Optional[float] = None
        self._dated: bool = False                   # this tick's read-back has an age, also where it is not handed on
        self.yielding_to: Optional[str] = None
        # keep_on_while (ADR-0086): its answer for this tick, set by the runtime (None: not known now); whether it
        # counts as holding, since when it did not, since when a stop has waited, and whether one waits now
        self.keep: Optional[bool] = None
        self.kept_on: bool = False
        self._keep_holds: bool = False
        self._keep_gap: Optional[float] = None
        self._kept_since: Optional[float] = None
        # opt-in boot and urgent-retry state (ADR-0012) — never mirrored: a
        # partner that takes over starts its own boot window
        self._born: Optional[float] = None               # interval clock of the first evaluation
        self._boot_unknown: bool = False                 # dead band after a restart, no read-back yet
        self._sent_urgent: bool = False                  # the last send carried an urgent want
        self._sent_want: Optional[Dict[str, Any]] = None
        self._urgent_resends: int = 0                    # resends of that want so far
        self._urgent_retry: bool = False                 # the pending want is a resend
        # step-down hysteresis (OV-STEPDOWN-1), never mirrored: the last
        # sample at or over the current step's threshold minus the margin, and
        # the step it was judged for (a partner, a new step: "now")
        self._confirm_mono: Optional[float] = None
        self._confirm_step: Optional[int] = None
        # every send is numbered, and keeps what it changed: a write the
        # gateway drops at the head of the bus (paused, yielded, held) is taken
        # back — but only while no later send owns the state (ADR-0021 D4)
        self.send_no: int = 0
        self._last_undo: Optional[Dict[str, Any]] = None
        # the channel's pace holds a reassert (ADR-0022 D1) — set by the
        # runtime each tick (a pace on the channel);
        # a bare state keeps 3.94's behaviour. Never mirrored
        self.pace_reassert: bool = False
        # how long the current drift has been held by the channel's pace, and
        # how many drifts were held longer than DRIFT_HELD_WARN_S (starvation)
        self.drift_held_s: Optional[float] = None
        self.drift_held_long: int = 0
        self._drift_held_since: Optional[float] = None
        self._drift_tick: bool = False             # this tick is in the drift branch

    # ── to a partner gateway (high availability) ──
    # Instants on the monotonic clock (this process's own) travel as ages,
    # seconds before the export; wall-clock and plain fields as they are. The
    # sample-identity stamps stay behind: the partner treats its next sample as
    # new rather than compare two processes' clocks.
    MIRROR_MONO = ('last_cmd_ts', 'last_valid_ts', 'stale_since', 'drift_since', '_deb_since', '_trim_since',
                   'on_since', 'off_since', '_rest_until', '_acc_ts')
    MIRROR_PLAIN = ('state', 'want', 'since', 'commanded', 'pending', '_deb_target', '_deb_count', 'last_signal',
                    'ignored', 'clamp', 'paused_until', 'failures', '_pre_stale', '_base', '_accepted', '_suspect',
                    '_suspect_reason', 'guarded', '_urgent', '_trim', '_trim_dir', '_trim_count', 'on_today_s',
                    'on_total_s', 'starts_today', 'day', 'forced', 'yielding_to')
    _MIRROR_TUPLES = ('_deb_target', '_pre_stale')

    def export_mirror(self, now: float) -> Dict[str, Any]:
        d = {k: getattr(self, k) for k in self.MIRROR_PLAIN}
        for k in self._MIRROR_TUPLES:
            if d[k] is not None:
                d[k] = list(d[k])
        d['ages'] = {k: (None if getattr(self, k) is None else now - getattr(self, k)) for k in self.MIRROR_MONO}
        d['starts'] = [now - t for t in self._starts]
        # only for a pause that belongs to a run: every other rule keeps its mirror, key for key
        if self.paused_by or self.paused_before:
            d.update(paused_by=self.paused_by, paused_before=list(self.paused_before) if self.paused_before else None)
        # only around a switch's pause, as above
        if self._keep_holds or self._kept_since is not None:
            d['keep'] = [self._keep_holds, *(None if x is None else now - x for x in (self._keep_gap, self._kept_since))]
        if self.after_hold or self._ask_again or self._found_on is not None or self._switched:
            on, since = self._switched or (None, None)
            d['switch'] = [self.after_hold, self._ask_again, self._found_on, on, None if since is None else now - since]
        return d

    def import_mirror(self, d: Dict[str, Any], now: float) -> None:
        for k in self.MIRROR_PLAIN:
            if k in d:
                v = d[k]
                setattr(self, k, tuple(v) if k in self._MIRROR_TUPLES and isinstance(v, list) else v)
        before = d.get('paused_before')
        self.paused_by, self.paused_before = d.get('paused_by'), tuple(before) if before else None
        self.after_hold, self._ask_again, self._found_on, on, age = d.get('switch') or (False, False, None, None, None)
        self._switched = (on, now - float(age)) if on is not None and age is not None else None
        self._keep_holds, *ages = d.get('keep') or (False, None, None)
        self._keep_gap, self._kept_since = (None if a is None else now - float(a) for a in ages)
        for k, age in (d.get('ages') or {}).items():
            if k in self.MIRROR_MONO:
                setattr(self, k, None if age is None else now - float(age))
        self._starts = deque(now - float(a) for a in (d.get('starts') or []))
        self._sample_ts = self._deb_sample_ts = None

    # ── public knobs ──
    def set_clamp(self, max_value: float, expires_at: Optional[float]) -> None:
        self.clamp = {'max': float(max_value), 'expires_at': expires_at}

    def clear_clamp(self) -> None:
        self.clamp = None

    def note_result(self, ok: bool) -> None:
        self.failures = 0 if ok else self.failures + 1

    def snapshot(self) -> Dict:
        return {'state': self.state, 'want': self.want, 'since': self.since, 'commanded': self.commanded,
                'last_cmd_ts': self.last_cmd_ts, 'pending': self.pending, 'signal': self.last_signal,
                'clamp': dict(self.clamp) if self.clamp else None, 'paused_until': self.paused_until,
                'failures': self.failures, 'ignored': self.ignored, 'guarded': self.guarded,
                'stale_since': self.stale_since, 'forced': dict(self.forced) if self.forced else None,
                'yielding_to': self.yielding_to,
                # only once a pace held a drift (ADR-0022): a rule on a channel
                # without one keeps 3.94's state, key for key
                **({'drift_held_s': None if self.drift_held_s is None else round(self.drift_held_s, 1),
                    'drift_held_long': self.drift_held_long}
                   if (self.drift_held_s is not None or self.drift_held_long) else {}),
                **self.counters()}

    # ── on / off and the counters ──
    def _is_on(self, want: Optional[Dict[str, Any]]) -> Optional[bool]:
        """True / False for a want with a number on the rule's parameter, None
        when the rule has no off value or the want says nothing."""
        off = self.rule.off_value()
        v = _num((want or {}).get(self.rule.param)) if want else None
        if off is None or v is None:
            return None
        return abs(v - off) > 1e-9

    def _was_on(self) -> Optional[bool]:
        """On or off as this rule left it, or as it found it after a switch."""
        return self._found_on if self._found_on is not None else self._is_on(self.commanded)

    def starts_last_h(self, now: float) -> int:
        while self._starts and now - self._starts[0] >= 3600:
            self._starts.popleft()
        return len(self._starts)

    def counters(self) -> Dict[str, Any]:
        return {'run_today_min': int(self.on_today_s // 60), 'run_total_h': round(self.on_total_s / 3600, 2),
                'starts_today': self.starts_today}

    def restore_counters(self, saved: Dict[str, Any], today: Optional[str]) -> None:
        self.on_total_s = float(saved.get('on_total_s') or 0.0)
        if saved.get('day') and saved.get('day') == today:
            self.on_today_s = float(saved.get('on_today_s') or 0.0)
            self.starts_today = int(saved.get('starts_today') or 0)
        self.day = today

    def saved_counters(self) -> Dict[str, Any]:
        if not (self.on_total_s or self.on_today_s or self.starts_today):
            return {}
        return {'on_total_s': round(self.on_total_s, 1), 'on_today_s': round(self.on_today_s, 1),
                'starts_today': self.starts_today, 'day': self.day}

    def _accumulate(self, now: float) -> None:
        """Add the time on since the last evaluation (at most an hour: a
        stopped clock is not run time) and reset "today" at local midnight."""
        day = clock.day_key(self._wall) if self._wall else None
        if day and day != self.day:
            if self.day is not None:
                self.on_today_s, self.starts_today = 0.0, 0
            self.day = day
        if self._acc_ts is not None and self._was_on():
            dt = max(0.0, min(now - self._acc_ts, 3600.0))
            self.on_today_s += dt
            self.on_total_s += dt
        self._acc_ts = now

    def _note_sent(self, now: float, want: Optional[Dict[str, Any]]) -> None:
        was, on = self._was_on(), self._is_on(want)
        if on and was is not True:
            self.on_since, self.off_since = now, None
            self._starts.append(now)
            self.starts_today += 1
        elif on is False and was is not False:
            self.off_since, self.on_since = now, None
        self._found_on = None

    def _keep_track(self, now: float) -> None:
        """Once per evaluation. A condition is over when it did not hold for KEEP_GRACE_S, from the first
        time it did not (its fields are not read in one go: between "about to defrost" and "defrosting"
        neither may be true for a moment); one that is not known counts as one that does not hold.
        The limit runs from the first stop that waited, to the end of the run or until no stop is due."""
        self.kept_on = False
        if self.keep:
            self._keep_holds, self._keep_gap = True, None
        elif self._keep_holds:
            self._keep_gap = now if self._keep_gap is None else self._keep_gap
            if now - self._keep_gap >= KEEP_GRACE_S:
                self._keep_holds, self._keep_gap = False, None
        if self._kept_since is not None:
            t = self.rule.timing
            rest_due = bool(t.max_on_s) and self.on_since is not None and now - self.on_since >= t.max_on_s
            if self._runs(None) is False or not (rest_due or self._is_on(self.want) is False):
                self._kept_since = None

    def _runs(self, actual: Any) -> Optional[bool]:
        """Is the target on, whoever started it: by the channel, else by what this rule left, else by a
        fresh read-back. In shadow the rule's own would-be run comes first."""
        c = self.channel() if self.channel is not None and self.rule.mode == 'armed' else None
        if c is not None and c.on is not None:
            return c.on
        was = self._was_on()
        return was if was is not None or _num(actual) is None else self._is_on({self.rule.param: actual})

    def _keep_on(self, now: float) -> Optional[str]:
        """Why a stop that is due now waits (keep_on_while), or None. Only for a stop the rule itself decides:
        never on the emergency path, never for what a person forces or clamps. It ends by itself."""
        if not self.rule.keep_on_while or not self._keep_holds or self.state == 'forced' or self.emergency_want():
            return None
        if self.clamp is not None and self._is_on(self.want) is False \
                and (self._is_on(self._want_for(self._base)) or self._is_on({self.rule.param: self.clamp['max']}) is False
                     and self.rule.kind == 'trim'):
            return None                              # the ceiling a person set is what stops it
        if self._kept_since is None:
            self._kept_since = now
        left = self.rule.timing.keep_on_max_s - (now - self._kept_since)
        if left <= 0:
            return None
        self.kept_on = True
        return f'kept on: keep_on_while holds — {int(left)} s to go at most before stopping'

    def _least_run(self, now: float) -> float:
        """Seconds of the minimum run time still to go; 0 or less: none."""
        return self.rule.timing.min_on_s - (now - self.on_since) if self.on_since is not None else 0.0

    def _onoff_hold(self, now: float, actual: Any = None) -> Optional[str]:
        """Why a pending start or stop must wait for a timer, or None. ``actual``: a fresh read-back."""
        t = self.rule.timing
        if not t.onoff() and not self.rule.keep_on_while:
            return None
        was, on = self._was_on(), self._is_on(self.want)
        least = self._least_run(now) if was else 0.0
        if on is False and self.rule.keep_on_while and not least > 0:
            # whoever started it, and also after a restart: what runs is what is asked, not what this rule sent
            return self._keep_on(now) if self._runs(actual) else None
        if on is None or was is None or on == was:
            return None
        if not on and least > 0:
            return f'minimum run time — {int(least)} s to go before stopping'
        if on:
            if self._rest_until is not None and now < self._rest_until:
                return f'resting after the maximum run time — {int(self._rest_until - now)} s to go'
            if t.min_off_s and self.off_since is not None and now - self.off_since < t.min_off_s:
                return f'minimum stop time — {int(t.min_off_s - (now - self.off_since))} s to go before starting'
            if t.max_starts_per_h and self.starts_last_h(now) >= t.max_starts_per_h:
                left = int(3600 - (now - self._starts[0]))
                return f'{len(self._starts)} starts in the last hour (max {t.max_starts_per_h}) — {left} s to go'
        return None

    def _rest(self, now: float, signal, actual, kw) -> Optional[Decision]:
        """max_on_s: after that long on, stop and rest min_off_s whatever the
        signal says; while resting, nothing starts it."""
        r, t = self.rule, self.rule.timing
        if self._rest_until is not None and now >= self._rest_until:
            self._rest_until = None
        if self._rest_until is None and t.max_on_s and self.on_since is not None \
                and self._was_on() and now - self.on_since >= t.max_on_s and self._keep_on(now) is None:
            self._rest_until = now + t.min_off_s
            self._trim = None                                    # a trim starts again from the read-back
            self._deb_target, self._deb_count, self._trim_count = None, 0, 0
            self._transition('resting', self._want_for({r.param: r.off_value()}), now)      # never cut (CLAMP-6)
            self._urgent = True                                  # neither the rate limit nor min_on holds a rest
            return self._act(now, None, f'on for {int(t.max_on_s)} s — resting {int(t.min_off_s)} s',
                             signal, actual, changed=True, **kw)
        if self._rest_until is not None:
            if self.pending:
                return self._act(now, None, '', signal, actual, **kw)
            return Decision(self._wall or now, 'hold', f'resting — {int(self._rest_until - now)} s to go',
                            self.state, signal, self.want, actual)
        return None

    # ── helpers ──
    def _want_for(self, base: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if base is None:
            return None
        # merged as written, then named: the parameter's own name wins over an alias, as at save (CLAMP-8)
        return dict(self.rule.numbers({**self.rule.params, **base}))

    def _desired(self, v: float, actual: Any = None) -> tuple:
        """(state, base params) the signal asks for, before clamp and debounce."""
        r = self.rule
        self._boot_unknown = False
        step = None
        for s in r.steps:
            if v >= s.at:
                step = s
        if step is not None:
            return step.label, {r.param: step.value}, step.fast
        if r.release_below is None or v < r.release_below:
            return NORMAL, (dict(r.normal) if r.normal is not None else None), False
        # the dead band between release and the first step: keep what we have
        if self._base is None and self.want is None:
            # nothing decided yet (a gateway restart) — what we "have" is what
            # the device holds: a limit that matches a step is that step,
            # resumed until the signal falls under release_below. Starting
            # from normal dropped a curtailment in the dead band. No
            # read-back yet: wait for a threshold rather than guess.
            held = _num(actual)
            if held is None:
                self._boot_unknown = True
                return NORMAL, None, False
            for s in reversed(r.steps):
                if abs(held - s.value) <= r.tolerance:
                    return s.label, {r.param: s.value}, False
            return NORMAL, (dict(r.normal) if r.normal is not None else None), False
        if self._base is None or self.state == NORMAL:
            return NORMAL, (dict(r.normal) if r.normal is not None else None), False
        return self.state, dict(self._base), False

    # ── step-down hysteresis (OV-STEPDOWN-1, design §2) ──
    def _step_down_on(self) -> bool:
        r = self.rule
        return r.kind == 'steps' and bool(r.step_down_margin or r.timing.step_down_hold_s)

    def _step_index(self, label: Optional[str]) -> int:
        """The index of the step a state is at; -1 for normal (or any state
        that is not a step: stale, forced, resting)."""
        for i, s in enumerate(self.rule.steps):
            if s.label == label:
                return i
        return -1

    def _step_down(self, now: float, v: Optional[float], d_state: str, base, fast) -> tuple:
        """(state, base, fast, down): the desired step with the margin
        applied to a move to a LOWER step. A step up, the release under
        release_below and the dead band are left as they are."""
        r = self.rule
        cur = self._step_index(self.state)
        if cur < 0 or v is None:
            self._confirm_step = None
            return d_state, base, fast, False
        m = r.step_down_margin
        if self._confirm_step != cur or self._confirm_mono is None:
            # a new step (or the keys added mid-episode, a restart, a partner's
            # state): its confirmation starts now — the conservative side
            self._confirm_step, self._confirm_mono = cur, now
        if v >= r.steps[cur].at - m:
            self._confirm_mono = now
        raw = self._step_index(d_state) if d_state != NORMAL else -1
        if raw < 0 or raw >= cur:
            return d_state, base, fast, False
        held = max(i for i in range(cur + 1) if i == raw or r.steps[i].at - m <= v)
        target = max(raw, held)
        s = r.steps[target]
        # a step down is never the emergency path: it waits for the debounce and the hold
        return s.label, {r.param: s.value}, False, target < cur

    def _escalating(self) -> bool:
        """With the step-down keys (design §2, B1): the want is a HIGHER step
        than the one the device was last commanded — exempt from the rate
        limit, so a step up never waits out the window a step down opened."""
        r = self.rule
        if not self._step_down_on() or self.state == STALE:
            return False
        want = self._step_index(self.state)
        if want < 0:
            return False
        sent = _num((self.commanded or {}).get(r.param))
        had = None
        if sent is None or (r.normal is not None and _num(r.normal.get(r.param)) is not None
                            and abs(sent - _num(r.normal.get(r.param))) <= r.tolerance):
            had = -1                                # nothing sent, or normal
        for i, s in enumerate(r.steps):
            if sent is not None and abs(sent - s.value) <= r.tolerance:
                had = i
        # a value no step has (a forced or clamped one): not known to be
        # lower — the rate limit applies, as without the keys
        return had is not None and want > had

    def _truth(self, signal: Any) -> Optional[bool]:
        """A condition's answer. With ``release`` the signal is
        ``(when, release)`` and the answer is latched: true once `when`
        holds, and it stays true until `release` holds — the dead band
        between the two keeps what we have.

        None = nothing to decide: a rule that does not know its latch yet (a
        fresh start, a gateway restart) and finds the signal in the dead band
        waits for one of the two thresholds rather than guess — switching a
        running heat pump off at 30 °C between 25 and 35 would be a guess.
        When and release both true (overlapping thresholds) also keep what
        we have, instead of flipping at every check."""
        if not self.rule.release or not isinstance(signal, tuple):
            return bool(signal)
        when, released = bool(signal[0]), bool(signal[1])
        latched = {'true': True, 'false': False}.get(self.state)
        if when and released:
            return latched
        if latched is True:
            return not released
        if latched is False:
            return when
        return True if when else (False if released else None)

    def _apply_clamp(self, want: Optional[Dict[str, Any]], now: float, signal: Any) -> Optional[Dict[str, Any]]:
        c = self.clamp
        if c is None or want is None:
            return want
        if self.ceiling(now, signal) is None:
            self.clamp = None
            return want
        return self._under(want, c['max'])

    def _under(self, want: Optional[Dict[str, Any]], top: Optional[float]) -> Optional[Dict[str, Any]]:
        return dict(want, **{self.rule.param: top}) if self.over(want, top) else want

    def over(self, want: Optional[Dict[str, Any]], top: Optional[float]) -> bool:
        """Does the want ask for more than the ceiling? The off value of a rest never does: cut, it
        could mean "on" (CLAMP-6; such a ceiling is refused now, one from before may be there)."""
        v = self.rule.asked(want) if want is not None else None
        return v is not None and top is not None and v > top \
            and not (self._rest_until is not None and v == self.rule.off_value())

    def ceiling(self, wall: float, signal: Optional[float] = None) -> Optional[float]:
        """The operator's ceiling as it stands at ``wall``, or None. One whose time is up never ends INTO
        a high signal: on a steps rule it stands until a signal is known to be under the release
        (`_apply_clamp` ends it)."""
        c = self.clamp
        if c is None:
            return None
        if c.get('expires_at') is not None and wall >= c['expires_at']:
            rb = self.rule.release_below
            if self.rule.kind != 'steps' or rb is None or (signal is not None and signal < rb):
                return None
        return c['max']

    def _cut(self, now: float, signal: Optional[float] = None) -> None:
        """What the rule asks for already, held or waiting, keeps to the ceiling from this evaluation on
        (CLAMP-1): its decision may be a debounce, a dead band or a refused value away. Sent at the usual
        pace, at once on the emergency path. The rule's own decision (`_base`) is not touched."""
        clamp, top = self.clamp, self.ceiling(self._wall, signal)       # (it may be cleared from a page meanwhile)
        b = self._before_cut
        if b is not None and (top is None or b[0] != clamp):
            # another ceiling, or none, before the cut was sent: a trim is where it was, or it would
            # stay down in its dead band for a ceiling that never reached the device
            self._before_cut = None
            if self.pending and self.want == b[5] and self.commanded == b[4]:
                self.want, self._trim, self.pending, self._cut_now = b[1], b[2], b[3], True
        if top is None:
            return
        trim = self._trim if self.rule.kind == 'trim' else None
        held = self.want if self.want is not None or trim is None else self._want_for({self.rule.param: trim})
        want = self._under(held, top)
        if want is not held:
            if trim is not None:
                self._before_cut = (dict(clamp or {}), self.want, trim, self.pending, self.commanded, want)
            self._cut_now = self._transition(self.state, want, now) or self._cut_now
            self._urgent = self._urgent or self.emergency_want()
        if trim is not None and self.over({self.rule.param: trim}, top):
            self._trim = top

    def refused(self, actual: Any) -> None:
        """The command does not take the value a trim got to, so nothing is sent (RULE-PAGE-25). While the
        device is over the ceiling, the ceiling itself is asked for instead (CLAMP-1): only to lower it,
        to a value of the rule's own range (CLAMP-4). What it holds is what it read since the last
        send, else what was last sent; a read-back that is no value of the command says nothing."""
        r = self.rule
        if r.kind != 'trim':
            return
        self.commanded = self._last_undo.get('commanded')         # the refused one never left
        top, held = self.ceiling(self._wall), _num(actual) if self._read_new else _num((self.commanded or {}).get(r.param))
        if top is not None and self.want is not None and held is not None and held > top + r.tolerance \
                and (r.vmin <= top <= r.vmax or top == r.off):
            self._trim, self.want = top, dict(self.want, **{self.rule.param: top})
        else:
            self._refused = self.want

    def _transition(self, state: str, want: Optional[Dict[str, Any]], now: float) -> bool:
        changed = state != self.state or want != self.want
        if changed:
            # `since` is display-facing → wall time (evaluate keeps _wall == now
            # when no separate wall clock was given)
            self.state, self.want, self.since = state, want, self._wall or now
            if want != self.commanded:
                self.pending = True
            if self._step_down_on() and self._step_index(state) >= 0:
                # the sample that moved it here reached this step: the hold starts now
                self._confirm_step, self._confirm_mono = self._step_index(state), now
        return changed

    # ── the evaluation ──
    def evaluate(self, now: float, signal: Any, signal_age_s: Optional[float],
                 actual: Any = None, actual_age_s: Optional[float] = None,
                 actual_stale_s: Optional[float] = None,
                 sample_ts: Optional[float] = None,
                 wall: Optional[float] = None,
                 inputs: Optional[Dict[str, Tuple[Any, Optional[float]]]] = None) -> Decision:
        """``inputs``: what the signal was worked out from, name → (value, its
        own stamp), for the plausibility guard. ``now`` is the INTERVAL clock (the runtime passes monotonic, so an
        NTP/chrony step can neither freeze the rate-limit and reassert windows
        nor prematurely expire them — a jump of minutes, say);
        ``wall`` is the display/absolute clock for Decision timestamps and the
        wall-persisted paused_until / clamp expiry. Omitted (unit tests), wall
        follows now — one abstract clock, as before."""
        r = self.rule
        self._wall = wall if wall is not None else now
        if self._born is None:
            self._born = now
        self._accumulate(now)
        self._keep_track(now)
        self.last_signal = signal
        kw = dict(actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)
        self._dated = actual_age_s is not None
        self._read_new = actual is not None and self._read_after_write(now, actual_age_s) \
            and not (actual_stale_s is not None and actual_age_s is not None and actual_age_s > actual_stale_s)
        switched = self._switch_holds(now)
        if self.forced is not None:
            d = self._forced_eval(now, signal, actual, kw, signal_age_s, switched)
            if d is not None:
                return d
        # the identity of this sample: the rule ticks faster than the signal is
        # polled, so several evaluations see the same reading — the guard and
        # the debounce count samples, not ticks
        if sample_ts is None:
            sample_ts = (now - signal_age_s) if signal_age_s is not None else now
        new_sample = self._sample_ts is None or abs(sample_ts - self._sample_ts) > 1e-6
        self._sample_ts = sample_ts
        # 1. validity and staleness
        valid = self._valid(signal)
        # 1a. plausibility: a reading that jumps more than signal_valid.max_step
        # from the last accepted one is held until the NEXT sample confirms it
        # (a one-sample artefact never reaches a step — not even a fast one;
        # a real jump costs one poll interval of delay). A single
        # Solar API reading 30 V too high on all three phases, with the grid
        # meter at the true voltage, would put the Emergency step on.
        # Before the staleness: a reading that is not believed does not keep
        # the last one fresh, and the check goes on while blind (GUARD-1).
        guard = None
        if valid and r.kind in ('steps', 'trim') and signal_age_s is not None and signal_age_s <= r.stale_after_s:
            guard = self._guard(_f(signal), new_sample, inputs)
        # A signal whose age is UNKNOWN (no monotonic stamp on any input —
        # e.g. a calc register fed by unstamped values) must never advance
        # last_valid_ts: "now" would make it fresh forever and freeze an
        # armed rule in its current want. Fail closed, as the module
        # docstring promises — with no stamp it goes stale after
        # stale_after_s like any dead signal (audit 2026-10-01).
        if valid and signal_age_s is not None:
            if guard is None:
                self.last_valid_ts = now - signal_age_s
        elif not valid:
            self.ignored += 1
        stale = self.last_valid_ts is None or (now - self.last_valid_ts) > r.stale_after_s
        believed = valid and guard is None and signal_age_s is not None
        self._cut(now, _f(signal) if r.kind == 'steps' and believed and not stale else None)
        if stale:
            # the spell is `stale_since`, not the state: a rest inside it
            # (max_on_s holds whatever the signal says — ADR-0059) leaves
            # the first pre-stale state and the spell's start as they were
            if self.stale_since is None:
                self._pre_stale = (self.state, self.want)
                self.stale_since = now
            rested = None if switched else self._rest(now, signal, actual, kw)
            if rested is not None:
                return rested
            if self.state != STALE:
                if r.on_stale == 'hold':
                    want, why = self.want, 'holding the last want'
                elif r.on_stale == 'safe':
                    want, why = self._want_for(dict(r.safe_params)), 'asking for safe'
                else:                                  # a fixed value: fail closed while blind
                    want, why = self._want_for({r.param: float(r.on_stale)}), f'asking for {r.param} {r.on_stale:g}'
                # the operator's clamp caps the stale want too (it used to be
                # bypassed — a numeric on_stale above the ceiling went out
                # uncapped). Cap only: expiry is NOT judged while blind — the
                # never-expire-into-a-high-signal guard can't see the signal.
                want = self._under(want, (self.clamp or {}).get('max'))
                self._transition(STALE, want, now)
                # a stale SAFE/fixed want is the fail-closed emergency path —
                # it must not sit out a rate-limit window (audit 2026-10-01);
                # one that STARTS a timed target is not: it waits for the
                # on/off timers like any start (A1-01, ADR-0059)
                self._urgent = self._stale_urgent(want)
                self._deb_target, self._deb_count = None, 0
                self._trim_dir, self._trim_count, self._trim_since = 0, 0, None      # its wait starts again too
                return self._act(now, 'stale', 'signal stale — ' + why,
                                 signal, actual, changed=True, actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)
            return self._act(now, 'stale', f'signal stale for {int(now - (self.stale_since or now))} s', signal, actual,
                             actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)
        if believed:
            self.stale_since = None
        # the maximum run time does not wait for a good reading
        rested = None if switched else self._rest(now, signal, actual, kw)
        if rested is not None:
            return rested
        if not believed:
            return self._ignored(now, 'sample outside the valid range' if not valid else guard or 'a reading without a time',
                                 signal, actual, kw)
        # back from stale: restore the pre-stale state BEFORE computing the
        # desired — _desired's dead-band branch keeps `self.state`, and with
        # the restore after it, recovering straight into the dead band yielded
        # a synthetic 'stale' state (severity 99, warn events) ping-ponging
        # with this restore every tick (audit 2026-10-01). The debounce still
        # decides where we really are.
        if self.state == STALE:
            self.state = self._pre_stale[0] if self._pre_stale else NORMAL
            if r.kind == 'trim' and r.on_stale != 'hold':
                self._trim = None        # it asked for something else while blind: start again from the read-back
        if r.kind == 'trim':
            return self._trim_eval(now, _f(signal), new_sample, signal, actual, actual_age_s, actual_stale_s)
        if r.resume_on_boot and r.kind == 'steps':
            self._resume(now, self._fresh(actual, actual_age_s, actual_stale_s))
        # 2. desired
        down = False                           # a step down under OV-STEPDOWN-1
        raw_key = None
        if r.kind == 'steps':
            d_state, base, fast = self._desired(_f(signal), actual)
            if self._step_down_on():
                raw_state, raw_base = d_state, base
                d_state, base, fast, down = self._step_down(now, _f(signal), d_state, base, fast)
                if down:
                    # the debounce counts the samples the signal itself asks
                    # for, as without the margin: two raw steps the margin
                    # merges into one target must not count as one run (a step
                    # down never earlier than without the keys)
                    raw_want = self._apply_clamp(self._want_for(raw_base), self._wall, _f(signal))
                    raw_key = (raw_state, tuple(sorted((raw_want or {}).items())))
        elif r.kind == 'schedule':
            d_state, base = self._schedule_desired(signal)
            fast = False
        else:
            truth = self._truth(signal)
            if truth is None:                    # dead band, latch unknown: keep what we have
                d_state, base = self.state, (dict(self._base) if self._base is not None else None)
            else:
                outcome = r.then if truth else r.otherwise
                d_state = 'true' if truth else 'false'
                base = dict((outcome or {}).get('params') or {}) if outcome is not None else None
            fast = False
        d_want = self._apply_clamp(self._want_for(base) if base is not None else None, self._wall, _f(signal) if r.kind == 'steps' else None)
        d_base = base
        # 3. debounce
        key = raw_key or (d_state, tuple(sorted((d_want or {}).items())))
        changed = False
        if d_state == self.state and d_want == self.want:
            self._deb_target, self._deb_count = None, 0
        else:
            if fast or (d_want is None and self.want is None):
                # the emergency path — or a label change with nothing to ask
                self._deb_target, self._deb_count = None, 0
                self._base = d_base
                changed = self._transition(d_state, d_want, now)
                self._urgent = fast
            else:
                if self._deb_target != key:
                    self._deb_target, self._deb_count = key, 1
                    self._deb_sample_ts = sample_ts
                    self._deb_since = now
                elif new_sample or self._deb_sample_ts is None or abs(sample_ts - self._deb_sample_ts) > 1e-6:
                    self._deb_count += 1                 # one more DISTINCT sample agrees
                    self._deb_sample_ts = sample_ts
                waited = now - (self._deb_since if self._deb_since is not None else now)
                need = r.timing.for_s
                if r.timing.off_for_s is not None and (d_want is None or self._is_on(d_want) is False):
                    need = r.timing.off_for_s
                if self._deb_count >= r.timing.debounce and waited < need:
                    return self._act(now, 'hold', f'for {int(waited)}/{int(need)} s towards {d_state}', signal, actual)
                h = r.timing.step_down_hold_s
                if down and h and self._deb_count >= r.timing.debounce and now - self._confirm_mono < h:
                    # the debounce is kept: the step down goes the first sample
                    # the hold is over. Meanwhile the step it stays on is what
                    # it asks for — with the operator's clamp, and again after
                    # a stale spell asked for something else
                    why = f'step-down hold {int(now - self._confirm_mono)}/{int(h)} s towards {d_state}'
                    here = self._apply_clamp(self._want_for(self._base), self._wall, _f(signal))
                    if here is not None and here != self.want:
                        changed = self._transition(self.state, here, now)
                        self._urgent = False
                        return self._act(now, None, why, signal, actual, changed=changed,
                                         actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)
                    return self._act(now, 'hold', why, signal, actual)
                if self._deb_count >= r.timing.debounce:
                    self._deb_target, self._deb_count = None, 0
                    self._base = d_base
                    changed = self._transition(d_state, d_want, now)
                    self._urgent = False
                else:
                    return self._act(now, 'hold', f'debounce {self._deb_count}/{r.timing.debounce} towards {d_state}', signal, actual)
        # 4. act on the want (rate limit), else 5. the closed loop
        return self._act(now, None, '', signal, actual, changed=changed, actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)

    def _valid(self, signal: Any) -> bool:
        """A number within `signal_valid`, on the kinds that read one."""
        if signal is None or self.rule.kind not in ('steps', 'trim'):
            return signal is not None
        v, sv = _f(signal), self.rule.signal_valid
        return not (v is None or (sv.get('min') is not None and v < float(sv['min']))
                    or (sv.get('max') is not None and v > float(sv['max'])))

    def _ignored(self, now: float, why: str, signal, actual, kw) -> Decision:
        """The sample decides nothing. A ceiling that waits to be sent does not come from it, and goes
        on at its usual pace (CLAMP-7)."""
        top = self.ceiling(self._wall)
        sent = self.rule.asked(self.commanded) if self.commanded else None
        if self.pending and top is not None and self.want is not None and self.rule.asked(self.want) == top \
                and (sent is None or sent > top):             # only to lower: a force that ended leaves no rise (CLAMP-10)
            return self._act(now, 'ignored', why, signal, actual, **kw)
        changed, self._cut_now = self._cut_now, False
        return Decision(self._wall, 'ignored', why, self.state, signal, self.want, actual, changed)

    # ── trim ──
    def _fresh(self, actual, actual_age_s, actual_stale_s) -> Optional[float]:
        if actual is None or (actual_stale_s is not None and actual_age_s is not None and actual_age_s > actual_stale_s):
            return None
        return _num(actual)

    def _trim_seed(self, actual: Optional[float]) -> float:
        """Where a trim starts: what the device holds when it is read back
        (within min..max, or off), else off, else start, else min — never a
        jump the device was not already at."""
        r = self.rule
        if actual is not None:
            # off only when nearer to off than to the range: with 0 = off and a range from 1, a
            # device holding 1 runs at its minimum (RULE-TOL-2)
            beyond = max(r.vmin - actual, actual - r.vmax, 0.0)
            if r.off is not None and abs(actual - r.off) <= min(r.tolerance, beyond if beyond else -1):
                return r.off
            if r.vmin - r.tolerance <= actual <= r.vmax + r.tolerance:
                return min(max(actual, r.vmin), r.vmax)
        if r.off is not None:
            return r.off
        return r.start if r.start is not None else r.vmin

    def _trim_next(self, cur: float, v: float, direction: int) -> float:
        """One adjustment from ``cur``: ±step, or gain × the distance past the
        threshold (at most step); under min it asks for off, from off it
        starts again at start (or min)."""
        r = self.rule
        if r.off is not None and cur <= r.off:
            return (r.start if r.start is not None else r.vmin) if direction > 0 else cur
        if r.gain is None:
            delta = r.step * direction
        else:
            dist = v - (r.above if direction > 0 else r.below)
            delta = max(-r.step, min(r.step, r.gain * dist))
        if direction < 0 and r.off is not None and cur <= r.vmin:
            return r.off
        return round(min(max(cur + delta, r.vmin), r.vmax), 6)

    def _trim_label(self, value: float, direction: int, moved: bool) -> str:
        r = self.rule
        if r.off is not None and value <= r.off:
            return 'off'
        if not moved and direction > 0:
            return 'at max'
        if not moved and direction < 0:
            return 'at min'
        return {1: 'raising', -1: 'lowering'}.get(direction, 'holding')

    def _trim_eval(self, now: float, v: float, new_sample: bool, signal, actual,
                   actual_age_s, actual_stale_s) -> Decision:
        r = self.rule
        kw = dict(actual_age_s=actual_age_s, actual_stale_s=actual_stale_s)
        if self.leader is not None and self.leader is not self:
            return self._trim_follow(now, signal, actual, kw)
        held = self._fresh(actual, actual_age_s, actual_stale_s)
        if held is None:
            held = _num(actual)            # an old read-back still beats a jump to min
        if self._trim is None:
            if held is None and r.target.get('_readback') and not isinstance(actual, Unlike):
                # the device can say what it holds, it has not yet (the first
                # poll after a restart): starting from min would send the
                # floor to an inverter at 100 % — wait for it
                return self._act(now, 'hold', 'waiting for the read-back to start from', signal, actual, **kw)
            self._trim = self._trim_seed(held)
            self._cut(now)
        direction = 1 if v > r.above else (-1 if v < r.below else 0)
        if direction == 0:
            self._trim_dir, self._trim_count, self._trim_since = 0, 0, None
            return self._act(now, None, '', signal, actual,
                             changed=self._label(self._trim_label(self._trim, 0, True), now), **kw)
        # the debounce counts distinct samples in one direction
        if direction != self._trim_dir:
            self._trim_dir, self._trim_count, self._trim_since = direction, 1, now
        elif new_sample:
            self._trim_count += 1
        towards = 'raising' if direction > 0 else 'lowering'
        if self._trim_count < r.timing.debounce:
            return self._act(now, 'hold', f'debounce {self._trim_count}/{r.timing.debounce} towards {towards}', signal, actual)
        waited = now - (self._trim_since if self._trim_since is not None else now)
        if waited < r.timing.for_s:
            return self._act(now, 'hold', f'for {int(waited)}/{int(r.timing.for_s)} s towards {towards}', signal, actual)
        # no windup: one adjustment at a time, each sent (or would-be, in
        # shadow) and its rate-limit window over before the next
        if self.pending and direction > 0 and self._is_on(self.want) is False \
                and (self._kept_since is not None or (self._was_on() and self._least_run(now) > 0)):
            # the demand came back while its stop waited (keep_on_while, min_on_s): the stop is taken back (KEEP-4)
            was = self.commanded if self._is_on(self.commanded) else self._want_for({r.param: held}) if held is not None else None
            was = self._apply_clamp(was, self._wall, None)
            if was is not None and self._is_on(was):
                self._trim, self._trim_count, self._kept_since = float(was[r.param]), 0, None
                self._transition(self._trim_label(self._trim, 0, True), dict(was), now)
                self.pending = self.want != self.commanded
                return self._act(now, None, 'the stop that waited is taken back', signal, actual, changed=True, **kw)
        if self.pending and self._refused is not None and self._refused == self.want:
            # the command does not take what was asked, and the signal asks the other way now: the trim is where
            # the device is, or it would ask for the refused value for ever (CLAMP-11)
            was = r.asked(self.commanded) if self.commanded else held
            if was is not None and (self._trim_next(was, v, direction) - was) * (r.asked(self.want) - was) < 0:
                self._trim, self.want, self.pending, self._refused = float(was), self.commanded, False, None
        if self.pending:
            return self._act(now, None, '', signal, actual, **kw)
        if self.last_cmd_ts is not None and r.timing.min_interval_s > 0 \
                and now - self.last_cmd_ts < r.timing.min_interval_s:
            left = int(r.timing.min_interval_s - (now - self.last_cmd_ts))
            return Decision(self._wall or now, 'hold', f'{towards}: next adjustment in {left} s',
                            self.state, signal, self.want, actual)
        self._trim_count = 0
        if r.mode != 'armed' and held is not None:
            # in shadow nothing moves the device: each would-be step starts
            # from what it holds, not from the last would-be step — else the
            # trim runs down to min unseen and arming sends that
            self._trim = self._trim_seed(held)
        cur = self._trim
        new = self._trim_next(cur, v, direction)
        want = self._apply_clamp(self._want_for({r.param: new}), self._wall, None)
        new = float(want[r.param])
        moved = abs(new - cur) > 1e-9
        self._trim = new
        label = self._trim_label(new, direction, moved)
        if not moved and self.want is not None:
            return self._act(now, None, '', signal, actual, changed=self._label(label, now), **kw)
        before = self.state
        self._transition(label, want, now)
        # an event per change of state, not per nudge — a trim moves often
        return self._act(now, None, '', signal, actual, changed=label != before, **kw)

    def _trim_follow(self, now: float, signal, actual, kw) -> Decision:
        """A unit of a group asks for what the group's first unit asks: the
        units step together instead of drifting apart on their own timing."""
        lead = self.leader
        if lead.want is None or lead._trim is None:
            return self._act(now, None, '', signal, actual, **kw)
        self._trim = lead._trim
        changed = self._transition(lead.state, self._under(dict(lead.want), self.ceiling(self._wall)), now)
        return self._act(now, None, '', signal, actual, changed=changed, **kw)

    # ── schedule and forcing ──
    def _schedule_desired(self, signal) -> tuple:
        """(state, base params): the entry in force now, or off while the
        rule's `when` is false."""
        r = self.rule
        if not signal:
            return 'off (when is false)', {r.param: r.off}
        e = current_entry(r.schedule, clock.local(self._wall))
        if e is None:
            return NORMAL, None
        label = e.get('label') or f"{days_text(e['days'])} {e['at']}"
        if 'params' not in e and e.get('value') is None:
            return label, None                       # no opinion from here
        return label, (dict(e['params']) if 'params' in e else {r.param: e['value']})

    def force(self, params: Dict[str, Any], until: Optional[float]) -> None:
        """Ask for ``params`` until the wall time ``until`` whatever the signal
        says; None ends it now."""
        self.forced = {'params': dict(params), 'until': float(until)} if until else None
        if self.forced is None:
            self._end_force()

    def _end_force(self) -> None:
        self.forced = None
        self._deb_target, self._deb_count, self._trim, self._trim_count = None, 0, None, 0
        if self.state == 'forced':
            self.state = NORMAL                       # the rule decides again from here
            if self.pending and self.want != self.commanded:
                self.unask()

    def unask(self) -> None:
        """What a force asked for and never sent (a timer held it) ends with it: back to what was sent
        last, and only a ceiling lower than that is still to go out (FORCE-END-1)."""
        self.want = self._under(dict(self.commanded), self.ceiling(self._wall)) if self.commanded else None
        self.pending, self._urgent = self.want != self.commanded, False

    def _forced_eval(self, now: float, signal, actual, kw, age: Optional[float] = None,
                     switched: bool = False) -> Optional[Decision]:
        if self._wall >= self.forced['until']:
            self._end_force()
            return None
        rested = None if switched else self._rest(now, signal, actual, kw)
        if rested is not None:
            return rested                            # the longest run is the equipment's: a person's force keeps to it
        # the operator's ceiling still caps it; the motor's timers (minimum
        # stop, starts per hour) still hold a start — _act applies them
        # one whose time is up ends as without the force: on a signal that is believed (CLAMP-5)
        r, v = self.rule, None
        if r.kind == 'steps' and self._valid(signal) and age is not None and age <= r.stale_after_s:
            v, ms = _f(signal), _f((r.signal_valid or {}).get('max_step'))
            if ms and ms > 0 and self._accepted is not None and abs(v - self._accepted) > ms:
                v = None                             # (the guard itself does not run under a force)
        want = self._apply_clamp(self._want_for(dict(self.forced['params'])), self._wall, v)
        changed = self._transition('forced', want, now)
        left = int(self.forced['until'] - self._wall)
        return self._act(now, None, f'forced for {left} s more', signal, actual, changed=changed, **kw)

    def _label(self, label: str, now: float) -> bool:
        if label == self.state:
            return False
        self.state, self.since = label, self._wall or now
        return True

    def preview_trim(self, v: float, actual: Optional[float] = None) -> tuple:
        """(state, base params) the next adjustment would ask for, nothing
        kept — the editor's live preview. A rule not running yet starts from
        the read-back, as it will."""
        r = self.rule
        cur = self._trim if self._trim is not None else self._trim_seed(actual)
        direction = 1 if v > r.above else (-1 if v < r.below else 0)
        if direction == 0:
            return self._trim_label(cur, 0, True), {r.param: cur}
        new = self._trim_next(cur, v, direction)
        return self._trim_label(new, direction, abs(new - cur) > 1e-9), {r.param: new}

    def _guard(self, v: Optional[float], new_sample: bool,
               inputs: Optional[Dict[str, Tuple[Any, Optional[float]]]] = None) -> Optional[str]:
        """The plausibility guard. None = the sample is accepted (or the guard is
        off); otherwise the reason the sample is being held. With ``inputs``, the
        next sample is one where every input that moved was read again: of three
        phases, one may have jumped while the oldest stamp is another's."""
        ms = _f((self.rule.signal_valid or {}).get('max_step'))
        if v is None or ms is None or ms <= 0:
            return None
        inputs = inputs or {}
        if self._accepted is None or abs(v - self._accepted) <= ms:
            if new_sample or self._suspect is None or inputs:
                self._accepted, self._suspect, self._accepted_in = v, None, inputs      # plausible against the last accepted
                return None
            return self._suspect_reason
        was = self._suspect_in
        moved = [n for n, (x, _t) in inputs.items() if n in self._accepted_in and self._accepted_in[n][0] != x]
        if moved and self._suspect is not None:
            new_sample = all(n in was and inputs[n][1] is not None and was[n][1] is not None and inputs[n][1] > was[n][1] for n in moved)
        elif moved:
            new_sample = True                            # its oldest input is the same, this one is not
        if not new_sample:                               # the same reading as last tick
            return self._suspect_reason if self._suspect is not None else None
        if self._suspect is not None and abs(v - self._suspect) <= ms:
            self._accepted, self._suspect, self._accepted_in = v, None, inputs          # a second sample agrees: it is real
            return None
        self._suspect, self._suspect_in = v, inputs
        self.guarded += 1
        self._suspect_reason = (f'implausible jump {v - self._accepted:+g} against {self._accepted:g} '
                                f'(max step {ms:g}) — waiting for the next sample')
        return self._suspect_reason

    def _stale_urgent(self, want: Optional[Dict[str, Any]]) -> bool:
        """A stale want is the fail-closed path unless it holds, or it starts
        a target the rule guards with on/off timers (A1-01, ADR-0059): for a
        limit without timers "on" (≠ normal) is the safe direction."""
        r = self.rule
        return r.on_stale != 'hold' and not (r.timing.onoff() and self._is_on(want) is True)

    def emergency_want(self) -> bool:
        """The want is the fail-closed path (ADR-0022 D3), derived from the
        rule and its state: resting after max_on_s; stale with a safe or fixed
        value; a `steps` rule at a `fast` step. A forced want is not one."""
        r = self.rule
        if self.state == 'forced':
            return False
        if self._rest_until is not None:
            return True
        if self.state == STALE:
            return self._stale_urgent(self.want)
        if r.kind == 'steps':
            return any(s.fast and s.label == self.state for s in r.steps)
        return False

    def _pace_hold(self, now: float) -> Optional[str]:
        """Why the channel's pace holds this drift's reassert now, or None
        (ADR-0022 D1). Asked only with `pace_reassert`; an emergency want is
        never held. The time it has been held is kept (starvation said)."""
        why = None
        if self.pace_reassert and self.gate is not None and not self.emergency_want():
            g = self.gate(self.want, False)
            why = g[1] if g and g[0] == 'hold' else None
        if why is None:
            self._drift_unheld()
            return None
        if self._drift_held_since is None:
            self._drift_held_since = now
        was = self.drift_held_s or 0.0
        self.drift_held_s = now - self._drift_held_since
        if was < DRIFT_HELD_WARN_S <= self.drift_held_s:
            self.drift_held_long += 1
        return why

    def _drift_unheld(self) -> None:
        self._drift_held_since, self.drift_held_s = None, None

    def _act(self, now: float, forced: Optional[str], reason: str, signal, actual, **kw) -> Decision:
        """One tick's act. A tick that leaves the drift branch (a pause, a
        yield, a pending want, a forced or idle word) ends a held drift: its
        held time is not carried into the status as a stale warning (RP-9)."""
        self._drift_tick = False
        if self._cut_now:
            self._cut_now, kw['changed'] = False, True
        try:
            return self._act_body(now, forced, reason, signal, actual, **kw)
        finally:
            if not self._drift_tick:
                self._drift_unheld()

    def _act_body(self, now: float, forced: Optional[str], reason: str, signal, actual, *, changed: bool = False,
                  actual_age_s: Optional[float] = None, actual_stale_s: Optional[float] = None) -> Decision:
        r = self.rule
        ts = self._wall or now                     # Decision stamps are wall time
        if self.paused_until is not None and ts < self.paused_until:
            # paused_until is a wall-persisted absolute → compared on the wall clock
            return Decision(ts, 'hold', f'paused by an override for {int(self.paused_until - ts)} s', self.state, signal, self.want, actual, changed)
        if self._ask_again and not (forced == 'stale' and r.on_stale == 'hold'):   # blind and told to hold: the drift is corrected in its own time
            self._ask_again = False
            self.pending = self.pending or self.want is not None
        if self.want is None:
            self.yielding_to = None
            if r.timing.boot_wait_s and self._boot_unknown and self.commanded is None and self.last_cmd_ts is None:
                # a restart in the dead band: what the device holds decides the
                # step it resumes — ask for it now, not at the next slow poll
                return Decision(ts, 'sweep', 'after a restart: asking for the read-back', self.state, signal, None, actual, changed)
            return Decision(ts, forced or 'idle', reason or 'nothing to ask', self.state, signal, None, actual, changed)
        g = self.gate(self.want, self._urgent) if self.gate is not None else None
        if g and g[0] == 'yield':
            # another rule drives the channel: nothing goes out, and the want
            # stays pending — it is sent the moment this rule wins again
            self.pending, self.yielding_to = True, g[2]
            return Decision(ts, 'yield', g[1] + (f' — {reason}' if reason else ''), self.state, signal, self.want, actual, changed)
        self.yielding_to = None
        p = r.param
        fresh = actual is not None and not (actual_stale_s is not None and actual_age_s is not None and actual_age_s > actual_stale_s)
        if self.pending:
            # a read-back taken before the rule's last write is what the device
            # held BEFORE it: matching it says nothing about what it holds now
            # (RULE-RB-1 — a unit sat at 70 % while the rule wanted 80)
            held = fresh and self._read_after_write(now, actual_age_s) \
                and isinstance(self.want.get(p), (int, float)) and _num(actual) is not None \
                and abs(_num(actual) - float(self.want[p])) <= r.tolerance \
                and (self.holds is None or self.holds(self.want))
            proof = (self.proves is None or self.proves(self.want)) if held else False
            if proof is None and not self._urgent:
                # the value is there, what goes with it has not been read: asked for, for a while, then written
                self._unproven_since = now if self._unproven_since is None else self._unproven_since
                if now - self._unproven_since < PROVE_WAIT_S:
                    return Decision(ts, 'sweep', 'the value is there — reading the rest of the command',
                                    self.state, signal, self.want, actual, changed)
            else:
                self._unproven_since = None
            if proof:
                # the device already holds it: nothing to send, nothing to burn on the wire
                self._note_sent(now, self.want)
                self.pending, self.commanded = False, dict(self.want)
                self.confirmed = True
                return Decision(ts, forced or 'idle', (reason + ' — ' if reason else '') + 'read-back already matches, nothing to send',
                                self.state, signal, self.want, actual, changed)
            wait = self._boot_wait(now, fresh, actual)
            if wait:
                return Decision(ts, 'sweep', wait, self.state, signal, self.want, actual, changed)
            # the on/off timers — never on the emergency path (a stale safe,
            # a fast step, a rest): failing closed does not wait
            if not self._urgent:
                held = g[1] if g and g[0] == 'hold' else None
                if held and self.pace_reassert and self.emergency_want():
                    # an emergency want that found the device's last command in
                    # flight is pending without `_urgent`: the channel's pace
                    # still never holds it (ADR-0022, review MED 3)
                    held = None
                why = self._onoff_hold(now, actual if fresh else None) or held
                if why:
                    return Decision(ts, 'hold', why, self.state, signal, self.want, actual, changed)
            # an urgent resend (urgent_retries) waits a short gap after the
            # send that did not get through — never the rate limit
            if self._urgent and self._urgent_retry and self.last_cmd_ts is not None \
                    and now - self.last_cmd_ts < URGENT_RETRY_GAP_S:
                return Decision(ts, 'hold', f'urgent: sending again in {URGENT_RETRY_GAP_S - (now - self.last_cmd_ts):.0f} s',
                                self.state, signal, self.want, actual, changed)
            # the emergency path (a `fast` step, a stale safe/fixed want) is
            # exempt from the rate limit: a curtail must not wait out the
            # window a routine step opened 20 s ago (audit 2026-10-01)
            if not self._urgent and self.last_cmd_ts is not None and r.timing.min_interval_s > 0 \
                    and now - self.last_cmd_ts < r.timing.min_interval_s and not self._escalating():
                return Decision(ts, 'hold', f'rate limit — {int(r.timing.min_interval_s - (now - self.last_cmd_ts))} s to go', self.state, signal, self.want, actual, changed)
            return self._send(now, 'run', (reason + ' — ' if reason else '') + f'{self.state}: want {self._said(self.want)}', signal, actual, changed)
        if forced and forced != 'stale':
            return Decision(ts, forced, reason, self.state, signal, self.want, actual, changed)
        # a stale spell runs the closed loop too (A1-02, ADR-0059): a want the
        # device stopped holding is sent again on a FRESH read-back; every
        # other outcome keeps the word `stale`, and an old read-back asks for
        # no sweep (the signal's source is often the same device, asleep)
        blind = forced == 'stale'

        def say(action: str, why: str) -> Decision:
            if blind:                          # the stale word and reason, as before (the OV replay compares them)
                action, why = 'stale', reason or why
            return Decision(ts, action, why, self.state, signal, self.want, actual, changed if blind else False)
        # closed loop: only when we have commanded something and can read it back
        if self.commanded is None or not isinstance(self.want.get(p), (int, float)):
            return say('idle', 'holding')
        if '_readback' in r.target and not r.target['_readback']:
            return say('idle', 'holding — the device has no register that says it')      # CLAMP-12
        unlike = isinstance(actual, Unlike)
        if not fresh or (_num(actual) is None and not unlike):
            self.drift_since = None
            self._drift_unheld()
            if blind:
                return say('stale', 'read-back missing or old')
            return Decision(ts, 'sweep', 'read-back missing or old — asking for a sweep', self.state, signal, self.want, actual)
        held_as = str(actual) if unlike else f'{_num(actual):g}'
        off = unlike or abs(_num(actual) - float(self.want[p])) > r.tolerance
        if not off and self.holds is not None and not self.holds(self.want):
            # the value is there, what puts it in force is not (a limit that is not enabled)
            off, held_as = True, f'{held_as}, not in force'
        if off:
            self._drift_tick = True
            if self.drift_since is None:
                self.drift_since = now
            if r.timing.reassert_s > 0 and now - self.drift_since >= r.timing.reassert_s:
                if self.last_cmd_ts is not None and r.timing.min_interval_s > 0 and now - self.last_cmd_ts < r.timing.min_interval_s:
                    return say('hold', 'drift seen, rate limit')
                # the channel's own protection (ADR-0022 D1): the drift is kept,
                # so the reassert goes out the first tick the channel opens
                held = (self._keep_on(now) if self._is_on(self.want) is False else None) or self._pace_hold(now)
                if held:
                    return say('hold', f'drift seen — {held}')
                d0, self.drift_since = self.drift_since, None
                dec = self._send(now, 'reassert', f'read-back {held_as} ≠ want {self.want[p]:g} for {int(r.timing.reassert_s)} s', signal, actual, False)
                # a reassert dropped at the head is still a drift since then (LOW 9)
                self._last_undo['drift_since'] = d0
                return dec
            return say('idle', f'read-back {held_as} ≠ want {self.want[p]:g}, watching')
        self.drift_since = None
        self._drift_unheld()
        return say('idle', 'read-back matches')

    def _resume(self, now: float, held: Optional[float]) -> None:
        """resume_on_boot: nothing decided yet (a restart), and the device
        already holds a step's value — that step is where the rule is, sent
        and confirmed by the read-back. Nothing is written: the signal then
        moves it as it would move any step."""
        r = self.rule
        if held is None or self._base is not None or self.want is not None \
                or self.commanded is not None or self.last_cmd_ts is not None:
            return
        for s in reversed(r.steps):
            if abs(held - s.value) <= r.tolerance:
                self._base = {r.param: s.value}
                self._transition(s.label, self._want_for(self._base), now)
                self.pending, self.commanded, self.confirmed = False, dict(self.want), True
                return

    def _switch_holds(self, now: float) -> bool:
        """A switch's press has this target now (ADR-0082 D). When that is over, what the device holds,
        and since when, is the switch's doing: the on/off times are those of the channel, not of this
        rule's last write, and the want is asked again now, not after the reassert time (maybe never)."""
        paused = self.paused_until is not None and self._wall < self.paused_until
        by, row = self.paused_by, self.paused_before
        held = str(by or '').startswith(HOLD_TAG)
        while row and not held:
            held, row = str(row[1] or '').startswith(HOLD_TAG), (row[2] if len(row) > 2 else None)
        if paused:
            self._was_paused = True
            return held or self.after_hold
        if held:
            self.paused_until = self.paused_by = self.paused_before = None
        elif not self.after_hold:
            if self._was_paused:
                self._was_paused = False
                self._take_run()
            return False
        self.after_hold = self._was_paused = False
        c = self.channel() if self.channel is not None else None
        if c is not None and c.on is not None:
            self._found_on, self.on_since, self.off_since = c.on, c.on_since, c.off_since
        elif self._switched is not None:             # the command does not say what is on: by this rule's off value
            self._found_on, since = self._switched
            self.on_since, self.off_since = (since, None) if self._found_on else (None, since)
        self._switched = self._rest_until = self.drift_since = None
        self.confirmed, self.readback_floor, self._ask_again = False, now, True      # a read-back from before says nothing
        return False

    def _take_run(self) -> None:
        """A pause by a person or by another controller is over (QS-22): whoever had the target may have
        stopped and started it, so the longest run, and the rule's own shortest run and stop, are counted
        from what the motor really did. Who is paused, and for how long, is as it was."""
        c = self.channel() if self.channel is not None and self.rule.mode == 'armed' and self.rule.timing.max_on_s else None
        if c is not None and c.on is not None:
            self._found_on, self.on_since, self.off_since = c.on, c.on_since, c.off_since
            self._rest_until = None

    def note_switch(self, params: Dict[str, Any], now: float) -> None:
        """A switch writes this value here. Written again, it is on (or off) since the first time."""
        on = self._is_on(params)
        was = self._switched or (self._was_on(), self.on_since if self._was_on() else self.off_since)
        if on is not None:
            self._switched = (on, was[1] if was[0] is on and was[1] is not None else now)

    def _read_after_write(self, now: float, actual_age_s: Optional[float]) -> bool:
        """The read-back was sampled after the rule's last write (its
        decision, and its answer or flight as the runtime reports them through
        ``readback_floor``). Nothing written since load: any dated read-back counts.
        A read-back of unknown age cannot prove it."""
        floor = max((t for t in (self.last_cmd_ts, self.readback_floor) if t is not None), default=None)
        if floor is None:
            return self._dated
        return actual_age_s is not None and now - actual_age_s > floor

    def _boot_wait(self, now: float, fresh: bool, actual: Any) -> Optional[str]:
        """boot_wait_s: after a restart a NORMAL want waits for the read-back
        (up to boot_wait_s) instead of going out blind — the device may hold
        it already. A step want, an urgent want or anything after the first
        send never waits."""
        b = self.rule.timing.boot_wait_s
        if not b or self._urgent or self.state != NORMAL or self.commanded is not None \
                or self.last_cmd_ts is not None or self._born is None or self.clamp is not None:
            # an operator clamp makes NORMAL a cap: it protects, it never waits
            return None
        if fresh and _num(actual) is not None:
            return None
        if now - self._born >= b:
            return None
        # a steady text: the decision log keeps the first of a run of equal
        # actions, so a counter in it would freeze on the card and on MQTT
        return f'after a restart: waiting up to {b:g} s for the read-back'

    def rearm_urgent(self, queued: bool = False) -> bool:
        """urgent_retries: the urgent want just sent did not get through
        (queued behind the device's last command, or failed) — send the SAME
        want again, as urgent, after URGENT_RETRY_GAP_S instead of at the rate
        limit. Never for a want that has moved on, and at most urgent_retries
        times per want. A queued attempt never reached the wire: it keeps the
        urgency without using up a retry, or the want could reach the device
        later than with no retries at all."""
        n = self.rule.timing.urgent_retries
        if not n or not self._sent_urgent or self.want is None or self.want != self._sent_want \
                or (self._urgent_resends >= n and not queued):
            return False
        if not queued:
            self._urgent_resends += 1
        self._urgent, self._urgent_retry, self.pending = True, True, True
        return True

    # what a send overwrites and an undo puts back as it was (ADR-0021 D4)
    _UNDO = ('last_cmd_ts', 'commanded', 'confirmed', '_urgent', '_sent_want', '_sent_urgent', '_urgent_retry',
             '_urgent_resends', '_found_on')
    # put back together or not at all: a read-back that matched after the
    # send (commanded + confirmed) is what the device holds now
    _UNDO_TOGETHER = (('commanded', 'confirmed', '_found_on'),)

    def unsend(self, undo: Dict[str, Any]) -> None:
        """Take back the send `undo` was made by: it never reached the wire.
        The caller makes sure no later send happened (`send_no`). By delta:
        a field goes back only while it still holds what this send set (a
        paused or yielding tick may have set `_urgent` again since; a matching
        read-back may have set commanded and confirmed — RC-3); the start it
        counted (that timestamp; today's count only on the same day); on/off
        times only where they still hold what it set."""
        post = undo.get('post')
        groups = list(self._UNDO_TOGETHER)
        grouped = {k for g in groups for k in g}
        groups += [(k,) for k in self._UNDO if k not in grouped]
        for g in groups:
            if post is None or all(getattr(self, k) == post[k] for k in g):
                for k in g:
                    setattr(self, k, undo[k])
        t = undo.get('start')
        if t is not None:
            try:
                self._starts.remove(t)
            except ValueError:
                pass                                 # aged out of the hour already
            if self.day == undo.get('day') and self.starts_today > 0:
                self.starts_today -= 1
        for k, (pre, post_) in (undo.get('since') or {}).items():
            if getattr(self, k) == post_:
                setattr(self, k, pre)
        # a reassert's drift, by delta: back only while no tick has seen a
        # new drift (or a match) since (ADR-0022, review LOW 9)
        if undo.get('drift_since') is not None and self.drift_since is None:
            self.drift_since = undo['drift_since']
        self.pending = self.want is not None and not (self.confirmed and self.commanded == self.want)

    def _send(self, now: float, action: str, reason: str, signal, actual, changed: bool) -> Decision:
        undo = {k: getattr(self, k) for k in self._UNDO}
        since0, n0, day0 = (self.on_since, self.off_since), len(self._starts), self.day
        if self.want != self._sent_want:
            self._urgent_resends = 0                # a new want: its own resends
        self._sent_urgent, self._sent_want = self._urgent, (dict(self.want) if self.want else None)
        self._urgent_retry = False
        self._note_sent(now, self.want)
        self.pending = False
        self.commanded = dict(self.want) if self.want else None
        self.confirmed = False                     # until the device answers
        self.last_cmd_ts = now                     # interval clock: rate limit base
        self._urgent = False                       # the emergency send happened
        undo['start'] = now if len(self._starts) > n0 else None
        undo['day'] = day0
        undo['since'] = {k: (pre, post) for k, pre, post in
                         (('on_since', since0[0], self.on_since), ('off_since', since0[1], self.off_since))
                         if pre != post}
        undo['post'] = {k: getattr(self, k) for k in self._UNDO}
        self.send_no += 1
        self._last_undo = undo
        ts = self._wall or now
        if self.rule.mode != 'armed':
            return Decision(ts, 'shadow', f'would {action} — {reason}', self.state, signal, self.want, actual, changed)
        return Decision(ts, action, reason, self.state, signal, self.want, actual, changed)

    @staticmethod
    def _said(want: Dict[str, Any]) -> str:
        return ', '.join(f'{k} {v:g}' if isinstance(v, (int, float)) else f'{k} {v}' for k, v in want.items())
