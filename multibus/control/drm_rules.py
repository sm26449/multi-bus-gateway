# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Who carries out the grid operator's order (ADR-0099): the order is only numbers, the rules that read them act.

Asked by the page DRM and by every page's status, so it is judged in one place.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, Iterable, List, Set

from multibus.control.drm import STOPS

_READS = re.compile(r'(?<![\w.-])drm\.(\w+)')
_NAMES = re.compile(r'(?<![\w.-])[\w-]+\.\w+')
# the room worked out in the rule itself: the limit, and a meter with the sign written beside it
_OWN = re.compile(r'(?<![\w.-])drm\.export_limit_w\s*(?P<op>[+-])\s*(?P<m>[\w-]+)\.power_active_total\b'
                  r'|(?<![\w.-])(?P<m2>[\w-]+)\.power_active_total\s*\+\s*drm\.export_limit_w\b')
_LIMIT = {'export_limit_w', 'room_pct'}
CALCS_EVERY_S = 15.0                              # the formulas are files: not read at each question


def readers(rules: Dict[str, Any], errors: Dict[str, str], states: Dict[Any, Any], calcs: Dict[str, Set[str]],
            now: Dict[str, Any], wall: float) -> List[Dict[str, Any]]:
    """The rules that read the order, with what of it. ``armed``: it may act. ``held``: armed, but a person paused or forced
    it, so now it does not follow what it reads. ``own_sign``: the sign of the meter is written in the rule, as for a
    meter that counts import or export as positive; ``sign_wrong``: the meter is set the other way. ``calcs``: the
    calculated values that read the order themselves."""
    out = []
    for rid, rule in list(rules.items()):
        texts = [str(e or '') for e in (rule.signal, rule.when, rule.release)]
        reads = {w for t in texts for w in _READS.findall(t)} | {w for t in texts for n in _NAMES.findall(t) for w in calcs.get(n, ())}
        if not reads:
            continue
        own = _OWN.search(str(rule.signal or ''))
        sign = None if not own else 'export' if own['op'] == '-' else 'import'
        mine = [st for (r, _dev), st in list(states.items()) if r == rid]
        out.append({'id': rid, 'label': rule.label or rid, 'armed': rule.enabled and rule.mode == 'armed' and rid not in errors,
                    'held': any(st.forced or (st.paused_until or 0) > wall for st in mine), 'reads': sorted(reads),
                    'target': {k: v for k, v in (rule.target or {}).items() if not k.startswith('_')},
                    'meter': next(iter(re.findall(r'([\w-]+)\.power_active_total', str(rule.signal or ''))), None),
                    'own_sign': sign, 'sign_wrong': bool(own and (own['m'] or own['m2']) == now.get('meter') and sign != now.get('positive_is'))})
    return out


def carried(rows: Iterable[Dict[str, Any]], modes: Iterable[str]) -> Dict[str, str]:
    """For each thing that is set up (limit, stop, disconnect): `armed`, `held` (paused or forced by a person), `none`."""
    out = {}
    for mode in modes:
        want = {mode} if mode in STOPS else _LIMIT
        found = [r for r in rows if r['armed'] and want & set(r['reads'])]
        out[mode] = 'armed' if any(not r['held'] for r in found) else 'held' if found else 'none'
    return out


class OrderRules:
    """Both of them, for the gateway as it runs."""

    def __init__(self, config: Any, state: Any):
        self._config, self._state = config, state
        self._calcs: Dict[str, Set[str]] = {}
        self._at = float('-inf')

    def _formulas(self) -> Dict[str, Set[str]]:
        if time.monotonic() - self._at >= CALCS_EVERY_S:
            got = {}
            for dev in self._config.devices:
                for c in self._config.load_calculated(dev.id):
                    reads = set(_READS.findall(str(c.get('expr') or '')))
                    if reads and c.get('name'):
                        got[f"{dev.id}.{c['name']}"] = reads
            self._calcs, self._at = got, time.monotonic()
        return self._calcs

    def rows(self, now: Dict[str, Any]) -> List[Dict[str, Any]]:
        rt = self._state.rules_runtime
        return readers(rt.rules, rt.errors, rt.states, self._formulas(), now, rt._clock())

    def told(self, now: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The same for the page DRM, each with what it writes to."""
        return [{**r, 'drives': self._drives(r['id'], r['target'])} for r in self.rows(now)]

    def _drives(self, rid: str, target: Dict[str, Any]) -> Dict[str, Any]:
        """What a rule writes to, in the names a person gave: ``{name, command}``. Not whether that stops or limits
        anything: nothing here can tell (D05)."""
        dev, where = target.get('device'), target.get('endpoint')
        cfg = self._config.get_device(dev) if dev else None
        name = (cfg.name or dev) if cfg else dev if dev else f"{(self._config.get_raw_endpoint(where) or {}).get('name') or where} / {target.get('group')}"
        asks = self._state.rules_runtime.drives({'id': rid, 'target': target, 'live': {}})['asks']
        return {'name': name, 'command': asks.get('command') or target.get('command')}

    def status(self) -> Any:
        """What every page is told (/api/status); None where no input is set up and nothing is stopped."""
        brief = self._state.drm.brief()
        return None if brief is None else {**brief, 'carried': carried(self.rows({}), brief['modes'])}
