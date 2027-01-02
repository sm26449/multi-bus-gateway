# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The grid operator's order for the whole plant (DRM, ADR-0099).

The operator's equipment closes contacts; a board the gateway already reads (ESP over MQTT, a Modbus
module) brings them in as 0 or 1. Here each input is told what it means, in one of two ways, both about
the power exported to the grid and both in percent of the connection limit:

    reduce    the export is reduced by X %      →  limit × (100 − X) / 100
    maximum   the export is X % at most         →  limit × X / 100

Two more are no percent (one press stops everything): ``stop`` (the plant stops producing) and ``disconnect`` (it stops, then its
contactor opens). They stay after the contact is released, until a person ends them on the page: a plant does not start
again because somebody let go of a button. For the rules they are ``drm.stop`` and ``drm.disconnect``. This is an
operating stop. It is not the emergency stop of a machine, which is wired and needs no program.

Several at once: the smallest. None: the connection limit itself (``max_export_kw`` of the meter at the
grid connection). So there is always one number, ``drm.export_limit_w``, and the export cap of the plant
is one rule that reads it. This module writes to no device: the rules do.

An input is a level, not an event. The last one known stands while its board is silent and over a
restart (``drm_state.json``): silence is never "no order". While an input was never read and nothing is
remembered of it, the order is not known, and nothing here lets a rule raise the plant.

What the export rule follows is ``drm.room_pct``: the room left under the limit, with the meter's sign
applied, and what to do without a meter or without a known order already in it (``_room``).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import yaml

from multibus.core import role as gateway_role
from multibus.core import write_gate
from multibus.core.config.tree_store import _fsync_dir
from multibus.core.config.util import open_like

logger = logging.getLogger(__name__)

ID = 'drm'                                        # what a formula calls it: drm.export_limit_w
TOPIC = 'mbg/drm/state'
LIMITS = ('reduce', 'maximum')
STOPS = ('stop', 'disconnect')                    # latched; the second does the first too
MODES = LIMITS + STOPS
MAX_INPUTS = 256                                   # no plant has so many: this only stops a file gone wrong
EVERY_S = 1.0
STEADY = 2                                        # readings that must agree before a level counts (a contact bounces)
SILENT_S = 120.0                                  # how long a board may be silent before it is said
METER_OLD_S = 30.0                                 # a reading of the meter older than this says nothing of the room
LOG_KEPT = 100
NAMES = ('export_limit_w', 'connection_limit_w', 'order_pct', 'order_active', 'order_known', 'stop', 'disconnect',
         'export_w', 'room_pct')                   # what formulas and rules read as drm.<name>
SETUP = '(limit)'                                  # beside the boards in what is said; no device id has brackets
METER, FILE = '(meter)', '(file)'
GONE = "drm.yaml is gone: the inputs it held are kept as they were; save them again on the DRM page"
TAKEN = ("a device or an installation already has the id 'drm', and formulas would read it instead of the order: "
         "add it again under another id, and change the rules that name it")
_MISSING = {'no_limit': "the meter at the grid connection has no 'Largest export allowed'",
            'no_meter': 'no meter is marked as the one at the grid connection, or the chosen one is gone',
            'many_meters': 'several meters are marked as the one at the grid connection and none is chosen'}
_WORDS = {'on': 1, 'true': 1, 'closed': 1, 'off': 0, 'false': 0, 'open': 0}


