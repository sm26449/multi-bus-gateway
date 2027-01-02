# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The energy overview: solar, grid, battery and consumption of the whole place (ADR-0067).

The operator says which device or installation answers each role and what its sign means
(``energy_overview:`` in config.yaml); nothing is guessed on the screen. Here: what may be stored
(``check``), the powers now and their balance (``now``), and today's energy out of counters
(``today``), all without I/O of their own.

Signs inside: solar + generating, grid + importing, battery + charging, load + consuming.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.catalog.device_kind import device_kind
from multibus.catalog.device_types import role_is
from multibus.core.expressions import newest_of
from multibus.devices import endpoint_aggregator as _agg

# role → the two words its power sign may be given; the first is the positive one here
SIGNS = {'solar': ('generation', 'consumption'), 'grid': ('import', 'export'),
         'battery': ('charging', 'discharging'), 'load': ('consumption', 'generation')}
# role → its energy counters: name → which way it counts in the balance of the load
ENERGIES = {'solar': {'energy': 1}, 'grid': {'energy_in': 1, 'energy_out': -1},
            'battery': {'energy_in': -1, 'energy_out': 1}, 'load': {'energy': 0}}
MAY_BE_ABSENT = ('solar', 'battery')
MAX_SOURCES = 8
POWER = {'w': 1.0, 'kw': 1e3, 'mw': 1e6}
ENERGY = {'wh': 1e-3, 'kwh': 1.0, 'mwh': 1e3}
_DAILY = re.compile(r'(^|_)(today|daily|day)(_|$)')
_NAME = re.compile(r'^[^\s"\\]{1,120}$')
# what does not add up below this is measurement: the meters are not read at one instant
TOLERANCE_W, TOLERANCE_PCT = 50.0, 2.0


# ── what is stored ───────────────────────────────────────────────────────────

