# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The installation check (ADR-0094): what a wrongly wired or wrongly set meter looks like in its own values.

Physics only, from what the gateway already holds: power against voltage times current, line against phase
voltages, the total against its phases, the counters against the power over the last day, and the balance of
solar, grid, battery and consumption. It asks no device anything and changes nothing.

A finding is ``{code, level, **facts}``; the page has the words. Levels: ``wrong`` (cannot be so on a healthy
installation), ``look`` (may be right, somebody has to look), ``ok`` (checked, fits).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

PHASES = ('l1', 'l2', 'l3')
LINES = (('l1', 'l2'), ('l2', 'l3'), ('l3', 'l1'))
# as written: mW is not MW
VOLTS = {'V': 1.0, 'kV': 1e3, 'mV': 1e-3}
AMPS = {'A': 1.0, 'mA': 1e-3, 'kA': 1e3}
WATTS = {'W': 1.0, 'kW': 1e3, 'KW': 1e3, 'MW': 1e6, 'mW': 1e-3}
ENERGY_WH = {'Wh': 1.0, 'kWh': 1e3, 'KWh': 1e3, 'MWh': 1e6, 'mWh': 1e-3}
HERTZ = {'Hz': 1.0, 'hz': 1.0}
# what the names stand for: anything else a device reads is not looked at
NAMES = tuple([f'voltage_{p}_n' for p in PHASES] + [f'voltage_{a}_{b}' for a, b in LINES] + [f'current_{p}' for p in PHASES]
              + [f'power_active_{p}' for p in PHASES] + ['power_active_total', 'frequency'])
# read further apart than this, a load that starts between two readings looks like a wrong scale
TOGETHER_S = 5.0
# nominal phase voltages in use, ± what a bad day does to them
NOMINAL = (120.0, 230.0, 277.0)
MIN_A, MIN_VA = 1.0, 300.0              # under these a meter's own error decides, not the wiring
LOAD_A = 5.0                            # a low factor means something only under load: at rest filters and supplies draw as much
STEP_S = 300
MIN_WINDOWS = 36                        # three hours of a day
MIN_WH = 500.0
STANDS_WH = 5000.0                      # a counter in whole kWh may stand for a while: not said before this


def _said(code: str, level: str, **facts: Any) -> Dict[str, Any]:
    return {'code': code, 'level': level, **facts}


def _table(name: str) -> Dict[str, float]:
    return VOLTS if name.startswith('voltage') else AMPS if name.startswith('current') else WATTS if name.startswith('power') else HERTZ