def level_of(value: Any) -> Optional[int]:
    """0 or 1 of what a device says, or None when it is neither."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value) if value in (0, 1) else None
    text = str(value if value is not None else '').strip().lower()
    return int(text) if text in ('0', '1') else _WORDS.get(text)


def share_of(row: Dict) -> float:
    if row['mode'] in STOPS:
        return 1.0                                # says nothing about the export
    pct = float(row['percent'])
    return ((100.0 - pct) if row['mode'] == 'reduce' else pct) / 100.0


def key_of(row: Dict) -> str:
    return f"{row['device']}.{row['field']}"


def is_input(reg: Any) -> bool:
    """A contact that a board reads: its template puts it under ``inputs`` and it is 0 or 1. A relay, a pump or a
    status bit of an inverter is not one, whatever it reads."""
    enum = getattr(reg, 'enum', None)
    if str(getattr(reg, 'category', '') or '') != 'inputs':
        return False
    return {str(k) for k in enum} == {'0', '1'} if enum else str(getattr(reg, 'register_type', '')) == 'discrete'


def words_of(row: Dict) -> str:
    return row.get('label') or key_of(row)


def validate_drm(raw: Any) -> List[str]:
    """The shape alone; whether a device reads the field is said while it is shown."""
    if not isinstance(raw, dict):
        return ["an object {meter, inputs}"]
    errs = [f"{k}: not a field here (meter, inputs)" for k in sorted(map(str, raw)) if k not in ('meter', 'inputs')]
    if not isinstance(raw.get('meter', ''), str):
        errs.append("meter: the id of the meter at the grid connection")
    rows = raw.get('inputs', [])
    if not isinstance(rows, list):
        return errs + ["inputs: a list"]
    if len(rows) > MAX_INPUTS:
        errs.append(f"inputs: {MAX_INPUTS} at most")
    seen = set()
    for i, r in enumerate(rows):
        at = f"inputs[{i}]"
        if not isinstance(r, dict):
            errs.append(f"{at}: an object {{device, field, mode, percent}}")
            continue
        errs += [f"{at}.{k}: not a field of an input" for k in sorted(map(str, r)) if k not in ('device', 'field', 'label', 'active', 'mode', 'percent')]
        named = [isinstance(r.get(k), str) and bool(r[k].strip()) for k in ('device', 'field')]
        errs += [f"{at}.{k}: which one" for k, ok in zip(('device', 'field'), named) if not ok]
        if all(named):
            if key_of(r) in seen:
                errs.append(f"{at}: {key_of(r)} is here twice")
            seen.add(key_of(r))
        if not isinstance(r.get('label', ''), str) or len(r.get('label', '')) > 40:
            errs.append(f"{at}.label: a text of at most 40 characters")
        if isinstance(r.get('active', 1), bool) or r.get('active', 1) not in (0, 1):
            errs.append(f"{at}.active: 1 (the order stands while it reads 1) or 0")
        if r.get('mode') not in MODES:
            errs.append(f"{at}.mode: {' or '.join(MODES)}")
        pct = r.get('percent')
        if r.get('mode') in STOPS:
            if pct is not None:
                errs.append(f"{at}.percent: {r['mode']} has none")
        elif isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 <= pct <= 100:
            errs.append(f"{at}.percent: 0..100")
    return errs


def _write_durable(path: Path, text: str) -> None:
    """Whole or not at all, also when the power goes: an order and a stop must be there after it."""
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open_like(tmp, path) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_dir(path.parent)


class DrmStore:
    """``config/drm.yaml``: ``drm: {meter, inputs}``. ``missing``: there was no file at the last load."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.load_error: Optional[str] = None
        self.missing = False

    def load(self) -> Dict[str, Any]:
        self.load_error, self.missing = None, False
        try:
            doc = yaml.safe_load(self.path.read_text(encoding='utf-8'))
            raw = doc.get('drm') if isinstance(doc, dict) else None      # cut short or emptied is damaged, not "no inputs"
            errs = validate_drm(raw)
            if not errs and 'inputs' not in raw:
                errs = ["inputs: missing; a plant without inputs has an empty list"]      # every save writes the list
            if errs:
                raise ValueError('; '.join(errs))
        except FileNotFoundError:
            raw, self.missing = {}, True
        except Exception as e:  # noqa: BLE001
            self.load_error = str(e)
            logger.error("drm.yaml unreadable: %s", e)
            raw = {}
        return {'meter': raw.get('meter', ''), 'inputs': [dict(r) for r in raw.get('inputs') or []]}

    def save(self, raw: Dict, since: Optional[int] = None) -> None:
        with write_gate.writing(self.path, since):
            _write_durable(self.path, yaml.safe_dump({'drm': raw}, sort_keys=False, allow_unicode=True))


class Deps(NamedTuple):
    """The gateway's own ways, given by the composition root."""
    read: Callable               # (device id, field) → (value, age in s) — (None, None) when nothing was read
    board: Callable              # (device id) → None when it answers, else why not, in words
    points: Callable             # () → [(meter id, max_export_kw or None, 'import' | 'export' | None)]
    publisher: Callable = lambda: None
    alerts: Any = None
    events: Any = None
    taken: Callable = lambda: False   # a device or an installation has the id 'drm' (3.105 allowed it)