def _check_source(role: str, raw: Any, where: str, errs: Dict[str, str]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        errs[where] = 'must be a mapping'
        return None
    known = {'device', 'endpoint', 'group', 'power', 'positive_is', *ENERGIES[role]} | (
        {'soc'} if role == 'battery' else set())
    for k in sorted(set(raw) - known):
        errs[f'{where}.{k}'] = 'unknown key'
    out: Dict[str, Any] = {}
    for k in sorted(known - {'positive_is'}):
        v = raw.get(k)
        if v in (None, ''):
            continue
        if not isinstance(v, str) or not _NAME.match(v):
            errs[f'{where}.{k}'] = 'must be a name'
            continue
        out[k] = v
    if bool(out.get('device')) == bool(out.get('endpoint')):
        errs[where] = 'choose one device or one installation'
    if out.get('group') and not out.get('endpoint'):
        errs[f'{where}.group'] = 'only an installation has groups'
    if not out.get('power') and f'{where}.power' not in errs:
        errs[f'{where}.power'] = 'choose the power it reads'
    sign = raw.get('positive_is') or SIGNS[role][0]
    if sign not in SIGNS[role]:
        errs[f'{where}.positive_is'] = f"one of {', '.join(SIGNS[role])}"
    out['positive_is'] = sign
    return out


def check(raw: Any) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """``(clean, {field: why})``. Empty is allowed: the overview is not set up."""
    if raw in (None, {}):
        return {}, {}
    if not isinstance(raw, dict):
        return {}, {'energy_overview': 'must be a mapping'}
    errs: Dict[str, str] = {}
    out: Dict[str, Any] = {}
    for k in sorted(set(map(str, raw)) - set(SIGNS) - {'absent'}):
        errs[k] = 'unknown key'
    solar = raw.get('solar')
    if solar:
        rows = solar if isinstance(solar, list) else [solar]
        if len(rows) > MAX_SOURCES:
            errs['solar'] = f'at most {MAX_SOURCES} sources'
        else:
            got = [_check_source('solar', s, f'solar[{i}]', errs) for i, s in enumerate(rows)]
            out['solar'] = [s for s in got if s]
            seen = [(s.get('device'), s.get('endpoint'), s.get('group'), s.get('power')) for s in out['solar']]
            if len(set(seen)) != len(seen):
                errs['solar'] = 'the same source twice would be counted twice'
    for role in ('grid', 'battery', 'load'):
        if raw.get(role):
            s = _check_source(role, raw[role], role, errs)
            if s:
                out[role] = s
    absent = raw.get('absent') or []
    if not isinstance(absent, list) or any(a not in MAY_BE_ABSENT for a in absent):
        errs['absent'] = f"a list of {', '.join(MAY_BE_ABSENT)}"
    else:
        if set(absent) & set(out):
            errs['absent'] = 'a role with a source is not absent'
        elif absent:
            out['absent'] = sorted(set(absent))
    return out, errs


def stored(config) -> Dict[str, Any]:
    """The setting as it can be used: a role written wrong by hand is left out."""
    raw = getattr(config, 'energy_overview', None)
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for k, v in raw.items():
        one, errs = check({k: v})
        if not errs:
            out.update(one)
    out['absent'] = [a for a in out.get('absent', []) if a not in out]
    return {k: v for k, v in out.items() if v}


def sources_of(role: str, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    v = cfg.get(role)
    return v if isinstance(v, list) else ([v] if v else [])


# ── reading ──────────────────────────────────────────────────────────────────

def entry_of(store: Any, name: str) -> Optional[Dict[str, Any]]:
    return newest_of(store, name)


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def age_of(entry: Dict[str, Any]) -> Optional[float]:
    mono = entry.get('mono')
    return max(0.0, time.monotonic() - mono) if _num(mono) else None


def is_fresh(entry: Dict[str, Any]) -> bool:
    """ADR-0063: a value whose age is unknown is not fresh."""
    age = age_of(entry)
    return age is not None and age <= max(3.0 * float(entry.get('interval') or 5), 60.0)


class Reader:
    """The live values of one request."""

    def __init__(self, config, registry, night: Optional[Callable[[Any, float], bool]] = None):
        """``night(device, quiet for s)``: a device of no installation is asleep, not missing."""
        self.config, self.registry, self.night = config, registry, night
        self._asleep: Dict[Tuple[str, Optional[str]], frozenset] = {}

    def units(self, src: Dict[str, Any]) -> Optional[list]:
        """The enabled devices a source reads; None: it no longer exists."""
        if src.get('device'):
            dev = self.config.get_device(src['device'])
            return None if dev is None else [d for d in [dev] if getattr(d, 'enabled', True)]
        if self.config.get_raw_endpoint(src['endpoint']) is None:
            return None
        rows = [d for d in self.config.endpoint_devices(src['endpoint'])
                if (not src.get('group') or (getattr(d, 'group_id', '') or 'units') == src['group'])
                and d.id not in src.get('_counted', ())]
        return [d for d in rows if getattr(d, 'enabled', True)] if rows else None

    def switched_off(self, src: Dict[str, Any]) -> list:
        """The units of an installation that are switched off: they count nothing now, but may
        have counted earlier today (EO-OFF-1)."""
        if not src.get('endpoint') or self.config.get_raw_endpoint(src['endpoint']) is None:
            return []
        return [d for d in self.config.endpoint_devices(src['endpoint'])
                if (not src.get('group') or (getattr(d, 'group_id', '') or 'units') == src['group'])
                and d.id not in src.get('_counted', ()) and not getattr(d, 'enabled', True)]

    def reached(self, src: Dict[str, Any]) -> Dict[str, Any]:
        """The devices a source reads, on or off: id → device."""
        return {d.id: d for d in [*(self.units(src) or []), *self.switched_off(src)]}

    def sources(self, role: str, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The sources of a role, each value once: a device can be named by itself and by its
        installation (F01). What an earlier one read is left out of the later one (``_counted``)."""
        out: List[Dict[str, Any]] = []
        seen: Dict[str, set] = {}
        for src in sources_of(role, cfg):
            ids, had = set(self.reached(src)), seen.setdefault(src['power'], set())
            both = ids & had
            had |= ids
            if both and both == ids:
                continue
            out.append({**src, '_counted': frozenset(both)} if both else src)
        return out

    def counted_twice(self, cfg: Dict[str, Any]) -> Dict[str, str]:
        """``{field: why}`` of the solar sources that read what another one reads."""
        errs: Dict[str, str] = {}
        rows = [(s, self.reached(s)) for s in sources_of('solar', cfg)]
        for i, (src, mine) in enumerate(rows):
            for other, theirs in rows[:i]:
                same = sorted(mine[d].name or d for d in set(mine) & set(theirs)) if src['power'] == other['power'] else []
                if same:
                    errs[f'solar[{i}]'] = f"{', '.join(same)} is already in another source: it would be counted twice"
                    break
                for a, b in ((mine, theirs), (theirs, mine)):
                    total = next((t for t in a.values() if role_is(t, 'site') and any(
                        role_is(d, 'inverter') and getattr(d, 'endpoint_id', '') == getattr(t, 'endpoint_id', '')
                        for d in b.values() if d.id not in a)), None)
                    if total is not None and getattr(total, 'endpoint_id', ''):
                        errs[f'solar[{i}]'] = (f"{total.name or total.id} is the total of its installation, whose inverters are in "
                                               "another source: they would be counted twice")
        return errs

    def name(self, src: Dict[str, Any]) -> str:
        if src.get('device'):
            dev = self.config.get_device(src['device'])
            return getattr(dev, 'name', '') or src['device']
        return (self.config.get_raw_endpoint(src['endpoint']) or {}).get('name') or src['endpoint']

    def store(self, dev) -> Dict:
        return self.registry.store_for(dev.id) or {}

    def asleep(self, dev) -> bool:
        """A PV unit quiet because the sun is down: the installation's own rule, and for a
        device on its own the one its alerts follow (NIGHT-DEV-1)."""
        ep, group = getattr(dev, 'endpoint_id', '') or '', getattr(dev, 'group_id', '') or None
        if ep:
            for g in (None, group):
                if (ep, g) not in self._asleep:
                    _agg.compute_endpoint_aggregates(self.config, self.registry, ep, group_id=g)
                    self._asleep[(ep, g)] = _agg.asleep_units(ep, g)
                if dev.id in self._asleep[(ep, g)]:
                    return True
            return False
        return bool(self.night is not None and self.night(dev, self.quiet_for(dev)))

    def makes_nothing(self, dev, quiet: Optional[float] = None, known: bool = False) -> bool:
        """A solar source with no recent power that is known to make 0 W: it is asleep, or it is
        the installation's own totals while every inverter under them is asleep (the datalogger
        wakes for a minute at night and gives no power then), or it still answers with no power in
        it since the sun got low (an inverter in standby: ``quiet``, how old its power is)."""
        if self.asleep(dev):
            return True
        if known and self.night is not None and self.night(dev, quiet):
            return True
        ep = getattr(dev, 'endpoint_id', '') or ''
        if not ep or not role_is(dev, 'site'):
            return False
        inverters = [d for d in self.config.endpoint_devices(ep)
                     if getattr(d, 'enabled', True) and role_is(d, 'inverter')]
        return bool(inverters) and all(self.asleep(d) for d in inverters)

    def quiet_for(self, dev) -> float:
        ages = [a for a in (age_of(e) for e in list(self.store(dev).values())) if a is not None]
        return min(ages) if ages else 0.0

    def power(self, role: str, src: Dict[str, Any]) -> Dict[str, Any]:
        """``{w, state, …}`` of one source. State: ok, asleep (0 W: the sun is down), partial (some
        units have no recent value: ``w`` is what is known), stale, missing, off (disabled), unit."""
        units = self.units(src)
        if units is None:
            return {'state': 'missing', 'w': None}
        if not units:
            return {'state': 'off', 'w': None}
        total, got, asleep, there, ages, said = 0.0, 0, 0, False, [], ''
        for dev in units:
            e = entry_of(self.store(dev), src['power'])
            there = there or e is not None
            if e is not None and _num(e.get('value')) and is_fresh(e):
                unit = str(e.get('unit') or 'W').strip()
                factor = None if unit == 'mW' else POWER.get(unit.lower())    # milliwatts are not megawatts
                if factor is None:
                    said = 'unit'
                    continue
                total += float(e['value']) * factor
                got += 1
                ages.append(age_of(e))
            elif role == 'solar' and self.makes_nothing(
                    dev, age_of(e) if e is not None else None,
                    known=e is not None or src['power'] in _fields(self.config, self.registry, dev)):
                asleep += 1
            elif e is not None and age_of(e) is not None:
                ages.append(age_of(e))
        if src.get('positive_is') == SIGNS[role][1]:
            total = -total
        out: Dict[str, Any] = {'w': round(total, 1) + 0.0, 'units': len(units), 'answering': got + asleep}
        if ages:
            out['age_s'] = round(max(ages), 1)
        if asleep == len(units):
            return {**out, 'w': 0.0, 'state': 'asleep'}
        if got + asleep == len(units):
            return {**out, 'state': 'ok'}
        if said:
            return {**out, 'w': None, 'state': said}
        if got:
            return {**out, 'state': 'partial'}
        # a device that was read and has no such value: it was renamed or removed there, unless its map still
        # has it (after a restart at night an inverter answers and gives no power yet)
        gone = not there and any(self.store(d) for d in units) \
            and not any(src['power'] in _fields(self.config, self.registry, d) for d in units)
        return {**out, 'w': None, 'state': 'missing' if gone else 'stale'}


_RANK = ('ok', 'asleep', 'partial', 'stale', 'off', 'unit', 'missing')


def _role(reader: Reader, role: str, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    rows = [(s, reader.power(role, s)) for s in reader.sources(role, cfg)]
    if not rows:
        return None
    states = [r['state'] for _s, r in rows]
    known = [r['w'] for _s, r in rows if r['w'] is not None]
    if all(s in ('ok', 'asleep') for s in states):
        state = 'ok' if 'ok' in states else 'asleep'
    elif known and any(s in ('ok', 'partial') for s in states):
        state = 'partial'
    else:
        state = max(states, key=_RANK.index)
    out: Dict[str, Any] = {'state': state, 'w': round(sum(known), 1) if known and state in _RANK[:3] else None,
                           'names': [reader.name(s) for s, _r in rows],
                           'refs': [{k: s[k] for k in ('device', 'endpoint') if k in s} for s, _r in rows]}
    ages = [r['age_s'] for _s, r in rows if r.get('age_s') is not None]
    if ages:
        out['age_s'] = max(ages)
    if role == 'battery' and rows[0][0].get('soc'):
        for dev in (reader.units(rows[0][0]) or [])[:1] if rows[0][0].get('device') else []:
            e = entry_of(reader.store(dev), rows[0][0]['soc'])
            if e is not None and _num(e.get('value')) and is_fresh(e):
                out['soc'] = round(float(e['value']), 1)
    return out


def now(config, registry, night=None) -> Dict[str, Any]:
    """The four powers and whether they add up. ``balance`` is there only when every role is
    answered for (a source with a value, or said not to exist)."""
    cfg = stored(config)
    out: Dict[str, Any] = {'configured': bool(set(cfg) - {'absent'}), 'roles': {}, 'balance': None}
    if not out['configured']:
        return out
    reader = Reader(config, registry, night)
    roles = out['roles']
    for role in SIGNS:
        got = _role(reader, role, cfg)
        if got is not None:
            roles[role] = got
    absent = set(cfg.get('absent') or ())
    unsaid = [r for r in ('solar', 'grid', 'battery') if r not in roles and r not in absent]
    out['unsaid'] = unsaid
    if unsaid or (absent >= {'solar', 'battery'} and 'load' not in roles):
        return out                              # only the grid is known: it is the grid, not a balance
    good = ('ok', 'asleep')
    solar, grid, batt = (roles.get(r, {'w': 0.0, 'state': 'ok'}) for r in ('solar', 'grid', 'battery'))
    whole = all(r['state'] in good for r in (solar, grid, batt))
    if 'load' not in roles:
        load: Dict[str, Any] = {'state': 'unknown', 'w': None, 'calculated': True}
        if whole:
            w = solar['w'] + grid['w'] - batt['w']
            if w >= 0:
                load.update(state='ok', w=round(w, 1))
            elif -w <= tolerance(solar['w'], grid['w'], batt['w']):
                load.update(state='ok', w=0.0)
            else:
                load['state'] = 'disagree'
        roles['load'] = load
    if whole and roles['load']['state'] == 'ok':
        load_w = roles['load']['w']
        src = {'solar': max(0.0, solar['w']), 'battery': max(0.0, -batt['w']), 'grid': max(0.0, grid['w'])}
        use = {'load': max(0.0, load_w), 'battery': max(0.0, batt['w']), 'grid': max(0.0, -grid['w'])}
        diff = sum(src.values()) - sum(use.values())
        out['balance'] = {'from': src, 'to': use,
                          'difference': round(diff, 1) if abs(diff) > tolerance(*src.values(), *use.values()) else 0.0}
    return out


def tolerance(*powers: float) -> float:
    return max(TOLERANCE_W, TOLERANCE_PCT / 100.0 * max((abs(p) for p in powers), default=0.0))


# ── energy today ─────────────────────────────────────────────────────────────

def _unit_of(config, dev, field: str) -> str:
    try:
        regs, _g = config.load_device_registers(dev, shared=True)
        return next((str(r.unit or '') for r in regs if r.name == field), '')
    except Exception:  # noqa: BLE001 — not known
        return ''


def is_daily(config, dev, field: str) -> bool:
    """The field already is today's total (its register says so, or its name does)."""
    try:
        regs, _g = config.load_device_registers(dev, shared=True)
        reg = next((r for r in regs if r.name == field), None)
        if reg is not None and getattr(reg, 'daily', False):
            return True
    except Exception:  # noqa: BLE001 — the name still tells
        pass
    return bool(_DAILY.search(field.lower()))


def counted(live: Optional[float], before: Optional[Tuple[float, float]], first: Optional[Tuple[float, float]],
            last: Optional[Tuple[float, float]], midnight: float, until: Optional[float] = None) -> Dict[str, Any]:
    """Energy since ``midnight`` from one counter: ``live`` its value now (None: not read today),
    and out of the history ``(value, epoch)`` pairs: the last one before midnight, today's first and
    today's last. ``{v}``, with ``since`` when the start of the day was not seen and ``until`` when its
    present was not (the meter went quiet: ``until`` says when), or ``{why}``."""
    end = live if live is not None else (last[0] if last else None)
    if live is None and last:
        until = last[1]
    if end is None:
        return {'why': 'no value today'}
    base, since = None, None
    if before is not None:
        base = before[0]
        gap = midnight - before[1]
        step = (first[0] - base) if first else 0.0
        if gap > 7200 and first is None and end > base:
            return {'why': 'no history'}        # which day it was counted in is not known
        # nothing recorded for hours around midnight, and it moved meanwhile: part of
        # that was yesterday. A small part does not matter
        if gap > 7200 and first and step > max(0.01 * abs(end - base), 0.0):
            base, since = first
    elif first is not None:
        base = first[0]
        since = first[1] if first[1] - midnight > 900 else None
    if base is None:
        return {'why': 'no history'}
    if end < base:
        return {'why': 'counter reset'}
    out: Dict[str, Any] = {'v': end - base}
    if since is not None:
        out['since'] = since
    if until is not None:
        out['until'] = until
    return out


def items(config, registry, night, cfg: Dict[str, Any], midnight: float,
          dark_from: Optional[Callable[[str], Optional[float]]] = None) -> List[Dict[str, Any]]:
    """One row per counter to be read: ``{role, energy, dev, field, factor, live, until, daily,
    asleep, dark_from}``; ``until``: when a counter that went quiet was last read; ``dark_from``:
    since when it has been dark at a unit that sleeps. A source that is gone or switched off is a
    row with only its ``why``: what it counted today is not known."""
    reader, out = Reader(config, registry, night), []
    for role, energies in ENERGIES.items():
        for src in reader.sources(role, cfg):
            for energy in energies:
                field = src.get(energy)
                if not field:
                    continue
                units = reader.units(src)
                if not units:
                    out.append({'role': role, 'energy': energy, 'dev': None, 'field': field, 'factor': None,
                                'daily': False, 'live': None, 'asleep': False,
                                'why': 'source missing' if units is None else 'source off'})
                for dev in units or []:
                    e = entry_of(reader.store(dev), field)
                    asleep = role == 'solar' and reader.asleep(dev)
                    # asleep since before a restart: nothing read yet, its map still knows the unit (EO-NIGHT-4)
                    unit = str((e or {}).get('unit') or _unit_of(config, dev, field)).strip().lower()
                    seen = (e or {}).get('ts')
                    live = float(e['value']) if e is not None and _num(e.get('value')) else None
                    quiet = e is not None and _num(seen) and not is_fresh(e)
                    out.append({'role': role, 'energy': energy, 'dev': dev, 'field': field,
                                'factor': ENERGY.get(unit), 'daily': is_daily(config, dev, field),
                                'live': live if _num(seen) and seen >= midnight else None,
                                'until': seen if quiet else None,
                                'asleep': asleep,
                                'dark_from': dark_from(getattr(dev, 'endpoint_id', '') or dev.id)
                                if asleep and dark_from is not None else None})
                for dev in reader.switched_off(src) if units else []:
                    e = entry_of(reader.store(dev), field) or {}
                    seen = e.get('ts') if _num(e.get('ts')) and e['ts'] >= midnight else None
                    unit = str(e.get('unit') or _unit_of(config, dev, field)).strip().lower()
                    out.append({'role': role, 'energy': energy, 'dev': dev, 'field': field, 'off': True,
                                'factor': ENERGY.get(unit), 'daily': is_daily(config, dev, field),
                                'live': float(e['value']) if seen and _num(e.get('value')) else None,
                                'until': seen, 'asleep': False, 'dark_from': None})
    return out


def today(rows: List[Dict[str, Any]], history: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]],
          cfg: Dict[str, Any], midnight: float) -> Dict[str, Any]:
    """``{role: {energy: {kwh, since?, partial?, why?}}}``; ``history(row)`` answers
    ``{before, first, last}`` (None: it could not be asked)."""
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        # asleep says only that it is dark now: whether it was at work until then is another matter
        dark = row.get('dark_from') if row['asleep'] else None
        unwoken = dark is not None and dark <= midnight
        h = history(row) if not row.get('why') and (row.get('off') or not row['daily']) else None
        if row.get('off') and row['live'] is None and not (h and h.get('last')):
            continue                            # off since before today: no part of today
        if row.get('why'):
            got: Dict[str, Any] = {'why': row['why']}
        elif row['factor'] is None:
            got = {'why': 'no unit' if row['live'] is None else 'not an energy'}
        elif row['daily'] and row.get('off') and row['live'] is None:
            got = {'v': h['last'][0], 'until': h['last'][1]}
        elif row['daily']:
            got = ({'v': row['live'], 'until': row.get('until')} if row['live'] is not None else
                   {'v': 0.0} if unwoken else {'why': 'no value today'})
        else:
            got = {'why': 'no history'} if h is None else counted(
                row['live'], h.get('before'), h.get('first'), h.get('last'), midnight, row.get('until'))
            if 'v' not in got and got['why'] == 'no value today' and unwoken and h and h.get('before'):
                got = {'v': 0.0}                # it has not woken yet
        cell = out.setdefault(row['role'], {}).setdefault(row['energy'], {'kwh': None, 'of': 0, 'got': 0})
        cell['of'] += 1
        if 'v' in got:
            cell['got'] += 1
            cell['kwh'] = (cell['kwh'] or 0.0) + got['v'] * row['factor']
            if got.get('since'):
                cell['since'] = max(cell.get('since') or 0, got['since'])
            if got.get('until') and (dark is None or got['until'] < dark):   # else its day is whole
                cell['until'] = min(cell.get('until') or got['until'], got['until'])
        else:
            cell['why'] = got['why']
    for role in out.values():
        for cell in role.values():
            if cell['kwh'] is not None:
                cell['kwh'] = round(cell['kwh'], 2)
                if cell['got'] < cell['of']:
                    cell['partial'] = True
    # the consumption by the same balance, only from whole figures
    absent = set(cfg.get('absent') or ())
    if 'load' not in cfg and absent < {'solar', 'battery'}:
        total, whole = 0.0, True
        for role in ('solar', 'grid', 'battery'):
            if role in absent:
                continue
            for energy, way in ENERGIES[role].items():
                cell = out.get(role, {}).get(energy) or {}
                asked = all(s.get(energy) for s in sources_of(role, cfg)) and role in cfg
                if not asked or cell.get('kwh') is None or cell.get('partial') or cell.get('since') \
                        or cell.get('until'):
                    whole = False
                    break
                total += way * cell['kwh']
        if whole and total >= 0:
            out['load'] = {'energy': {'kwh': round(total, 2), 'calculated': True}}
    return out