def values(store: Dict[Any, Dict], entry: Callable[[Any, str], Optional[Dict]], fresh: Callable[[Dict], bool],
           ages: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """{canonical name: value in V, A, W, Hz} of what was read just now. ``ages`` is given the moment each was read."""
    out: Dict[str, float] = {}
    for name in NAMES:
        e = entry(store, name)
        v = e.get('value') if e else None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not fresh(e):
            continue
        factor = _table(name).get(str(e.get('unit') or '').strip())
        if factor is not None:
            out[name] = float(v) * factor
            if ages is not None and e.get('mono') is not None:
                ages[name] = float(e['mono'])
    return out


def applies(names: Sequence[str]) -> bool:
    """Something of an AC circuit is read here that can be held against something else."""
    have = set(names)
    return bool(have & {f'voltage_{p}_n' for p in PHASES}) or 'power_active_total' in have or bool(have & {f'power_active_{p}' for p in PHASES})


def _nominal(u: float) -> bool:
    return any(0.85 * n <= u <= 1.15 * n for n in NOMINAL)


def voltages(v: Dict[str, float]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    phase = {p: v[f'voltage_{p}_n'] for p in PHASES if f'voltage_{p}_n' in v}
    live = {p: u for p, u in phase.items() if u >= 50}
    if phase and not live:
        return [_said('no_voltage', 'look')]
    if len(live) == 1 and len(phase) > 1:
        out.append(_said('one_phase', 'look', phase=next(iter(live)).upper()))       # a three-phase meter on a single-phase circuit
    elif len(live) == 2 and 'voltage_l1_l2' in v and 1.9 <= v['voltage_l1_l2'] / (sum(live.values()) / 2) <= 2.1:
        pass                                                                          # 120/240 V split phase: there is no third
    else:
        out += [_said('phase_missing', 'wrong', phase=p.upper(), v=round(u, 1)) for p, u in phase.items() if p not in live]
    # each of them, not their middle: one at 80 V between two healthy ones is a loose neutral
    out += [_said('voltage_unusual', 'look', phase=p.upper(), v=round(u, 1)) for p, u in live.items() if not _nominal(u)]
    seen = 0
    for a, b in LINES:
        line = v.get(f'voltage_{a}_{b}')
        if line is None or a not in live or b not in live:
            continue
        seen += 1
        mid = (live[a] + live[b]) / 2
        ratio = line / mid
        pair = f'{a.upper()}–{b.upper()}'
        if ratio < 0.3:
            out.append(_said('same_phase', 'wrong', pair=pair, v=round(line, 1)))
        elif not (1.6 <= ratio <= 1.86 or (1.9 <= ratio <= 2.1 and len(live) == 2 and mid < 140)):      # or 120/240 V split phase
            out.append(_said('line_voltage', 'look', pair=pair, v=round(line, 1), expected=round(mid * 1.732)))
    if live and not out:
        out.append(_said('voltages_fit', 'ok', phases=len(live), lines=seen))
    return out


def powers(v: Dict[str, float], meter: bool, at: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    judged, low, over, fits = 0, [], [], []

    def together(*names: str) -> bool:
        t = [(at or {})[n] for n in names if n in (at or {})]
        return not t or max(t) - min(t) <= TOGETHER_S
    for p in PHASES:
        u, i, w = v.get(f'voltage_{p}_n'), v.get(f'current_{p}'), v.get(f'power_active_{p}')
        if u is None or i is None or w is None or u < 50 or not together(f'voltage_{p}_n', f'current_{p}', f'power_active_{p}'):
            continue
        va = u * abs(i)
        if abs(i) < MIN_A or va < MIN_VA:
            if abs(w) > max(3 * MIN_VA, 3 * va):
                over.append((p, w, va))
                judged += 1
            continue
        judged += 1
        if abs(w) > 1.15 * va + 20:
            over.append((p, w, va))
        elif abs(w) < 0.5 * va:
            if abs(i) >= LOAD_A:
                low.append((p, w, va))
            else:
                judged -= 1
        else:
            fits.append(p.upper())
    if over:
        out.append(_said('power_above_apparent', 'wrong', phases=[x[0].upper() for x in over], w=round(over[0][1]), va=round(over[0][2])))
    if low:
        out.append(_said('low_factor', 'look', phases=[x[0].upper() for x in low], w=round(low[0][1]), va=round(low[0][2]),
                         factor=round(low[0][1] / low[0][2], 2)))
    if judged and len(fits) == judged:
        out.append(_said('powers_fit', 'ok', phases=fits))
    phase_w = {p: v[f'power_active_{p}'] for p in PHASES if f'power_active_{p}' in v}
    big = max((abs(w) for w in phase_w.values()), default=0.0)
    if meter and len(phase_w) == 3 and big >= MIN_VA:
        out_, in_ = ([p.upper() for p, w in phase_w.items() if (w < 0) == neg and abs(w) >= max(150.0, 0.2 * big)] for neg in (True, False))
        if out_ and in_:
            out.append(_said('mixed_signs', 'look', out=out_, into=in_))
    total = v.get('power_active_total')
    if total is not None and len(phase_w) == 3 and together('power_active_total', *(f'power_active_{p}' for p in PHASES)):
        s = sum(phase_w.values())
        if abs(s - total) > max(150.0, 0.08 * max(sum(map(abs, phase_w.values())), abs(total))):
            out.append(_said('sum_differs', 'look', total=round(total), phases=round(s)))
        elif max(big, abs(total)) >= MIN_VA:
            out.append(_said('sum_fits', 'ok'))
    return out


def live(v: Dict[str, float], meter: bool, at: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    out = voltages(v) + powers(v, meter, at)
    f = v.get('frequency')
    if f is not None and f > 0 and not 45 <= f <= 65:
        out.append(_said('frequency_unusual', 'look', hz=round(f, 2)))
    return out


# ── the counters against the power, over the last day ────────────────────────

Series = List[Tuple[float, float]]                    # (window end, value)


def counters(power: Series, into: Optional[Series], out_: Optional[Series], signed: bool = True, step: int = STEP_S) -> Dict[str, Any]:
    """``power`` in W as means of ``step`` seconds, the counters in Wh as their last value in each window; all of whole windows,
    named by their end.

    Only the net is compared (in − out against the sum of the power): a meter may count each phase on its own, and then
    both counters run at once; the difference of the two is the same on every meter. Only windows whose power is known and
    whose counters are known at both ends count, on both sides: a gap takes nothing from one of them. ``signed`` False: an
    inverter's own counter, which has no direction."""
    wait = _said('counters_wait', 'info')
    if len(power) < MIN_WINDOWS or not into or (out_ is not None and not out_):
        return wait                                    # a counter that should be there and says nothing
    known = {round(t) for t, _w in power}
    reads = [dict((round(t), x) for t, x in s) for s in (into, out_) if s]
    net = gross = counted = given = 0.0
    windows, steps = 0, []
    for t, w in power:
        t = round(t)
        if t - step not in known or t + step not in known:
            continue                                   # at the edge of a gap a window is only partly seen
        ends = [(s.get(t - step), s.get(t)) for s in reads]
        if any(a is None or b is None for a, b in ends):
            continue
        grown = [b - a for a, b in ends]
        if min(grown) < -1e-6 * max(abs(b) for _a, b in ends):
            return wait                                # a counter that went back: replaced, or started again
        windows += 1
        steps += [g for g in grown if g > 0]
        counted += grown[0] - (grown[1] if len(grown) > 1 else 0.0)
        wh = w * step / 3600.0
        net, gross, given = net + wh, gross + abs(wh), given + max(-wh, 0.0)
    if windows < MIN_WINDOWS:
        return wait
    if not signed:
        net = abs(net)
    elif not out_ and given > 0.05 * gross:
        return wait                                    # it also gave, and what it gave is not counted here
    facts = {'counted': round(counted / 1000, 2), 'power': round(net / 1000, 2), 'hours': round(windows * step / 3600, 1)}
    # the smallest step it took is as fine as it counts: ten of them, or its rounding decides
    if abs(net) < max(MIN_WH, 0.15 * gross) or (steps and max(abs(net), abs(counted)) < 10 * min(steps)):
        return wait
    ratio = counted / net
    if 0.85 <= ratio <= 1.15:
        return _said('counters_fit', 'ok', **facts)
    if -1.15 <= ratio <= -0.85:
        return _said('counters_turned', 'look', **facts)
    if abs(ratio) < 0.02 and not steps:
        return _said('counters_stand', 'wrong', **facts) if abs(net) >= STANDS_WH else wait
    times = next((k for k in (10, 100, 1000, 10000) for r in (abs(ratio), 1 / abs(ratio) if ratio else 0) if 0.85 <= r / k <= 1.15), None)
    return _said('counters_scale', 'wrong' if times or not 0.5 <= ratio <= 2 else 'look', ratio=round(ratio, 3), times=times, **facts)


# ── the place as a whole ─────────────────────────────────────────────────────

def place(now: Dict[str, Any], tolerance: Callable[..., float]) -> List[Dict[str, Any]]:
    """From the energy overview's own answer (devices/energy_overview.py ``now``)."""
    roles = now.get('roles') or {}
    if not now.get('configured'):
        return [_said('place_unset', 'info')]
    if now.get('unsaid'):
        return [_said('place_unsaid', 'info', roles=now['unsaid'])]
    out: List[Dict[str, Any]] = []
    w = {r: (roles.get(r) or {}).get('w') for r in ('solar', 'grid', 'battery')}
    known = {r: x for r, x in w.items() if x is not None}
    if w['solar'] is not None and w['solar'] < -tolerance(w['solar']):
        out.append(_said('solar_negative', 'wrong', w=round(w['solar'])))
    load = roles.get('load') or {}
    if load.get('state') == 'disagree' and all(r in known or r not in roles for r in w):
        s, g, b = (known.get(r, 0.0) for r in ('solar', 'grid', 'battery'))
        tol = tolerance(s, g, b)
        # which one, turned round, would make sense of it
        would = [r for r, x in (('grid', s - g - b), ('battery', s + g + b), ('solar', -s + g - b)) if r in known and abs(known[r]) > tol and x >= -tol]
        out.append(_said('load_negative', 'wrong', w=round(s + g - b), would=would))
    elif load.get('state') == 'ok' and load.get('calculated') and any(abs(x) > 200 for x in known.values()):
        out.append(_said('load_fits', 'ok', w=round(load['w'])))
    elif not load.get('calculated') and now.get('balance'):
        d = now['balance'].get('difference') or 0.0
        out.append(_said('balance_differs', 'look', w=round(d)) if d else _said('balance_fits', 'ok'))
    return out or [_said('place_wait', 'info')]