class Drm:
    def __init__(self, deps: Deps, store: DrmStore, state_path: Path, *, clock: Callable[[], float] = time.time,
                 mono: Callable[[], float] = time.monotonic):
        self.d, self.store, self.state_path = deps, store, Path(state_path)
        self._clock, self._mono = clock, mono
        self._lock = threading.RLock()
        self._levels: Dict[str, Dict[str, Any]] = {}          # input → {'level', 'at'}: the last one known
        self._seen: Dict[str, Tuple[int, int]] = {}           # input → (a new level, how many times in a row)
        self._mark: Dict[str, float] = {}                     # input → when what is known of it was measured, or came from the partner
        self._quiet: Dict[str, float] = {}                    # board → since when it does not answer
        self._why: Dict[str, str] = {}
        self._alerted: set = set()
        self._latched: Dict[str, Dict[str, Any]] = {}         # 'stop' | 'disconnect' → {'at', 'by', 'asked'}: since when, who, the last time
        self._log: deque = deque(maxlen=LOG_KEPT)
        self._now: Optional[Dict[str, Any]] = None            # the order as last worked out
        self._brief: Optional[Dict[str, Any]] = None          # what every page is told of it
        self._listed: Optional[str] = None                    # what the alarm list was told of the stop; None: not told yet
        self._told: Optional[Tuple] = None                    # what rules read, in one piece: they ask without the lock
        self._metered: Optional[float] = None                 # the last reading of the meter; at first, the start
        self._line_at: Optional[float] = None                 # when the last line of the log began, by this process's clock
        self._said: Tuple = ()
        self._unsaved = False
        self._ha_sent: set = set()                            # the entities announced, to take back
        self._over = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._good: Dict[str, Any] = {'meter': '', 'inputs': []}    # the last configuration that could be read
        self.fault: Optional[str] = None                      # why the configuration in use is not the file's
        self.cfg: Dict[str, Any] = self._good
        whole = self._recall()
        self._take()
        if not whole and (self.fault or store.missing or any(r['mode'] in STOPS for r in self.cfg['inputs'])):
            # what was remembered is lost, and a stop may have been in it: only a person lifts a stop
            self._latched['stop'] = {'at': round(clock(), 1), 'by': f'{self.state_path.name} (damaged)'}
            self._unsaved = True

    # ── life ──
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name='drm', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._over.set()
        if self._thread is not None:
            self._thread.join(3)

    def _loop(self) -> None:
        while not self._over.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 — the value grows old meanwhile, and the rules see that
                logger.exception("drm")
            self._over.wait(EVERY_S)

    def reload(self) -> None:
        """After a save, a restore or an import."""
        with self._lock:
            self._take()
            here = {key_of(r) for r in self.cfg['inputs']}
            for d in (self._levels, self._mark, self._seen):      # one that comes back is read anew
                for k in [k for k in d if k not in here]:
                    del d[k]
        self.tick()

    def _take(self) -> None:
        """The file's configuration; the last good one when the file is damaged, or gone while inputs were set up:
        neither lifts an order, nor does a restart after it. An empty list in the file does."""
        got = self.store.load()
        self.fault = self.store.load_error or (GONE if self.store.missing and self._good['inputs'] else None)
        if self.fault:
            self.cfg = self._good
        else:
            self.cfg = got
            if got != self._good:
                self._good, self._unsaved = got, True

    def revision(self) -> str:
        """What a save may name to be refused when somebody else saved meanwhile."""
        return hashlib.sha256(json.dumps(self.cfg, sort_keys=True).encode()).hexdigest()[:16]

    # ── a standby partner (ADR-0099: the last level and a stop are known on both) ──
    def export_mirror(self) -> Dict[str, Any]:
        with self._lock:
            return {'levels': {k: dict(v) for k, v in self._levels.items()}, 'latched': {k: dict(v) for k, v in self._latched.items()}}

    def import_mirror(self, doc: Dict[str, Any]) -> None:
        """The active gateway's word, whole: a stop it holds, and one that was ended there."""
        levels, latched = self._parsed(doc)
        with self._lock:
            if (levels, latched) != (self._levels, self._latched):
                # what the partner knows is newer than what was measured here before it came
                self._mark.update({k: self._mono() for k, v in levels.items() if v['level'] != (self._levels.get(k) or {}).get('level')})
                self._levels, self._latched, self._unsaved = levels, latched, True
        self.tick()

    @staticmethod
    def _parsed(doc: Dict[str, Any]) -> Tuple[Dict, Dict]:
        return ({str(k): {'level': int(v['level']), 'at': float(v['at'])} for k, v in doc['levels'].items() if v.get('level') in (0, 1)},
                {k: {'at': float(v['at']), 'by': str(v['by']), **({'asked': float(v['asked'])} if v.get('asked') else {})}
                 for k, v in (doc.get('latched') or {}).items() if k in STOPS})

    # ── what is remembered ──
    def _copies(self) -> Tuple[Path, Path]:
        """The state and its second copy, written after it: one of them is whole whatever happened to the other."""
        return self.state_path, self.state_path.with_name('drm_state.bak.json')

    def _recall(self) -> bool:
        """False when something was remembered and none of it can be read."""
        damaged = False
        for path in self._copies():
            try:
                doc = json.loads(path.read_text(encoding='utf-8'))
                levels, latched = self._parsed(doc)
                log = [x for x in doc.get('log') or [] if isinstance(x, dict)]
                ha = {str(x) for x in doc.get('ha') or []}
                good = doc['config'] if doc.get('config') and not validate_drm(doc['config']) else None
            except FileNotFoundError:
                continue
            except Exception as e:  # noqa: BLE001
                damaged = True
                logger.error("%s unreadable: %s", path.name, e)
                continue
            self._levels, self._latched, self._ha_sent = levels, latched, ha
            self._log.extend(log)
            self._good = {'meter': good.get('meter', ''), 'inputs': good.get('inputs') or []} if good else self._good
            if path != self.state_path:
                logger.error("%s is taken from its second copy", self.state_path.name)
                self._unsaved = True
            return True
        return not damaged

    def _remember(self) -> None:
        try:
            text = json.dumps({'levels': self._levels, 'latched': self._latched, 'log': list(self._log),
                               'ha': sorted(self._ha_sent), 'config': self._good})
            for path in self._copies():
                _write_durable(path, text)
            self._unsaved = False
        except OSError as e:
            if not self._unsaved:
                logger.error("drm_state.json: the last order is not kept over a restart: %s", e)
            self._unsaved = True                              # tried again at the next turn

    # ── the order ──
    def _point(self, cfg: Dict[str, Any]) -> Tuple[Optional[str], Optional[float], str, Optional[str]]:
        """(meter, limit in W, what its positive means, what is missing)."""
        points = self.d.points()
        want = cfg.get('meter')
        hit = [p for p in points if p[0] == want] if want else points
        if not hit:
            return want or None, None, 'import', 'no_meter'
        if len(hit) > 1:
            return None, None, 'import', 'many_meters'
        mid, kw, sign = hit[0]
        return mid, None if kw is None else float(kw) * 1000.0, sign or 'import', 'no_limit' if kw is None else None

    def _reading(self, row: Dict, mono: float) -> Tuple[Optional[int], float]:
        """(the level, when it was measured). One whose age nobody knows is no reading."""
        val, age = self.d.read(row['device'], row['field'])
        return (None, 0.0) if age is None else (level_of(val), mono - age)

    def _read_inputs(self, now: float, mono: float) -> bool:
        """The levels follow what is read; True when one changed. A reading older than what is known changes nothing,
        and a contact is taken for released only while its board answers: an old "open" lifts no order."""
        changed = False
        for key, row in {key_of(r): r for r in self.cfg['inputs']}.items():
            got, at = self._reading(row, mono)
            known = (self._levels.get(key) or {}).get('level')
            if got is None or got == known or at < self._mark.get(key, at) \
                    or got != row.get('active', 1) and self.d.board(row['device']):
                self._seen.pop(key, None)
                continue
            level, times = self._seen.get(key, (got, 0))
            times = times + 1 if level == got else 1
            if times < STEADY:
                self._seen[key] = (got, times)
                continue
            self._seen.pop(key, None)
            self._levels[key], self._mark[key] = {'level': got, 'at': now}, at
            changed = True
        return changed

    def tick(self) -> None:
        with self._lock:
            now, mono = self._clock(), self._mono()
            changed = self._read_inputs(now, mono)
            meter, limit, sign, missing = self._point(self.cfg)
            rows = []
            for r in self.cfg['inputs']:
                had = self._levels.get(key_of(r))
                rows.append({**r, 'active': r.get('active', 1), 'level': had['level'] if had else None, 'since': had['at'] if had else None,
                             'ordered': bool(had) and had['level'] == r.get('active', 1)})
            on = [r for r in rows if r['ordered']]
            for r in on:
                if r['mode'] not in STOPS:
                    continue
                had, name, asked = self._latched.get(r['mode']), words_of(r), round(r['since'], 1)
                if had is None:
                    had = self._latched[r['mode']] = {'at': round(now, 1), 'by': name}
                elif f', {name}, ' not in f", {had['by']}, ":
                    had['by'] = f"{had['by']}, {name}"            # a stop asked by two is ended only when both let go
                elif asked <= had.get('asked', had['at']):
                    continue
                had['asked'] = max(asked, had.get('asked', asked))    # once more by the same one is a new demand too
                changed = True
            share = min([1.0] + [share_of(r) for r in on])
            known = all(r['level'] is not None for r in rows)
            said = known or share < 1.0                       # an input never read may ask for less: then only an order that stands is a number
            bound = None if limit is None else round(limit * share, 1)
            export, at = self._export(meter, sign, mono)
            self._metered = mono if self._metered is None else self._metered if at is None else max(at, self._metered)
            out = {'export_limit_w': bound if said else None, 'connection_limit_w': limit,
                   'order_pct': round(share * 100.0, 2) if said else None, 'order_active': int(share < 1.0),
                   'stop': int(bool(self._latched)), 'disconnect': int('disconnect' in self._latched),
                   'latched': {k: dict(v) for k, v in self._latched.items()}, 'stop_id': self._stop_id(), 'order_known': int(known),
                   'export_w': export, 'over': bool(said and None not in (bound, export) and export > bound),
                   'meter': meter, 'positive_is': sign, 'missing': missing, 'inputs': rows, 'blocked': self._blocked(rows)}
            self._now, self._brief = out, self._in_brief(out)
            self._tell(out, bound, at, now, mono)
            changed = self._note(out, on, now, mono, at) or changed
            self._list_stop()
            if changed or self._unsaved:
                self._remember()
            self._boards(mono, out)
        self._publish(out)

    def _in_brief(self, out: Dict) -> Optional[Dict[str, Any]]:
        if not out['inputs'] and not self._latched:
            return None
        modes = {r['mode'] for r in out['inputs']} | set(self._latched)
        modes |= {'stop'} if 'disconnect' in modes else set()     # it is a stop first: each needs a rule that carries it out
        return {**{k: out[k] for k in ('order_active', 'order_pct', 'order_known', 'export_limit_w')},
                'modes': [m for m in ('limit',) if modes & set(LIMITS)] + [m for m in STOPS if m in modes],
                'stop': {**self.standing(), 'blocked': out['blocked']} if self._latched else None}

    def standing(self) -> Optional[Dict[str, Any]]:
        """The stop that stands, as a person is asked about it: ``{id, kind, since, by}``."""
        return {'id': self._stop_id(), 'kind': 'disconnect' if 'disconnect' in self._latched else 'stop',
                'since': min(v['at'] for v in self._latched.values()), 'by': self._stopped_by()} if self._latched else None

    def _stop_id(self) -> Optional[str]:
        """Which stop it is: what was asked, by whom and when. Another one, one more asker or a new demand of the
        same one moves it; a restart and the partner gateway do not (D01)."""
        return hashlib.sha256(json.dumps(self._latched, sort_keys=True).encode()).hexdigest()[:16] if self._latched else None

    def _stopped_by(self) -> List[str]:
        return list(dict.fromkeys(self._latched[m]['by'] for m in STOPS if m in self._latched))

    def _blocked(self, rows: List[Dict]) -> Optional[Dict[str, Any]]:
        """Why a person could not end the stop now: ``{why, inputs}``; None when they could, or nothing is stopped."""
        if not self._latched:
            return None
        if not gateway_role.is_active():
            return {'why': 'standby', 'inputs': []}
        still = [words_of(r) for r in rows if r['mode'] in STOPS and r['ordered']]
        if still:
            return {'why': 'asked', 'inputs': still}
        unseen = [(words_of(r), why) for r in self.cfg['inputs'] if r['mode'] in STOPS for why in [self._unseen(r)] if why]
        return {'why': 'not_seen', 'inputs': [n for n, _ in unseen], 'detail': [f"{n} ({why})" for n, why in unseen]} if unseen else None

    def _export(self, meter: Optional[str], sign: str, mono: float) -> Tuple[Optional[float], Optional[float]]:
        """(what goes into the grid in W, when it was measured)."""
        val, age = self.d.read(meter, 'power_active_total') if meter else (None, None)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or age is None or age > 60:
            return None, None
        return round(-val if sign == 'import' else val, 1) + 0.0, mono - age

    def _tell(self, out: Dict, bound: Optional[float], at: Optional[float], now: float, mono: float) -> None:
        """What rules and formulas read. The values of the meter are as old as its reading."""
        told = {k: out[k] for k in NAMES if out.get(k) is not None}
        stamps = {} if at is None else {'export_w': (now - (mono - at), at)}
        if not out['order_known']:
            # for a rule that works out the room itself: a limit it is over, so it can go down; never one it may rise to
            told.pop('export_limit_w', None)
            if None not in (bound, out['export_w']) and out['export_w'] > bound:
                told['export_limit_w'] = bound
        room = self._room(out, bound, at, mono)
        if room is not None:
            told['room_pct'], when = room
            stamps['room_pct'] = (now - (mono - when), when)
        self._told = (told, now, mono, EVERY_S, stamps)

    def _room(self, out: Dict, bound: Optional[float], at: Optional[float], mono: float) -> Optional[Tuple[float, float]]:
        """(the room under the limit in whole percents of the connection limit, when it was measured); under 0: over it.
        The order not known: never more than 0, so nothing rises. The meter silent while an order stands: −100, all the
        way down, because nothing else is sure to keep the order. Silent without an order: no value, and the rule holds."""
        if bound is None:
            return None
        if at is None or mono - at > METER_OLD_S:
            return (-100.0, mono) if out['order_active'] and self._silent(mono) else None
        room = float(math.floor(100.0 * (bound - out['export_w']) / max(out['connection_limit_w'], 1000.0)))
        return room if out['order_known'] else min(room, 0.0), at

    def _silent(self, mono: float) -> bool:
        return self._metered is not None and mono - self._metered > METER_OLD_S

    def _note(self, out: Dict, on: List[Dict], now: float, mono: float, at: Optional[float]) -> bool:
        """The log: a line for each order, with the first reading taken after it that was at or under the limit. Other
        terms (the limit in watts, the meter, its sign) are another line: one is judged only by its own."""
        last = self._log[-1] if self._log else None
        halt = 'disconnect' if out['disconnect'] else 'stop' if out['stop'] else None
        by = [words_of(r) for r in on if share_of(r) < 1.0] + [v['by'] for v in self._latched.values()]
        if out['order_known']:
            by = by or [words_of(r) for r in on if r['mode'] in LIMITS]   # asked for in so many words: 100 %
        if not by and (last is None or not out['order_known']):
            return False                                      # nothing was ever asked, or it is not known that nothing is
        pct = 100.0 if out['order_pct'] is None else out['order_pct']     # a stop, and the rest not known
        lim, exp = out['export_limit_w'], out['export_w']
        terms = {'limit_w': lim, 'meter': out['meter'], 'positive_is': out['positive_is']}
        same = last is not None and (last.get('pct'), last.get('by'), last.get('halt')) == (pct, by, halt)
        if same and out['order_active'] and lim is not None:
            same = all(last.get(k, v) == v for k, v in terms.items())
        if not same:
            self._log.append({'at': round(now, 1), 'halt': halt, 'pct': pct, **terms, 'by': by, 'export_w': exp, 'met_s': None})
            self._line_at = mono
            text = (self._stop_text() if halt else
                    f"grid operator's order: the export at most {pct:g} % of the connection limit{'' if lim is None else f', {lim / 1000:g} kW'} ({', '.join(by)})"
                    if by else "grid operator's order ended: the connection limit holds")
            logger.info(text)
            if self.d.events is not None and gateway_role.is_active():
                self.d.events.add('warn' if halt else 'info', 'drm', text)
            if (halt or last and last.get('halt')) and gateway_role.is_active():
                self._alert('error' if halt else 'info', 'stop', text if halt else 'the stop was ended', over=not halt)
            return True
        if out['order_active'] and last.get('met_s') is None and None not in (lim, exp, at) and exp <= lim \
                and (self._line_at is None or at > self._line_at):
            took = at - self._line_at if self._line_at is not None else now - (mono - at) - last['at']
            last.update(met_s=round(max(0.0, took), 1), met_w=exp)
            return True
        return False

    def _stop_text(self) -> str:
        what = 'the plant is to stop and leave the grid' if 'disconnect' in self._latched else 'the plant is to stop'
        return f"{what} ({', '.join(self._stopped_by())}); it stays so until it is ended on the DRM page"

    def _list_stop(self) -> None:
        """The alarm list holds the stop for as long as it stands, whoever acknowledged it: after a restart, a takeover or
        an upgrade too, and on a standby, which sends nothing. Told only when it changes."""
        alarms = getattr(self.d.alerts, 'alarms', None)
        text = self._stop_text() if self._latched else ''
        if alarms is None or text == self._listed:
            return
        try:
            if text:
                alarms.note('error', 'drm:stop', ID, text)
            else:
                alarms.over('drm:stop', 'the stop was ended')
            self._listed = text
        except Exception:  # noqa: BLE001 — told again at the next turn
            logger.warning("drm: the alarm list was not told of the stop", exc_info=True)

    def _boards(self, mono: float, out: Dict) -> None:
        """A board that does not answer, or an input never read: the last order stands, and it is said. So is a
        plant without its connection limit: no order can be worked out there, and no rule would act (DRM-NOLIMIT-1)."""
        wrong: Dict[str, str] = {}
        missing = out['missing']
        for r in self.cfg['inputs']:
            why = self.d.board(r['device'])
            if not why and level_of(self.d.read(r['device'], r['field'])[0]) is None:
                why = f"{r['field']} is not read" if key_of(r) in self._levels else f"{r['field']} was never read"
            if why:
                wrong.setdefault(r['device'], why)
        self._why = dict(wrong)
        if self.cfg['inputs'] and (missing or self.d.taken()):
            wrong[SETUP] = TAKEN if self.d.taken() else _MISSING[missing]
        if self.fault:
            wrong[FILE] = self.fault
        if self.cfg['inputs'] and not missing and self._silent(mono):
            wrong[METER] = (f"the meter at the grid connection ({out['meter']}) is not read: whether an order of the grid operator is kept cannot be seen; "
                            "while one stands, a rule that follows drm.room_pct takes the inverters down")
        self._quiet = {b: self._quiet.get(b, mono) for b in wrong}
        late = {b for b, t in self._quiet.items() if mono - t >= SILENT_S or b == METER and out['order_active']} if gateway_role.is_active() else set()
        for b in sorted(late - self._alerted):
            self._alert('error', b, f"an order of the grid operator would not be kept: {wrong[b]}" if b == SETUP else
                        wrong[b] if b == METER else
                        f"the inputs of the grid operator's order cannot be read from their file, those known stand: {wrong[b]}" if b == FILE else
                        f"the inputs of the grid operator's order are not read ({b}: {wrong[b]}); the last order known stands")
        for b in sorted(self._alerted - late):
            self._alert('info', b, "what was missing is there again: the grid operator's orders are kept" if b == SETUP else
                        "the meter at the grid connection is read again" if b == METER else
                        "the inputs of the grid operator's order are read from their file again" if b == FILE else
                        f"the inputs of the grid operator's order are read again ({b})", over=True)
        self._alerted = late

    def _alert(self, severity: str, board: str, text: str, over: bool = False) -> None:
        if self.d.alerts is None:
            return
        try:
            self.d.alerts.fire(severity, f'drm:{board}', 'drm', text, transition=True)
            alarms = getattr(self.d.alerts, 'alarms', None)
            if over and alarms is not None:
                alarms.over(f'drm:{board}', text)
        except Exception:  # noqa: BLE001
            logger.warning("drm: an alert was not sent", exc_info=True)

    def reset(self, who: str, seen: Optional[str] = None) -> Optional[str]:
        """A person ends the stop. None, or why not: a contact still asks for it, or it is not the one they were shown
        (``seen``, its id; None: not asked)."""
        if not gateway_role.is_active():
            return "this gateway is the standby: end the stop on the active one"
        self.tick()
        with self._lock:
            if not self._latched:
                return "nothing is stopped"
            if seen is not None and seen != self._stop_id():
                return f"the stop changed meanwhile, nothing was ended: {self._stop_text()}"
            no = self._blocked((self._now or {}).get('inputs', []))
            if no:
                who_asks = ', '.join(no.get('detail') or no['inputs'])
                return f"still asked for by {who_asks}: release it first" if no['why'] == 'asked' else \
                    f"it cannot be seen that the contact is released: {who_asks}. Bring its board back, or take the input out on this page"
            self._latched = {}
            self._unsaved = True
            logger.info("the stop was ended by %s", who)
        self.tick()
        return None

    def _unseen(self, row: Dict) -> Optional[str]:
        """Why a released contact cannot be vouched for now, or None: its board answers and says so."""
        why = self.d.board(row['device'])
        got, at = self._reading(row, self._mono())
        if why or got is None:
            return why or f"{row['field']} is not read"
        return 'not read since the partner gateway told of it' if at < self._mark.get(key_of(row), at) else \
            'just changed' if got != (self._levels.get(key_of(row)) or {}).get('level') else None

    def effects(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """What this configuration would change the moment it is saved, with the contacts as they are: the new stops, and
        the limit before and after. {} when nothing."""
        self.tick()
        with self._lock:
            mono, here, on = self._mono(), {key_of(r) for r in self.cfg['inputs']}, []
            for r in cfg['inputs']:
                had = self._levels.get(key_of(r)) if key_of(r) in here else None
                if (had['level'] if had else self._reading(r, mono)[0]) == r.get('active', 1):
                    on.append(r)
            out: Dict[str, Any] = {m: names for m in STOPS if m not in self._latched
                                   for names in [[words_of(r) for r in on if r['mode'] == m]] if names}
            old = [1.0] + [share_of(r) for r in self._now['inputs'] if r['ordered']]
            was, now = min(old), min([1.0] + [share_of(r) for r in on])
            if was != now:
                out['pct'] = [round(was * 100, 2), round(now * 100, 2)]
            limits = [None if p[1] is None else round(p[1] * s, 1) for p, s in ((self._point(self.cfg), was), (self._point(cfg), now))]
            if limits[0] != limits[1]:
                out['limit_w'] = limits
            return out

    # ── who reads it ──
    def totals(self) -> Optional[Tuple[Dict[str, Any], float, float, float, Dict[str, Tuple[float, float]]]]:
        """What formulas and rules read as ``drm.<name>``, in the form of an installation's totals. As old as
        the last turn: the age of a contact that has not moved for a month is no reason to doubt it. Last, the values
        that have a time of their own (wall, monotonic): those of the meter."""
        return self._told

    def brief(self) -> Optional[Dict[str, Any]]:
        """The order in a few words, for the status every page asks for: read without the lock. None where no input is set
        up and nothing is stopped. ``modes``: what the inputs can ask for; ``stop``: {kind, since, by, blocked}."""
        return self._brief

    def view(self) -> Dict[str, Any]:
        with self._lock:
            if self._now is None:
                self.tick()
            return {**(self._now or {}), 'inputs': [{**r, 'problem': self._why.get(r['device'])} for r in (self._now or {}).get('inputs', [])],
                    'configured_meter': self.cfg.get('meter', ''), 'points': [{'device': p[0], 'max_export_kw': p[1]} for p in self.d.points()],
                    'log': list(self._log)[::-1], 'error': self.fault, 'gone': self.fault == GONE, 'revision': self.revision()}

    def _publish(self, out: Dict[str, Any]) -> None:
        pub = self.d.publisher()
        if pub is None or not getattr(pub, 'connected', False) or not gateway_role.is_active():
            self._said = ()
            return
        body = {k: out[k] for k in ('export_limit_w', 'connection_limit_w', 'order_pct', 'order_active', 'order_known', 'stop', 'disconnect')}
        body['by'] = [words_of(r) for r in out['inputs'] if r['ordered'] and share_of(r) < 1.0]
        ha = bool(getattr(pub.config, 'ha_discovery_enabled', False))
        live = bool(out['inputs'] or out['stop'])             # a plant without inputs has no topic
        said = dict(self._ha(pub)) if ha and live else {}
        sig = (id(pub), getattr(pub, 'connects', 0), json.dumps(body, sort_keys=True), sorted(said), live)
        if sig == self._said or (not live and not self._ha_sent and not self._log and not self._said[4:] == (True,)):
            return
        try:
            ok = pub.publish_topic(TOPIC, json.dumps({**body, 'ts': round(self._clock(), 1)}) if live else '', retain=True)
            for topic, conf in said.items():
                ok = pub.publish_topic(topic, json.dumps(conf, sort_keys=True), retain=True) and ok
            for topic in self._ha_sent - set(said):           # switched off, another prefix, or no input left
                ok = pub.publish_topic(topic, '', retain=True) and ok
            if ok and self._ha_sent != set(said):
                self._ha_sent, self._unsaved = set(said), True
            if ok:
                self._said = sig
        except Exception:  # noqa: BLE001 — said again at the next turn
            logger.debug("drm over MQTT", exc_info=True)

    @staticmethod
    def _ha(pub: Any) -> List[Tuple[str, Dict[str, Any]]]:
        base = {'state_topic': TOPIC, 'json_attributes_topic': TOPIC, 'availability_topic': f"{pub.config.topic_prefix}/status",
                'device': {'identifiers': ['mbg_drm'], 'name': 'Grid operator order', 'manufacturer': 'multi-bus-gateway'}}
        pre = pub.config.ha_discovery_prefix
        return [(f'{pre}/sensor/mbg_drm/export_limit/config',
                 {**base, 'name': 'Export limit', 'unique_id': 'mbg_drm_export_limit', 'unit_of_measurement': 'W', 'device_class': 'power',
                  'value_template': '{{ value_json.export_limit_w }}'}),
                (f'{pre}/binary_sensor/mbg_drm/order/config',
                 {**base, 'name': 'Order active', 'unique_id': 'mbg_drm_order_active', 'payload_on': '1', 'payload_off': '0',
                  'value_template': '{{ value_json.order_active }}'}),
                (f'{pre}/binary_sensor/mbg_drm/stop/config',
                 {**base, 'name': 'Plant stopped', 'unique_id': 'mbg_drm_stop', 'payload_on': '1', 'payload_off': '0', 'device_class': 'problem',
                  'value_template': '{{ value_json.stop }}'})]