def midnight_of(tz_name: str, at: Optional[float] = None) -> Tuple[float, str]:
    """The epoch of the local midnight before ``at`` and the local date."""
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(tz_name)
    except Exception:  # noqa: BLE001 — an unknown zone name: UTC, never a failed page
        tz = ZoneInfo('UTC')
    d = datetime.fromtimestamp(time.time() if at is None else at, tz)
    return d.replace(hour=0, minute=0, second=0, microsecond=0, fold=0).timestamp(), d.date().isoformat()


# ── what the setup dialog offers ─────────────────────────────────────────────

def _fields(config, registry, dev) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    try:
        for r in config.load_device_registers(dev, shared=True)[0]:
            out[r.name] = {'name': r.name, 'label': r.label or r.name, 'unit': r.unit or '', 'value': None}
    except Exception:  # noqa: BLE001 — what it has read is still offered
        pass
    for e in list((registry.store_for(dev.id) or {}).values()):
        if e.get('name'):
            row = out.setdefault(e['name'], {'name': e['name'], 'label': e.get('label') or e['name'], 'unit': ''})
            row.update(unit=e.get('unit') or row['unit'],
                       value=e['value'] if _num(e.get('value')) and is_fresh(e) else None)
    return out


def offered(config, registry, templates) -> List[Dict[str, Any]]:
    """Devices and installation groups with a power, and their power / energy / % fields."""
    def split(rows):
        def of(units):
            return sorted((r for r in rows if r['unit'].strip().lower() in units), key=lambda r: r['label'].lower())
        return {'power': of(POWER), 'energy': of(ENERGY), 'percent': of({'%'})}
    out, groups = [], {}
    for dev in config.devices:
        rows = _fields(config, registry, dev)
        kind = device_kind(dev, templates)[0]
        fields = split(rows.values())
        if not fields['power']:
            continue
        one = {'device': dev.id, 'name': getattr(dev, 'name', '') or dev.id, 'kind': kind, 'fields': fields}
        out.append(one)
        if getattr(dev, 'endpoint_id', ''):
            key = (dev.endpoint_id, getattr(dev, 'group_id', '') or 'units')
            one['of'] = '/'.join(key)
            groups.setdefault(key, []).append((dev, kind, rows))
    for (ep, group), rows in groups.items():
        raw = config.get_raw_endpoint(ep) or {}
        label = next((g.get('name') for g in raw.get('groups') or [] if g.get('id') == group), '') or group
        # only what every unit has can be added up; the value shown is the sum
        names = set.intersection(*(set(r) for _d, _k, r in rows))
        both = []
        for n in names:
            vals = [r[n].get('value') for _d, _k, r in rows]
            both.append({**rows[0][2][n], 'value': sum(vals) if all(v is not None for v in vals) else None})
        out.append({'endpoint': ep, 'group': group, 'units': len(rows), 'kind': rows[0][1],
                    'name': f"{raw.get('name') or ep}: {label}", 'fields': split(both)})
    return out


