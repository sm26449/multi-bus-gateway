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
restart (``drm_state.json``): silence is never "no order".
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import yaml

from multibus.core import role as gateway_role
from multibus.core import write_gate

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
LOG_KEPT = 100
SETUP = '(limit)'                                  # beside the boards in what is said; no device id has brackets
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


class DrmStore:
    """``config/drm.yaml``: ``drm: {meter, inputs}``."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.load_error: Optional[str] = None

    def load(self) -> Dict[str, Any]:
        self.load_error = None
        try:
            doc = yaml.safe_load(self.path.read_text(encoding='utf-8'))
            raw = doc.get('drm') if isinstance(doc, dict) else None      # cut short or emptied is damaged, not "no inputs"
            errs = validate_drm(raw)
            if errs:
                raise ValueError('; '.join(errs))
        except FileNotFoundError:
            raw = {}
        except Exception as e:  # noqa: BLE001
            self.load_error = str(e)
            logger.error("drm.yaml unreadable: %s", e)
            raw = {}
        return {'meter': raw.get('meter', ''), 'inputs': [dict(r) for r in raw.get('inputs') or []]}

    def save(self, raw: Dict, since: Optional[int] = None) -> None:
        tmp = self.path.with_suffix('.yaml.tmp')
        with write_gate.writing(self.path, since):
            tmp.write_text(yaml.safe_dump({'drm': raw}, sort_keys=False, allow_unicode=True), encoding='utf-8')
            tmp.replace(self.path)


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
        self._quiet: Dict[str, float] = {}                    # board → since when it does not answer
        self._why: Dict[str, str] = {}
        self._alerted: set = set()
        self._latched: Dict[str, Dict[str, Any]] = {}         # 'stop' | 'disconnect' → {'at', 'by'}
        self._log: deque = deque(maxlen=LOG_KEPT)
        self._now: Optional[Dict[str, Any]] = None            # the order as last worked out
        self._stamp: Optional[Tuple[float, float]] = None
        self._said: Tuple = ()
        self._unsaved = False
        self._ha_sent: set = set()                            # the entities announced, to take back
        self._over = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._good: Dict[str, Any] = {'meter': '', 'inputs': []}    # the last configuration that could be read
        self._recall()
        self.cfg = store.load()
        if store.load_error:
            self.cfg = self._good                             # a damaged file does not lift an order, over a restart either
        self._keep_good()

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
            before = self.store.load()
            if not self.store.load_error:                     # a damaged file does not lift an order
                self.cfg = before
                here = {key_of(r) for r in before['inputs']}
                self._levels = {k: v for k, v in self._levels.items() if k in here}      # one that comes back is read anew
            self._keep_good()
        self.tick()

    def _keep_good(self) -> None:
        if self.cfg != self._good:
            self._good, self._unsaved = self.cfg, True

    # ── a standby partner (ADR-0099: the last level and a stop are known on both) ──
    def export_mirror(self) -> Dict[str, Any]:
        with self._lock:
            return {'levels': {k: dict(v) for k, v in self._levels.items()}, 'latched': {k: dict(v) for k, v in self._latched.items()}}

    def import_mirror(self, doc: Dict[str, Any]) -> None:
        """The active gateway's word, whole: a stop it holds, and one that was ended there."""
        levels, latched = self._parsed(doc)
        with self._lock:
            if (levels, latched) != (self._levels, self._latched):
                self._levels, self._latched, self._unsaved = levels, latched, True
        self.tick()

    @staticmethod
    def _parsed(doc: Dict[str, Any]) -> Tuple[Dict, Dict]:
        return ({str(k): {'level': int(v['level']), 'at': float(v['at'])} for k, v in doc['levels'].items() if v.get('level') in (0, 1)},
                {k: {'at': float(v['at']), 'by': str(v['by'])} for k, v in (doc.get('latched') or {}).items() if k in STOPS})

    # ── what is remembered ──
    def _recall(self) -> None:
        try:
            doc = json.loads(self.state_path.read_text(encoding='utf-8'))
            self._levels, self._latched = self._parsed(doc)
            self._log.extend(x for x in doc.get('log') or [] if isinstance(x, dict))
            self._ha_sent = {str(x) for x in doc.get('ha') or []}
            if doc.get('config') and not validate_drm(doc['config']):
                self._good = doc['config']
        except FileNotFoundError:
            pass
        except Exception as e:  # noqa: BLE001
            logger.error("drm_state.json unreadable, the inputs are read anew: %s", e)

    def _remember(self) -> None:
        try:
            tmp = self.state_path.with_suffix('.json.tmp')
            tmp.write_text(json.dumps({'levels': self._levels, 'latched': self._latched, 'log': list(self._log),
                                       'ha': sorted(self._ha_sent), 'config': self._good}), encoding='utf-8')
            tmp.replace(self.state_path)
            self._unsaved = False
        except OSError as e:
            if not self._unsaved:
                logger.error("drm_state.json: the last order is not kept over a restart: %s", e)
            self._unsaved = True                              # tried again at the next turn

    # ── the order ──
    def _point(self) -> Tuple[Optional[str], Optional[float], str, Optional[str]]:
        """(meter, limit in W, what its positive means, what is missing)."""
        points = self.d.points()
        want = self.cfg.get('meter')
        hit = [p for p in points if p[0] == want] if want else points
        if not hit:
            return want or None, None, 'import', 'no_meter'
        if len(hit) > 1:
            return None, None, 'import', 'many_meters'
        mid, kw, sign = hit[0]
        return mid, None if kw is None else float(kw) * 1000.0, sign or 'import', 'no_limit' if kw is None else None

    def _read_inputs(self, now: float) -> bool:
        """The levels follow what is read; True when one changed."""
        changed = False
        for key, row in {key_of(r): r for r in self.cfg['inputs']}.items():
            got = level_of(self.d.read(row['device'], row['field'])[0])
            known = (self._levels.get(key) or {}).get('level')
            if got is None or got == known:
                self._seen.pop(key, None)
                continue
            level, times = self._seen.get(key, (got, 0))
            times = times + 1 if level == got else 1
            if times < STEADY:
                self._seen[key] = (got, times)
                continue
            self._seen.pop(key, None)
            self._levels[key] = {'level': got, 'at': now}
            changed = True
        return changed

    def tick(self) -> None:
        with self._lock:
            now, mono = self._clock(), self._mono()
            changed = self._read_inputs(now)
            meter, limit, sign, missing = self._point()
            rows = []
            for r in self.cfg['inputs']:
                had = self._levels.get(key_of(r))
                rows.append({**r, 'active': r.get('active', 1), 'level': had['level'] if had else None, 'since': had['at'] if had else None,
                             'ordered': bool(had) and had['level'] == r.get('active', 1)})
            on = [r for r in rows if r['ordered']]
            for r in on:
                if r['mode'] in STOPS and r['mode'] not in self._latched:
                    self._latched[r['mode']] = {'at': round(now, 1), 'by': words_of(r)}
                    changed = True
            share = min([1.0] + [share_of(r) for r in on])
            export = self._export(meter, sign)
            out = {'export_limit_w': None if limit is None else round(limit * share, 1), 'connection_limit_w': limit,
                   'order_pct': round(share * 100.0, 2), 'order_active': int(share < 1.0),
                   'stop': int(bool(self._latched)), 'disconnect': int('disconnect' in self._latched),
                   'latched': {k: dict(v) for k, v in self._latched.items()},
                   'order_known': int(all(r['level'] is not None for r in rows)),
                   'export_w': export, 'meter': meter, 'positive_is': sign, 'missing': missing, 'inputs': rows}
            was, self._now, self._stamp = self._now, out, (now, mono)
            changed = self._note(was, out, on, now) or changed
            if changed or self._unsaved:
                self._remember()
            self._boards(mono, missing)
        self._publish(out)

    def _export(self, meter: Optional[str], sign: str) -> Optional[float]:
        if not meter:
            return None
        val, age = self.d.read(meter, 'power_active_total')
        if isinstance(val, bool) or not isinstance(val, (int, float)) or age is None or age > 60:
            return None
        return round(-val if sign == 'import' else val, 1) + 0.0

    def _note(self, was: Optional[Dict], out: Dict, on: List[Dict], now: float) -> bool:
        """The log: a line for each order, with when the export came under it."""
        last = self._log[-1] if self._log else None
        by = [words_of(r) for r in on if share_of(r) < 1.0] + [v['by'] for v in self._latched.values()]
        halt = 'disconnect' if out['disconnect'] else 'stop' if out['stop'] else None
        if last is None and not out['order_active'] and not halt:
            return False                                      # nothing was ever asked
        if last is None or (last.get('pct'), last.get('by'), last.get('halt')) != (out['order_pct'], by, halt):
            self._log.append({'at': round(now, 1), 'halt': halt, 'pct': out['order_pct'], 'limit_w': out['export_limit_w'], 'by': by,
                              'export_w': out['export_w'], 'met_s': None})
            text = (f"{'the plant is to stop and leave the grid' if halt == 'disconnect' else 'the plant is to stop'} ({', '.join(by)}); it stays so until it is ended on the DRM page"
                    if halt else
                    f"grid operator's order: the export at most {out['order_pct']:g} % of the connection limit ({', '.join(by)})"
                    if out['order_active'] else "grid operator's order ended: the connection limit holds")
            logger.info(text)
            if self.d.events is not None and gateway_role.is_active():
                self.d.events.add('warn' if halt else 'info', 'drm', text)
            if (halt or last and last.get('halt')) and gateway_role.is_active():
                self._alert('error' if halt else 'info', 'stop', text if halt else 'the stop was ended', over=not halt)
            return True
        lim, exp = out['export_limit_w'], out['export_w']
        if out['order_active'] and last.get('met_s') is None and lim is not None and exp is not None and exp <= lim + 0.02 * (out['connection_limit_w'] or 0):
            last['met_s'] = round(max(0.0, now - last['at']), 1)
            return True
        return False

    def _boards(self, mono: float, missing: Optional[str]) -> None:
        """A board that does not answer, or an input never read: the last order stands, and it is said. So is a
        plant without its connection limit: no order can be worked out there, and no rule would act (DRM-NOLIMIT-1)."""
        wrong: Dict[str, str] = {}
        for r in self.cfg['inputs']:
            why = self.d.board(r['device'])
            if not why and level_of(self.d.read(r['device'], r['field'])[0]) is None:
                why = f"{r['field']} is not read" if key_of(r) in self._levels else f"{r['field']} was never read"
            if why:
                wrong.setdefault(r['device'], why)
        self._why = dict(wrong)
        if self.cfg['inputs'] and (missing or self.d.taken()):
            wrong[SETUP] = TAKEN if self.d.taken() else _MISSING[missing]
        self._quiet = {b: self._quiet.get(b, mono) for b in wrong}
        late = {b for b, t in self._quiet.items() if mono - t >= SILENT_S} if gateway_role.is_active() else set()
        for b in sorted(late - self._alerted):
            self._alert('error', b, f"an order of the grid operator would not be kept: {wrong[b]}" if b == SETUP else
                        f"the inputs of the grid operator's order are not read ({b}: {wrong[b]}); the last order known stands")
        for b in sorted(self._alerted - late):
            self._alert('info', b, "what was missing is there again: the grid operator's orders are kept" if b == SETUP else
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

    def reset(self, who: str) -> Optional[str]:
        """A person ends the stop. None, or why not: a contact still asks for it."""
        if not gateway_role.is_active():
            return "this gateway is the standby: end the stop on the active one"
        with self._lock:
            if self._now is None:
                self.tick()
            still = [words_of(r) for r in (self._now or {}).get('inputs', []) if r['mode'] in STOPS and r['ordered']]
            if still:
                return f"still asked for by {', '.join(still)}: release it first"
            if not self._latched:
                return "nothing is stopped"
            self._latched = {}
            self._unsaved = True
            logger.info("the stop was ended by %s", who)
        self.tick()
        return None

    # ── who reads it ──
    def totals(self) -> Optional[Tuple[Dict[str, Any], float, float, float]]:
        """What formulas and rules read as ``drm.<name>``, in the form of an installation's totals. As old as
        the last turn: the age of a contact that has not moved for a month is no reason to doubt it."""
        out, stamp = self._now, self._stamp
        if out is None or stamp is None:
            return None
        names = ('export_limit_w', 'connection_limit_w', 'order_pct', 'order_active', 'order_known', 'stop', 'disconnect')
        return {k: out[k] for k in names if out[k] is not None}, stamp[0], stamp[1], EVERY_S

    def view(self) -> Dict[str, Any]:
        with self._lock:
            if self._now is None:
                self.tick()
            return {**(self._now or {}), 'inputs': [{**r, 'problem': self._why.get(r['device'])} for r in (self._now or {}).get('inputs', [])],
                    'configured_meter': self.cfg.get('meter', ''), 'points': [{'device': p[0], 'max_export_kw': p[1]} for p in self.d.points()],
                    'log': list(self._log)[::-1], 'error': self.store.load_error}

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