def proposal(sources: List[Dict[str, Any]], grid_role: Callable[[str], Dict[str, Any]]) -> Dict[str, Any]:
    """A first guess for the dialog; it is stored only once a person has looked at it.
    ``grid_role(device)`` answers the device's ``grid_connection`` attribute."""
    def has(s, kind, name):
        return any(f['name'] == name for f in s['fields'][kind])

    def base(s, power, sign):
        return {**{k: s[k] for k in ('device', 'endpoint', 'group') if k in s}, 'power': power, 'positive_is': sign}

    def energies(row, s, **names):
        for key, options in names.items():
            hit = next((n for n in options if has(s, 'energy', n)), None)
            if hit:
                row[key] = hit
        return row
    out: Dict[str, Any] = {}
    devices = [s for s in sources if s.get('device')]
    for s in devices:
        at = grid_role(s['device']) or {}
        if at.get('role') == 'connection_point' and has(s, 'power', 'power_active_total'):
            out['grid'] = energies(base(s, 'power_active_total', at.get('positive_is') or 'import'), s,
                                   energy_in=('energy_active_import',), energy_out=('energy_active_export',))
            break
    if 'grid' not in out:
        s = next((s for s in devices if has(s, 'power', 'power_grid')), None)
        if s:
            out['grid'] = energies(base(s, 'power_grid', 'import'), s,
                                   energy_in=('energy_active_import', 'grid_energy_import_total'),
                                   energy_out=('energy_active_export', 'grid_energy_export_total'))
    stores = ('battery_power', 'power_battery')
    # the battery: the system's total, else the whole bank, else a battery. Its own meter
    # first when it is the only one that also counts the energy; never one pack of several
    banks = [s for s in sources if s.get('endpoint') and s.get('units', 1) > 1]
    parts = {f"{s['endpoint']}/{s['group']}" for s in banks}
    rank = {'site': 1, 'battery': 3, 'inverter': 4}
    alone = [s for s in devices if s['kind'] == 'battery' and s.get('of') not in parts]
    if len([s for s in alone if has(s, 'energy', 'charged_energy')]) == 1 == len(alone):
        rank['battery'] = 0
    whole = [s for s in devices if s.get('of') not in parts and (s['kind'] != 'battery' or len(alone) == 1)] + [s for s in banks if s['kind'] == 'battery']
    for s in sorted(whole, key=lambda s: 2 if s.get('endpoint') else rank.get(s['kind'], 5)):
        power = next((b for b in stores if has(s, 'power', b)), None)
        if power:
            # the canonical site value is negative while charging, a device's own is positive
            row = base(s, power, 'discharging' if power == 'power_battery' else 'charging')
            if has(s, 'percent', 'soc') and s.get('device'):
                row['soc'] = 'soc'
            out['battery'] = energies(row, s, energy_in=('charged_energy', 'battery_energy_charged_total'),
                                      energy_out=('discharged_energy', 'battery_energy_discharged_total'))
            break
    # solar: PV power where something has it. An inverter's AC output only where nothing here
    # knows of a battery: a hybrid's output is the battery too, and not every one says so
    pv = [s for s in sources if s['kind'] in ('inverter', 'site') and has(s, 'power', 'power_pv')]
    battery = any(s['kind'] == 'battery' or has(s, 'percent', 'soc') or any(has(s, 'power', b) for b in stores)
                  for s in sources)
    ac = [] if battery else [s for s in sources if s['kind'] == 'inverter' and has(s, 'power', 'power_active_total')]
    for rows, power in ((ac, 'power_active_total'), (pv, 'power_pv')):
        s = next((s for s in rows if s.get('endpoint')), None) or (rows[0] if rows else None)
        if s:
            out['solar'] = [energies(base(s, power, 'generation'), s, energy=(
                'energy_active_generated', 'energy_active_export', 'energy_active_total', 'energy_today')
                if rows is ac else ('energy_today', 'energy_lifetime'))]
            break
    return out
