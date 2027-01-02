# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Quick actions (ADR-0080 B): what the plant is told every day, one press away.

An action is a name, an icon, a colour and ONE target: a command of a device or of a group with
fixed parameters, or a sequence. It is no new way to write: a press runs the existing command or
sequence path, with every gate, bound, check, protection and audit line of it.

``duration_s`` is the command's write lease: at its end the gateway writes the command's safe
value. "Active" is read from that lease (it carries the run that took it) or from the running
sequence, never from "it was pressed". Definitions live in ``config/quick_actions.yaml``. After a
restart nothing is active, because a restart ends every lease; only the names of the last presses are kept
(``quick_presses.json``), so that one sent again is not run again.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

import yaml

from multibus.control.commands import ExprError, evaluate, normalize_params
from multibus.control.sequences import parse_sequence
from multibus.core import write_gate

logger = logging.getLogger(__name__)

COLORS = ('teal', 'green', 'blue', 'violet', 'amber', 'orange', 'red', 'slate')   # ui/css/dashboard.css .qa-c-*
MIN_DURATION_S, MAX_DURATION_S = 10, 86400        # the lease's own maximum
DEVICE_MARGIN_S = 60                              # the device's own timer (revert_s) runs out after the lease, as a second net
READBACK_S = 600.0                                # how long what a press came to stays on the action once it is over
FAILED_SHOWN_S = 600.0                            # how long a failure stays the state of an idle action
RUN_PREFIX = 'quick:'                             # the id of a run, kept by the lease it takes and the pauses it asks for
HOLD_PREFIX = 'quickhold:'                         # …and of the pauses a switch asks for, which have no lease to end them
MIN_PAUSE_S = 60
PRESSES_KEPT = 200
# the units of a power or charge setting: what an EMS or Node-RED usually holds
_CONTROLLER_UNITS = {'w', 'kw', 'a', '%', 'va', 'kva', 'var'}
_ID = re.compile(r'^[a-z][a-z0-9_-]{0,39}$')
_ICON = re.compile(r'^[a-z0-9][a-z0-9-]{0,49}$')
_PRESS = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
RESERVED = ('order', 'targets')                   # words of the API's own paths
FIELDS = ('id', 'label', 'icon', 'color', 'group', 'order', 'dashboard', 'confirm', 'target', 'duration_s',
          'pause_rules', 'pause_s', 'type', 'off', 'state', 'mqtt')
TYPES = ('button', 'switch')                      # what it looks like and does: one press, or on and off (ADR-0082)
_APPLIED = ('success', 'unverified')


# the command path says why in words; a tile says it short and in the reader's language, by code.
# The words are held to the real path by tests/commands/test_quick_actions.py
_CAUSES = (("safety rule '", 'safety'), ("owned by rule '", 'owned'), ('has no current value', 'no_answer'), ('guard: ', 'guard'), ('write-locked', 'locked'),
           ('Writes are disabled', 'writes_off'), ('writes were switched off', 'writes_off'), ('write of ', 'write_failed'),
           ('did not answer', 'no_answer'), ('not connected', 'no_answer'), ('has sent nothing lately', 'no_answer'),
           ('for the bus', 'bus_busy'), ('still running after', 'unsure'),
           ('is not running', 'not_running'), ('no Modbus or MQTT source', 'not_running'), ('safe value', 'no_return'))
# nothing was refused: the device is away, or its line was held by one that is
_AWAY = {'no_answer', 'bus_busy', 'not_running'}


class RunId(str):
    """The id of a quick action's run. A type of its own: an id somebody sends with a command is a
    plain text, and never passes for one."""
    stopped = False              # set by Stop while it is being sent: no unit is written after that (QA-M7)

    @property
    def owner(self) -> str:
        """``quick:<action>``: whose lease, whose pause."""
        return self.rpartition(':')[0]

    hold = False                 # a switch: its pause has no lease beside it, and ends at its own time

    @property
    def pauses_as(self) -> str:
        return HOLD_PREFIX + self.owner[len(RUN_PREFIX):] if self.hold else self.owner


def cause_of(res: Dict) -> str:
    """Why a command was not done, as a code (qa.w.* in the page's languages)."""
    if res.get('held'):
        return 'hold'
    if res.get('maybe_applied'):
        return 'unsure'
    if res.get('status') == 'mismatch':
        return 'mismatch'
    why = str(res.get('reason') or '')
    return next((code for words, code in _CAUSES if words in why), 'other')


def _one_cause(codes: List[str]) -> str:
    """One code for several units. Two devices on one line: the first does not answer, and the other
    waited for it in vain."""
    seen = set(codes)
    return codes[0] if len(seen) == 1 else ('no_answer' if seen <= _AWAY else 'mixed')


# ── the definition ───────────────────────────────────────────────────────────

def id_for(label: str, taken) -> str:
    """An id from the name: "Încarcă acum" → incarca-acum, with a number when it is taken."""
    text = unicodedata.normalize('NFKD', str(label or '')).encode('ascii', 'ignore').decode().lower()
    base = re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:32].strip('-')
    if not base or not base[0].isalpha():
        base = f"action-{base}".strip('-')
    out, n = base, 2
    while out in taken or out in RESERVED:
        out, n = f"{base}-{n}", n + 1
    return out


def target_kind(target: Any) -> str:
    t = target if isinstance(target, dict) else {}
    return 'sequence' if t.get('sequence') else 'group' if t.get('endpoint') else 'device' if t.get('device') else ''


def validate_quick_action(raw: Any) -> List[str]:
    """The shape alone, in words: a restore and an import ask only this. Whether its device offers
    the command is asked at the save (``QuickActions.refusals``) and said while it is shown."""
    if not isinstance(raw, dict):
        return ["a quick action is an object {id, label, target}"]
    errs: List[str] = []
    unknown = sorted(str(k) for k in raw if k not in FIELDS)
    if unknown:
        errs.append(f"{', '.join(unknown)}: not a field of a quick action ({', '.join(FIELDS)})")
    if not isinstance(raw.get('id'), str) or not _ID.match(raw['id']) or raw['id'] in RESERVED:
        errs.append("id: a-z 0-9 - _, starts with a letter, at most 40")
    label = raw.get('label')
    if not isinstance(label, str) or not label.strip() or len(label) > 40:
        errs.append("label: a name of 1..40 characters")
    if not isinstance(raw.get('icon', 'lightning'), str) or not _ICON.match(raw.get('icon', 'lightning')):
        errs.append("icon: the name of a Bootstrap icon, such as battery-charging")
    if raw.get('color', 'teal') not in COLORS:
        errs.append(f"color: one of {', '.join(COLORS)}")
    if not isinstance(raw.get('group', ''), str) or len(raw.get('group', '')) > 30:
        errs.append("group: a text of at most 30 characters")
    order = raw.get('order', 0)
    if isinstance(order, bool) or not isinstance(order, int):
        errs.append("order: a whole number")
    for k in ('dashboard', 'confirm', 'pause_rules', 'mqtt'):
        if not isinstance(raw.get(k, False), bool):
            errs.append(f"{k}: true or false")
    dur = raw.get('duration_s', 0)
    if isinstance(dur, bool) or not isinstance(dur, int) or not (dur == 0 or MIN_DURATION_S <= dur <= MAX_DURATION_S):
        errs.append(f"duration_s: {MIN_DURATION_S}..{MAX_DURATION_S} whole seconds, or 0 for no end")
        dur = 0
    if raw.get('pause_rules') is True and not dur:
        errs.append("pause_rules: needs a duration (duration_s): a rule is paused for a known time")
    pause = raw.get('pause_s', 0)
    if isinstance(pause, bool) or not isinstance(pause, int) or not (pause == 0 or MIN_PAUSE_S <= pause <= MAX_DURATION_S):
        errs.append(f"pause_s: {MIN_PAUSE_S}..{MAX_DURATION_S} whole seconds, or 0 for no pause of rules")
    elif pause and not is_switch(raw):
        errs.append("pause_s: only a switch has it; a button pauses rules for its duration (pause_rules)")
    errs += _target_errors(raw.get('target'), dur)
    errs += _switch_errors(raw, dur)
    return errs


def _near(*values: Optional[float]) -> float:
    """How far a reading may be from the number it is compared with: a 32-bit float is not 50.1."""
    return max(1e-6, *(1e-6 * abs(v) for v in values if v is not None))


def is_switch(raw: Dict) -> bool:
    return raw.get('type') == 'switch'


def _numbers(x: Any) -> bool:
    return isinstance(x, dict) and all(isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
                                       for k, v in x.items())


def _switch_errors(raw: Dict, dur: int) -> List[str]:
    """The fields of a switch: ``off`` {command?, params?} is what it writes to switch off (its
    ``target`` switches on), ``state`` {field, on, off?} the reading that tells which one it is."""
    if raw.get('type', 'button') not in TYPES:
        return [f"type: one of {', '.join(TYPES)}"]
    if not is_switch(raw):
        return [f"{k}: only a switch has it (type: switch)" for k in ('off', 'state') if raw.get(k) is not None]
    errs, off, st, t = [], raw.get('off'), raw.get('state'), raw.get('target')
    if target_kind(t) == 'sequence':
        errs.append("type: a switch writes a command, not a sequence")
    if dur:
        errs.append("duration_s: a switch stays as it was set; use a button for something that ends by itself")
    if not isinstance(off, dict) or not off or set(off) - {'command', 'params'} or not _numbers(off.get('params', {})) \
            or not (isinstance(off.get('command', 'x'), str) and off.get('command', 'x')):
        errs.append("off: {command, params}, what switches it off (command: left out when it is the same one)")
    elif isinstance(t, dict) and (off.get('command') or t.get('command'), off.get('params') or {}) == (t.get('command'), t.get('params') or {}):
        errs.append("off: it writes the same as on")
    if st is not None:
        if not isinstance(st, dict) or set(st) - {'field', 'on', 'off'} or not isinstance(st.get('field'), str) or not st['field'] \
                or 'on' not in st or not _numbers({k: v for k, v in st.items() if k != 'field'}):
            errs.append("state: {field, on, off}: a reading of the device and its number when on (and when off)")
        elif st.get('off') == st['on']:
            errs.append("state: the same number for on and off")
    return errs


def side(raw: Dict, do: Optional[str]) -> Dict:
    """A switch as the plain press it is now: ``on`` writes its target, ``off`` what ``off`` says."""
    if not is_switch(raw):
        return raw
    t, off = raw['target'], raw['off']
    if do == 'off':
        t = {**t, 'command': off.get('command') or t['command'], 'params': dict(off.get('params') or {})}
    return {**{k: v for k, v in raw.items() if k not in ('off', 'state', 'pause_s')}, 'type': 'button', 'target': t}


def _target_errors(t: Any, dur: int) -> List[str]:
    shapes = "target: {device, command, params}, {endpoint, group, command, params} or {sequence, params}"
    if not isinstance(t, dict):
        return [shapes]
    kind = target_kind(t)
    keys = {'device': {'device', 'command'}, 'group': {'endpoint', 'group', 'command'}, 'sequence': {'sequence'}}.get(kind)
    if keys is None or set(t) - {'params'} != keys or not all(isinstance(t[k], str) and t[k] for k in keys):
        return [shapes]
    params = t.get('params', {})
    if not isinstance(params, dict) or not all(isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
                                               for k, v in params.items()):
        return ["target.params: an object {name: number}"]
    if kind == 'sequence' and dur:
        return ["duration_s: a sequence ends by its own steps; give the time there"]
    return []


class QuickActionStore:
    """``config/quick_actions.yaml``: a list under ``quick_actions:``."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.load_error: Optional[str] = None

    def load(self) -> List[Dict]:
        self.load_error = None
        try:
            data = yaml.safe_load(self.path.read_text(encoding='utf-8')) or {}
        except FileNotFoundError:
            return []
        except Exception as e:  # noqa: BLE001
            self.load_error = str(e)
            logger.error("quick_actions.yaml unreadable: %s", e)
            return []
        items = data.get('quick_actions') if isinstance(data, dict) else None
        rows = [dict(x) for x in items or [] if isinstance(x, dict) and x.get('id')]
        return sorted(rows, key=lambda x: x['order'] if isinstance(x.get('order'), int) else 0)

    def save(self, items: List[Dict], since: Optional[int] = None) -> None:
        """Refused (ConfigSaveBlocked) while another thread applies a bundle, or when one ran since
        ``since`` (``write_gate.epoch`` taken before the load). ``order`` follows the list."""
        items = [{**x, 'order': i} for i, x in enumerate(items)]
        tmp = self.path.with_suffix('.yaml.tmp')
        with write_gate.writing(self.path, since):
            tmp.write_text(yaml.safe_dump({'quick_actions': items}, sort_keys=False, allow_unicode=True), encoding='utf-8')
            tmp.replace(self.path)


# ── what an action does ──────────────────────────────────────────────────────

class Gone(Exception):
    """The target cannot be run now: a code the page translates, and the words."""

    def __init__(self, code: str, text: str, **names):
        super().__init__(text)
        self.view = {'code': code, 'text': text, **names}


class Busy(Exception):
    """A press and a change of the same action do not cross."""


class Unit(NamedTuple):
    dev: Any                     # the device's configuration
    client: Any
    entry: Dict                  # the command as the action names it
    real: Dict                   # …and what it is an alias of (itself when it is none)
    norm: Dict[str, Any]         # the parameters that are written, defaults included
    send: Dict[str, Any]         # …and the ones given to the command path


class Deps(NamedTuple):
    """The gateway's own paths, given by the composition root."""
    find_device: Callable        # id → (index, config, client)
    group_units: Callable        # (endpoint, group) → [config], or None: no such group
    find_command: Callable       # (config, name) → the command's entry
    submit: Callable             # CommandService._submit_named_command
    wait: Callable               # CommandService._await_command
    leases: Any                  # WriteLeaseManager
    rules: Callable              # () → RulesRuntime | None
    sequence_rows: Callable      # () → the stored sequences
    sequences: Any               # SequenceRunner
    rows: Callable               # () → the stored actions
    read: Callable = lambda _cfg, _field: (None, None, None)   # → (number, age in s, too old after s)


class QuickActions:
    def __init__(self, deps: Deps, *, clock: Callable[[], float] = time.time, state_path: Optional[Path] = None):
        self.d, self._clock = deps, clock
        # never held while the rules, the leases or a device are asked: the end of a lease is told
        # by threads that may hold the rules lock
        self._lock = threading.Lock()
        self._file_lock = threading.Lock()
        self._state_path = Path(state_path) if state_path is not None else None
        self._changing: set = set()                           # actions being changed or deleted now
        self._frozen = 0                                      # a restore or an import runs
        self._sending: Dict[str, Tuple[str, float]] = {}      # action → (press, since)
        self._going: Dict[str, RunId] = {}                    # …and the run it is, which Stop marks
        self._last: Dict[str, Dict[str, Any]] = {}            # action → how its last press ended
        self._ended: Dict[str, float] = {}                    # action → when its lease was last over by its safe value
        self._taken: Dict[str, List[str]] = {}                # action → the units somebody else wrote since its press
        self._presses: "OrderedDict[Tuple[str, str], Tuple[int, Dict]]" = OrderedDict()
        self._load_presses()

    # ── the last presses, on disk ──
    def _load_presses(self) -> None:
        if self._state_path is None or not self._state_path.exists():
            return
        try:
            for x in json.loads(self._state_path.read_text(encoding='utf-8')):
                cut = (409, {'status': 'failed', 'code': 'unsure', 'reason':
                             "the gateway restarted while this press was being sent: look at the device, then press again"})
                self._presses[(x['action'], x['press'])] = (x['code'], x['res']) if x.get('res') else cut
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning("quick actions: the last presses could not be read (%s)", e)

    def _note_presses(self) -> None:
        """A failed save is said and never stops a press."""
        if self._state_path is None:
            return
        with self._file_lock:
            with self._lock:
                rows = [{'action': a, 'press': p, 'code': code, 'res': res} for (a, p), (code, res) in self._presses.items()]
                rows += [{'action': a, 'press': p} for a, (p, _at) in self._sending.items() if p]
            tmp = self._state_path.with_suffix('.json.tmp')
            try:
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(rows, f, default=str)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self._state_path)
            except OSError as e:
                logger.warning("quick actions: the last presses could not be noted on disk (%s)", e)

    # ── a lease that ended, and the pauses with it ──
    def run_over(self, device: str, run: str, how: str) -> None:
        """Told by the lease manager, from any thread: the lease of this run on this device is over."""
        aid = run[len(RUN_PREFIX):].rpartition(':')[0]
        if how == 'taken':
            with self._lock:
                units = self._taken.setdefault(aid, [])
                if device not in units:
                    units.append(device)
        elif how == 'ended':
            with self._lock:
                self._ended[aid] = self._clock()
        self.tidy()

    def tidy(self) -> None:
        """A rule stays paused by an action only while the action's lease is there. Asked at every end
        of a lease, after every press and at the start: a restart, a take-over and a crash between the
        pause and the lease leave none behind."""
        rt = self.d.rules()
        for via, device in rt.run_pauses(RUN_PREFIX) if rt is not None else ():
            aid = via[len(RUN_PREFIX):]
            rt.lift_pauses(via, device, unless=lambda a=aid, d=device: a in self._sending or any(
                x['device'] == d for x in self.d.leases.runs(self._run_id(a))))
        holds = {via for via, _dev in rt.run_pauses(HOLD_PREFIX)} if rt is not None else set()
        if holds:                                     # a switch that is gone, by a restore too, holds no rule
            kept = {str(x['id']) for x in self.d.rows() if is_switch(x) and x.get('pause_s')}
            for aid in {v[len(HOLD_PREFIX):] for v in holds} - kept:
                self._give_back(aid)

    def _give_back(self, aid: str) -> int:
        """The rules a switch paused decide again."""
        rt = self.d.rules()
        return rt.lift_pauses(HOLD_PREFIX + aid) if rt is not None else 0

    def _holding(self, aid: str) -> Optional[Dict[str, Any]]:
        rt = self.d.rules()
        rows = rt.pauses_by(HOLD_PREFIX + aid) if rt is not None else []
        if not rows:
            return None
        until = max(u for _r, _d, u in rows)
        return {'rules': sorted({r for r, _d, _u in rows}), 'until': round(until), 'remaining_s': round(max(0.0, until - self._clock()), 1)}

    # ── who may touch an action now ──
    @contextlib.contextmanager
    def changing(self, aid: str) -> Iterator[None]:
        """Around a change or a delete: refused while it is being sent, and no press starts meanwhile."""
        with self._lock:
            if aid in self._sending:
                raise Busy(f"'{aid}' is being sent now: try again in a moment")
            if aid in self._changing:
                raise Busy(f"'{aid}' is being changed now: try again in a moment")
            self._changing.add(aid)
        try:
            yield
        finally:
            with self._lock:
                self._changing.discard(aid)

    @contextlib.contextmanager
    def replacing(self, who: str, wait_s: float = 10.0) -> Iterator[List[str]]:
        """Around a restore or an import, whose files are written already: no press starts, one being
        sent is waited for, and what is active ends first, with the safe values of the configuration
        that wrote it (QA-L3). Gives what a device did not confirm; the dead-man goes on trying it."""
        with self._lock:
            self._frozen += 1
        try:
            end = time.monotonic() + wait_s
            while self._sending and time.monotonic() < end:
                time.sleep(0.05)
            rows = self.d.leases.runs(RUN_PREFIX)
            left = self.d.leases.end_runs(RUN_PREFIX) if rows else []
            for aid in {self._aid_of(x) for x in rows}:
                self._ended_by(aid, who, [x for x in left if self._aid_of(x) == aid])
            rt = self.d.rules()
            for via in {v for v, _dev in rt.run_pauses(HOLD_PREFIX)} if rt is not None else ():
                rt.lift_pauses(via)
            yield [f"{x['device']} {x['command']}: {x.get('reason') or 'no answer'}" for x in left]
        finally:
            with self._lock:
                self._frozen -= 1

    @staticmethod
    def _aid_of(lease: Dict) -> str:
        return str(lease.get('run') or '')[len(RUN_PREFIX):].rpartition(':')[0]

    def _ended_by(self, aid: str, who: str, left: List[Dict]) -> Dict[str, Any]:
        res: Dict[str, Any] = {'status': 'stopped', 'at': round(self._clock(), 3), 'by': who}
        if left:
            why = '; '.join(dict.fromkeys(
                f"{x['device']}: {x.get('reason') or ('still being written' if x.get('provisional') else 'no answer')}" for x in left))
            res.update(status='returning', reason=f"the safe value is not confirmed ({why}); the gateway keeps trying")
        with self._lock:
            self._last[aid] = dict(res)
        return res

    # ── the target ──
    def _sequence(self, t: Dict) -> Dict:
        row = next((x for x in self.d.sequence_rows() if str(x.get('id')) == t['sequence']), None)
        if row is None:
            raise Gone('no_sequence', f"the sequence '{t['sequence']}' no longer exists", name=t['sequence'])
        return row

    def units(self, t: Dict, dur: int = 0) -> List[Unit]:
        """Every unit the action writes to, checked; raises Gone with the reason."""
        if target_kind(t) == 'device':
            devs = [t['device']]
        else:
            found = self.d.group_units(t['endpoint'], t['group'])
            if not found:
                where = f"{t['endpoint']} / {t['group']}"
                raise Gone('no_group', f"the group '{where}' no longer exists or has no unit", name=where)
            devs = [c.id for c in found]
        return [self._unit(d, t['command'], dict(t.get('params') or {}), dur) for d in devs]

    def _unit(self, dev_id: str, name: str, params: Dict, dur: int) -> Unit:
        _i, dev, client = self.d.find_device(dev_id)
        if dev is None:
            raise Gone('no_device', f"the device '{dev_id}' no longer exists", name=dev_id)
        if not dev.enabled:
            raise Gone('device_off', f"the device '{dev_id}' is disabled", name=dev_id)
        entry = real = self.d.find_command(dev, name)
        for _hop in range(5):
            if real is None:
                raise Gone('no_command', f"'{dev_id}' no longer offers the command '{name}'", name=name, device=dev_id)
            if not real['enabled']:
                raise Gone('command_off', f"the command '{real['def'].name}' is not enabled on '{dev_id}'",
                           name=real['def'].name, device=dev_id)
            if not real['faces'].get('api', True):
                raise Gone('command_off', f"the command '{real['def'].name}' does not accept the api face on '{dev_id}'",
                           name=real['def'].name, device=dev_id)
            alias = real['def'].alias
            if not alias:
                break
            if real is entry and params:
                raise Gone('params', f"the command '{name}' takes no parameters: its values are fixed", name=name)
            real, params = self.d.find_command(dev, alias.get('command')), dict(alias.get('params') or {})
        own = real['def'].params.get('revert_s')
        try:
            norm = normalize_params(real['def'], params)
            life = self._life(real, norm, dur)
            if life and own is not None and real is entry and not {'revert_s', *own.aliases} & set(params):
                # one time, not two: the device's own timer follows the lease (the action's, else the
                # command's own) and ends after it, so the value also goes away while the gateway is
                # down. Past its range the lease alone ends it
                late = life + DEVICE_MARGIN_S
                params = {**params, 'revert_s': late if own.max is None or late <= own.max else 0}
                norm = normalize_params(real['def'], params)
        except ValueError as e:
            raise Gone('params', f"{real['def'].name}: {e}", name=real['def'].name) from e
        return Unit(dev, client, entry, real, norm, params if real is entry else {})

    @staticmethod
    def _is_safe(cmd, norm: Dict) -> bool:
        """The values ARE the safe ones, as the command path judges it: nothing to return to."""
        keys = ['value'] if 'value' in cmd.safe and cmd.value_param is not None else list(cmd.safe)
        return bool(cmd.safe) and all(norm.get(k) == cmd.safe[k] for k in keys)

    def _life(self, real: Dict, norm: Dict, dur: int) -> int:
        """How long the values stay: the action's time, else the dead-man the command itself has."""
        return 0 if not real['def'].safe or self._is_safe(real['def'], norm) else int(dur or real['lease_s'] or 0)

    def _lease_s(self, raw: Dict, u: Unit) -> int:
        return self._life(u.real, u.norm, int(raw.get('duration_s') or 0))

    def _untrue(self, raw: Dict, units: List[Unit]) -> List[Tuple[str, str]]:
        """(code, words) of each promise about time the gateway could not keep for these units."""
        dur = int(raw.get('duration_s') or 0)
        why: Dict[Tuple[str, str], List[str]] = {}            # the reason → the units it holds for
        for u in units:
            cmd, life = u.real['def'], self._lease_s(raw, u)
            if dur and not cmd.safe:
                said = ('no_safe', f"duration_s: the command '{cmd.name}' has no safe value, so nothing could end it — set its "
                                   "safe value (⋯ → Commands & bindings…, or the installation's group), or save without a duration")
            elif dur and not life:
                said = ('is_safe', f"duration_s: these are the safe values of '{cmd.name}' already — there is nothing to return to")
            elif 0 < float(u.norm.get('revert_s') or 0) < life:
                # the device's own timer: the gateway would show "active" over a value it dropped
                said = ('device_timer', f"{'duration_s' if dur else 'target.params'}: the device drops the value by itself after "
                                        f"{u.norm['revert_s']:g} s (revert_s), before the {life} s are over — set revert_s to 0 "
                                        f"(the gateway ends it) or to at least {life}")
            else:
                continue
            why.setdefault(said, []).append(u.dev.id)
        return [(code, f"{said} ({', '.join(ids)})") for (code, said), ids in why.items()]

    def refusals(self, raw: Dict) -> List[str]:
        """Why this action is not saved, beside its shape: what the gateway could not keep true."""
        if is_switch(raw):
            bad = [*self.refusals(side(raw, 'on')), *(f"off: {x}" for x in self.refusals(side(raw, 'off')))]
            return bad or self._stateless(raw)
        t = raw['target']
        try:
            if target_kind(t) == 'sequence':
                normalize_params(parse_sequence(self._sequence(t)).shell(), dict(t.get('params') or {}))
                return []
            return [said for _code, said in self._untrue(raw, self.units(t, int(raw.get('duration_s') or 0)))]
        except Gone as e:
            return [f"target: {e}"]
        except ValueError as e:
            return [f"target.params: {e}"]

    def checked(self, raw: Dict) -> List[Unit]:
        """The units a press writes to (none for a sequence), after everything the save asks was asked
        again: the entry may be broken, and what it stands on may have changed since (a safe value
        taken away, an import, a restore). Raises Gone with the reason; nothing was written (QA-H1)."""
        errs = validate_quick_action(raw)
        if errs:
            raise Gone('broken', '; '.join(errs))
        if is_switch(raw):
            # both ways: one that could be switched on and never off is not offered
            self.checked(side(raw, 'off'))
            return self.checked(side(raw, 'on'))
        if target_kind(raw['target']) == 'sequence':
            bad = self.refusals(raw)
            if bad:
                self._sequence(raw['target'])
                raise Gone('params', '; '.join(bad))
            return []
        units = self.units(raw['target'], int(raw.get('duration_s') or 0))
        bad = self._untrue(raw, units)
        if bad:
            raise Gone(bad[0][0], '; '.join(said for _code, said in bad))
        return units

    def version(self, raw: Dict, units: List[Unit]) -> str:
        """What a press does, in one word: a press that names another one than now is refused, so what
        a person confirmed is what is sent (QA-M3). Name, icon and place are not part of it."""
        if is_switch(raw):
            both = [self.version(side(raw, 'on'), units), self.version(side(raw, 'off'), self.units(side(raw, 'off')['target'])), raw.get('state'),
                    raw.get('pause_s') or 0]
            return hashlib.sha256(json.dumps(both, sort_keys=True).encode()).hexdigest()[:16]
        t = raw['target']
        does = [t, int(raw.get('duration_s') or 0), raw.get('pause_rules') is True,
                self._sequence(t) if target_kind(t) == 'sequence' else
                [[u.dev.id, u.real['def'].name, u.norm, self._lease_s(raw, u), u.real['def'].safe] for u in units]]
        return hashlib.sha256(json.dumps(does, sort_keys=True, default=str).encode()).hexdigest()[:16]

    # ── a switch: what the device says ──
    def _told_by(self, raw: Dict, on: Unit, off: Unit) -> Optional[Tuple[str, float, Optional[float], float]]:
        """(reading, its number when on, when off, tolerance): the one the action names, else what
        both commands are checked with. None: nothing tells on from off."""
        st = raw.get('state')
        if st:
            v = [float(st['on']), None if st.get('off') is None else float(st['off'])]
            return st['field'], v[0], v[1], _near(*v)
        def expects(u: Unit) -> Dict[str, Tuple[float, float]]:
            out = {}
            for row in u.real['def'].verify:
                try:
                    out[row['read']] = (float(evaluate(row['expect'], u.norm)), float(row.get('tolerance') or 0))
                except (ExprError, KeyError, TypeError, ValueError):
                    continue
            return out
        a, b = expects(on), expects(off)
        for field, (v_on, tol) in a.items():
            near = max(tol, b[field][1], _near(v_on, b[field][0])) if field in b else 0.0
            if field in b and abs(v_on - b[field][0]) > 2 * near:
                return field, v_on, b[field][0], near
        return None

    def _pairs(self, raw: Dict) -> List[Tuple[Unit, Unit]]:
        return list(zip(self.units(side(raw, 'on')['target']), self.units(side(raw, 'off')['target'])))

    def _stateless(self, raw: Dict) -> List[str]:
        bad = [on.dev.id for on, off in self._pairs(raw) if self._told_by(raw, on, off) is None]
        return [f"state: nothing the command reads back tells on from off: name the reading that does ({', '.join(bad)})"] if bad else []

    def switch_state(self, raw: Dict) -> Dict[str, Any]:
        """``on`` true, false or null (not known), read from the device, never from what was pressed. Only
        a press the device confirmed speaks before the next reading does. ``why`` null is known:
        no_value, stale, other (neither number), mixed (a group, some on and some off)."""
        with self._lock:
            last = dict(self._last.get(str(raw['id'])) or {})
        rows = []
        for on, off in self._pairs(raw):
            told = self._told_by(raw, on, off)
            if told is None:
                rows.append({'device': on.dev.id, 'on': None, 'why': 'no_value', 'field': None, 'value': None, 'age_s': None})
                continue
            field, v_on, v_off, tol = told
            value, age, limit = self.d.read(on.dev, field)
            row = {'device': on.dev.id, 'on': None, 'why': None, 'field': field, 'value': value,
                   'age_s': None if age is None else round(age, 1)}
            since = self._clock() - last['at'] if last.get('do') and last.get('at') else None
            done = next((u for u in last.get('units') or [] if u['device'] == on.dev.id), None)
            if since is not None and done and done.get('status') == 'success' and (age is None or age > since) \
                    and 0 <= since < (limit or 60.0):
                row.update(on=last['do'] == 'on', value=v_on if last['do'] == 'on' else v_off, age_s=round(since, 1))
            elif value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
                row['why'] = 'no_value' if value is None else 'other'
            elif age is None or (limit is not None and age > limit):
                row['why'] = 'stale'
            elif abs(value - v_on) <= tol:
                row['on'] = True
            elif v_off is None or abs(value - v_off) <= tol:
                row['on'] = False
            else:
                row['why'] = 'other'
            rows.append(row)
        seen = {r['on'] for r in rows}
        one = rows[0]['on'] if len(seen) == 1 else None
        why = None if one is not None else next((r['why'] for r in rows if r['why']), 'mixed')
        return {'on': one, 'why': why, 'units': rows}

    # ── what is shown ──
    def _run_id(self, aid: str) -> str:
        return f"{RUN_PREFIX}{aid}:"

    def view(self, raw: Dict) -> Dict[str, Any]:
        """The action with its live state: idle | sending | active | failed, and why it cannot run."""
        aid, now = str(raw['id']), None
        for _turn in range(3):
            with self._lock:
                was, now = now, (self._sending.get(aid), (self._last.get(aid) or {}).get('at'))
            if was == now:
                break
            out = self._view(raw)                 # a press that began or ended meanwhile would be told half
        return out

    def _view(self, raw: Dict) -> Dict[str, Any]:
        aid, t = str(raw['id']), raw.get('target') or {}
        out: Dict[str, Any] = {**{'icon': 'lightning', 'color': 'teal', 'group': '', 'dashboard': False, 'confirm': True,
                                  'duration_s': 0, 'pause_rules': False, 'pause_s': 0, 'type': 'button', 'mqtt': False}, **raw, 'kind': target_kind(t), 'problem': None,
                               'reads': raw.get('state')}             # `state` is the live one below
        with self._lock:
            sending, last, taken = self._sending.get(aid), self._last.get(aid), list(self._taken.get(aid) or ())
        out['version'], units = None, []
        if is_switch(raw):
            out['holding'] = self._holding(aid)            # also when it could not be pressed again
        # asked before the definition is: what runs, runs, also when it could not start again (QA-L8)
        live, sid = self._live_lease(aid), self._sequence_of(aid, t)
        if live is None and sid is not None:
            live, last = self._live_sequence(aid, sid, last)
        try:
            units = self.checked(raw)
            if out['kind'] != 'sequence':
                lives, safes = [self._lease_s(side(raw, 'on'), u) for u in units], [u.real['def'].safe for u in units]
                cmd = units[0].real['def']
                # units that differ are not spoken for by the first one: the question tells them apart
                out['writes'], out['lease_s'] = self._written(units[0]), lives[0] if len(set(lives)) == 1 else None
                out['command'], out['command_label'], out['devices'] = cmd.name, cmd.label or cmd.name, [u.dev.name or u.dev.id for u in units]
                out['safe'] = dict(safes[0]) if out['lease_s'] and all(s == safes[0] for s in safes) else None
            if is_switch(raw):
                out['switch'] = self.switch_state(raw)
            out['version'] = self.version(raw, units)
        except Gone as e:
            out['problem'] = e.view
        if taken and last and last.get('status') == 'done':
            # a rule or another writer has the channel now, on these units
            last = {**last, 'status': 'taken_over', 'taken': taken}
        failed = (last or {}).get('status') == 'failed' and abs(self._clock() - last['at']) < FAILED_SHOWN_S
        if failed and out.get('switch') and out['switch']['on'] is ((last or {}).get('do') == 'on'):
            failed = False                        # it is where that press wanted it: somebody else did it, or it took late
        # one unit that has its lease is enough: it has a time left, and can be stopped (QA-M7)
        out['state'] = 'active' if live else 'sending' if sending else 'failed' if failed else 'idle'
        out['sending'], out['active'], out['last'] = bool(sending), live, last
        out['readback'] = None if sending or is_switch(raw) else self._readback(aid, raw, out, units, last or {})
        return out

    def _readback(self, aid: str, raw: Dict, out: Dict, units: List[Unit], last: Dict) -> Optional[Dict[str, Any]]:
        """What a press came to, for a while (READBACK_S): ``what`` active | stopped | ended | sent,
        ``at``, and what each device was read to hold since. Never said from what was sent: ``ok`` is
        null until every reading of the command's check is newer than the write."""
        now, with_end = self._clock(), bool(out.get('lease_s') or int(raw.get('duration_s') or 0))
        ended = self._ended.get(aid, 0.0)
        if out['state'] == 'active':
            what, at = 'active', last.get('at')
        elif out['state'] != 'idle' or last.get('status') not in ('done', 'stopped'):
            return None
        elif last['status'] == 'stopped':
            what, at = 'stopped', last['at']
        elif out['kind'] == 'sequence':
            what, at = 'ended', last['at']
        elif ended >= last['at']:
            what, at = 'ended', ended
        elif not with_end:
            what, at = 'sent', last['at']
        else:
            return None
        if at is None or (what != 'active' and not 0 <= now - at < READBACK_S):
            return None
        safe = what in ('stopped', 'ended')
        # what the command read back itself at the press: said with that time, never as what the device has now
        read_back = set() if safe else {x['device'] for x in last.get('units') or [] if x.get('status') == 'success'}
        rows = [] if safe and not with_end else [
            {**self._has(u, dict(u.real['def'].safe or {}) if safe else u.norm, now - at),
             'confirmed_at': last.get('at') if u.dev.id in read_back else None} for u in units]
        return {'what': what, 'at': at, 'units': rows}

    def _has(self, u: Unit, norm: Dict, since: float) -> Dict[str, Any]:
        """One device against the values it should hold, by the command's own check (verify). ``ok`` is
        true only when every reading of it is fresh and agrees, false as soon as a fresh one does not.
        ``why`` while it is not known: none (nothing is read back), wait, silent."""
        cmd = u.real['def']
        p = cmd.value_param
        row: Dict[str, Any] = {'device': u.dev.id, 'ok': None, 'why': 'none', 'field': None, 'value': None, 'age_s': None,
                               'params': [x for x in self._written(u._replace(norm=norm)) if x['name'] in norm]}
        missing = None
        for v in cmd.verify:
            try:
                want, tol = float(evaluate(v['expect'], norm)), float(v.get('tolerance') or 0)
            except (ExprError, KeyError, TypeError, ValueError):
                continue
            value, age, limit = self.d.read(u.dev, v['read'])
            # read after the write, not while it was going out
            fresh = value is not None and not isinstance(value, bool) and isinstance(value, (int, float)) \
                and age is not None and age < since - 0.5 and (limit is None or age <= limit)
            if not fresh:
                missing = 'silent' if missing == 'silent' or since >= max(60.0, limit or 0.0) else 'wait'
                continue
            same = abs(float(value) - want) <= _near(want, want) + tol
            # the reading is the parameter itself, or a register of its own kind
            plain = p is not None and v['expect'] == '${' + p.name + '}'
            if row['ok'] is None or not same or (plain and not row.get('plain')):
                row.update(ok=same, why=None, field=v['read'], value=value, age_s=round(age, 1), plain=plain)
            if not same:
                break
        if missing and row['ok'] is not False:
            # the value itself, when it was read: a number with its age, and no verdict
            row.update(ok=None, why=missing, **({} if row.get('plain') else {'field': None, 'value': None, 'age_s': None}))
        return row

    @staticmethod
    def _written(u: Unit) -> List[Dict]:
        ps = u.real['def'].params
        return [{'name': k, 'label': ps[k].label or k, 'unit': ps[k].unit, 'value': v, **({'allowed': list(ps[k].allowed)} if ps[k].allowed else {})}
                for k, v in u.norm.items() if v is not None]

    def _live_lease(self, aid: str) -> Optional[Dict]:
        rows = [r for r in self.d.leases.runs(self._run_id(aid)) if not r.get('provisional')]
        if not rows:
            return None
        return {'remaining_s': max(r['remaining_s'] for r in rows), 'units': [r['device'] for r in rows],
                'returning': any(r['remaining_s'] <= 0 or r.get('reason') for r in rows),
                'safe': {r['device']: r['safe_value'] for r in rows},
                'reason': next((r['reason'] for r in rows if r.get('reason')), None)}

    def _sequence_of(self, aid: str, t: Dict) -> Optional[str]:
        """The sequence this action runs now, whatever its target says by now; else the one it names."""
        return next((sid for sid, r in list(self.d.sequences.running.items()) if r.get('source') == RUN_PREFIX + aid),
                    str(t['sequence']) if target_kind(t) == 'sequence' else None)

    def _live_sequence(self, aid: str, sid: str, last: Optional[Dict]):
        """The runs this action started: another one, or a person, may have started the sequence too."""
        seen = self.d.sequences.view(sid)
        stored = next((x for x in self.d.sequence_rows() if str(x.get('id')) == sid), {})
        steps = stored.get('steps')
        run = seen['running'] if (seen['running'] or {}).get('source') == RUN_PREFIX + aid else None
        past = next((x for x in seen['last'] if x.get('source') == RUN_PREFIX + aid), None)
        if past and (last is None or past['ended'] >= last['at']):
            status = {'done': 'done', 'cancelled': 'stopped'}.get(past['status'], 'failed')
            last = {'status': status, 'at': past['ended'], 'by': past['by'], 'reason': past.get('reason') or None,
                    **({'code': 'sequence'} if status == 'failed' else {})}
        live = {'remaining_s': None, 'step': run['step'] + 1, 'steps': max(len(steps) if isinstance(steps, list) else 0, run['step'] + 1), 'by': run['by'],
                'undoing': run['status'] == 'undoing'} if run else None
        return live, last

    def plan(self, raw: Dict, do: str = 'on') -> Dict[str, Any]:
        """What a press writes, for how long, what comes after and who else is on the channel: the
        words of the confirmation. Read now, from what runs."""
        pause_s, raw = int(raw.get('pause_s') or 0), side(raw, do)
        t = raw['target']
        if target_kind(t) == 'sequence':
            seq = parse_sequence(self._sequence(t))
            return {'kind': 'sequence', 'sequence': seq.id, 'label': seq.label, 'devices': seq.devices(),
                    'steps': len(seq.steps), 'on_abort': len(seq.on_abort)}
        rows = []
        rt = self.d.rules()
        for u in self.units(t, int(raw.get('duration_s') or 0)):
            cmd = u.real['def']
            lease = self._lease_s(raw, u)
            chan = next((c for c in rt.channel_view(u.dev) if cmd.name in c['commands']), {}) if rt is not None else {}
            others = [x for x in self.d.leases.leases_of([u.dev.id])
                      if x.get('command') and x['command'] in (chan.get('commands') or [cmd.name])
                      and not str(x.get('run') or '').startswith(self._run_id(raw['id']))]
            unit = str(getattr(cmd.value_param, 'unit', '') or '')
            rows.append({
                'device': u.dev.id, 'name': u.dev.name or u.dev.id, 'command': cmd.name, 'label': cmd.label or cmd.name,
                'params': self._written(u),
                'lease_s': lease, 'safe': dict(cmd.safe) if lease else None,
                'device_reverts_s': u.norm.get('revert_s') or None,
                'rules': [{'rule': r['rule'], 'layer': r['layer'], 'pausable': r['layer'] != 'safety'}
                          for r in chan.get('rules') or [] if r['mode'] == 'armed' and r['enabled']],
                'owner': chan.get('owner'), 'safety_holder': chan.get('safety_holder'),
                'other_lease_s': max((x['remaining_s'] for x in others), default=None),
                'controller': bool(others) or bool(u.real['lease_s']) or unit.lower() in _CONTROLLER_UNITS})
        return {'kind': 'command', 'units': rows, 'pause_rules': raw.get('pause_rules') is True, 'pause_s': pause_s}

    # ── a press ──
    def press(self, raw: Dict, *, press_id: Optional[str], who: str, ip: str,
              version: Optional[str] = None, do: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
        """One press is one run: the same ``press_id`` again answers what the first one did, also after
        a restart, and any press while one is being sent is refused in words. ``version``: what the
        person was shown; the press is refused when the action does something else by now. ``do``: on
        or off, for a switch: never "the other one", so a press that arrives twice does one thing."""
        aid = str(raw['id'])
        wrong = self._wrong_do(raw, do)
        if wrong:
            return 422, wrong
        if press_id is not None and not (isinstance(press_id, str) and _PRESS.match(press_id)):
            return 422, {'status': 'rejected', 'reason': "press: 8..64 letters, digits, - or _ (one for each press)"}
        now = self._clock()
        with self._lock:
            seen = self._presses.get((aid, press_id)) if press_id else None
            if seen is not None and seen[1].get('do', do) != do:
                return 409, {'status': 'rejected', 'reason': f"press: this id was the one of a press that said {seen[1]['do']}: a new press has a new id"}
            if seen is not None:
                return seen[0], {**seen[1], 'repeated': True}
            busy = self._sending.get(aid)
            if busy is not None:
                return 409, {'status': 'sending', 'repeated': busy[0] == press_id,
                             'reason': "this action is being sent now; this press did nothing"}
            if aid in self._changing or self._frozen:
                return 409, {'status': 'rejected', 'code': 'changing',
                             'reason': "this action is being changed now; this press did nothing"}
            self._sending[aid] = (press_id or '', now)
            run = self._going[aid] = RunId(f"{self._run_id(aid)}{int(self._clock() * 1000) % 10 ** 9}")
        shown = True                                          # as how its last press ended
        code, res = 500, {'status': 'failed', 'code': 'unsure', 'reason': 'the gateway failed while sending: look at the device'}
        try:
            if press_id:
                self._note_presses()
            # read again: it may have been changed or deleted before this press had its turn
            fresh = next((x for x in self.d.rows() if str(x['id']) == aid), None)
            if fresh is None:
                code, res = 404, {'status': 'failed', 'code': 'gone', 'reason': "this quick action no longer exists"}
            elif self._wrong_do(fresh, do):
                shown, code, res = False, 409, {'status': 'failed', 'code': 'changed', 'reason': "this action became another kind since it was shown: nothing written"}
            else:
                units = self.checked(fresh)
                if version is not None and version != self.version(fresh, units):
                    shown = False
                    code, res = 409, {'status': 'failed', 'code': 'changed', 'reason':
                                      "what this action does changed since it was shown — nothing written; look again, then press"}
                else:
                    with self._lock:
                        self._taken.pop(aid, None)
                    if do == 'off':
                        units = self.checked(side(fresh, do))
                    code, res = self._send(side(fresh, do), units, run, who, ip, int(fresh.get('pause_s') or 0))
        except Gone as e:
            shown = False                                     # the action's own problem says it
            code, res = 409, {'status': 'failed', 'code': 'gone', 'reason': str(e), 'problem': e.view}
        except Exception as e:  # noqa: BLE001 — a press ends in words
            logger.exception("quick action %s", aid)
            res['reason'] += f" ({type(e).__name__}: {e})"
        finally:
            # a sequence that ends at once ends after its press, not before
            res.update(at=round(now if res['status'] == 'started' else self._clock(), 3), by=who, **({'do': do} if do else {}))
            with self._lock:
                if self._going.get(aid) is run:               # else it was stopped: another press may be on its way
                    self._sending.pop(aid, None)
                    self._going.pop(aid, None)
                if shown and not run.stopped:
                    self._last[aid] = {k: res[k] for k in ('status', 'reason', 'code', 'failed', 'of', 'at', 'by', 'units', 'do') if k in res}
                if press_id:
                    self._presses[(aid, press_id)] = (code, res)
                    while len(self._presses) > PRESSES_KEPT:
                        self._presses.popitem(last=False)
            self.tidy()                                       # what failed leaves no rule paused
            if press_id:
                self._note_presses()
        return code, res

    @staticmethod
    def _wrong_do(raw: Dict, do: Optional[str]) -> Optional[Dict[str, Any]]:
        if is_switch(raw):
            return None if do in ('on', 'off') else {'status': 'rejected', 'reason': "do: on or off (this action is a switch)"}
        return None if do is None else {'status': 'rejected', 'reason': "do: this action is a button, not a switch"}

    def _send(self, raw: Dict, units: List[Unit], run: RunId, who: str, ip: str, pause_s: int = 0) -> Tuple[int, Dict[str, Any]]:
        t = raw['target']
        if target_kind(t) == 'sequence':
            code, res = self.d.sequences.start(parse_sequence(self._sequence(t)), dict(t.get('params') or {}),
                                               who=who, via='api', source=run.owner)
            return (code, {'status': 'failed', 'code': 'busy' if code == 409 else 'sequence', 'reason': res.get('reason')}) \
                if code >= 400 else (200, {'status': 'started'})
        dur = int(raw.get('duration_s') or 0)
        pause = {'override_s': dur} if raw.get('pause_rules') is True and dur else {}
        if pause_s:
            pause, run.hold = {'override_s': pause_s}, True
        # every unit is submitted, then all are waited for, as a group command does (ADR-0018 D4)
        jobs = [(u, self.d.submit(u.dev, u.client, t['command'], {**u.send, **pause}, who=who, ip=ip, via='api',
                                  lease_s=dur or None, cmd_id=run)) for u in units]
        rows, codes = [], []
        for u, got in jobs:
            code, res = got if isinstance(got, tuple) else self.d.wait(got)
            ok, why = res.get('status') in _APPLIED, res.get('reason')
            if ok and dur and not res.get('lease_armed'):
                ok, why = False, res.get('lease_reason') or 'the return to the safe value could not be set: set it by hand'
            elif res.get('status') == 'mismatch':
                why = why or 'written, but the device holds another value'
            rows.append({'device': u.dev.id, 'ok': ok, 'status': res.get('status'), 'reason': why,
                         **({} if ok else {'code': cause_of({**res, 'reason': why})}),
                         **{k: res[k] for k in ('already_set', 'retry_after_s', 'after') if k in res}})
            codes.append(code if not ok and code >= 400 else 200)
        if run.stopped:
            return 200, {'status': 'stopped', 'reason': "stopped while it was being sent", 'units': rows}
        bad = [r for r in rows if not r['ok']]
        out: Dict[str, Any] = {'status': 'failed' if bad else 'done', 'units': rows}
        if bad:
            why = '; '.join(dict.fromkeys(str(r['reason'] or r['status']) for r in bad))
            out.update(code=_one_cause([r['code'] for r in bad]), failed=len(bad), of=len(rows))
            out['reason'] = why if len(rows) == 1 else f"{len(bad)} of {len(rows)} units: {why} ({', '.join(r['device'] for r in bad)})"
        return (200 if len(bad) < len(rows) else max(codes)), out

    def dry_run(self, raw: Dict, *, who: str, ip: str, do: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
        wrong = self._wrong_do(raw, do)
        if wrong:
            return 422, wrong
        try:
            if is_switch(raw):
                self.checked(raw)
                raw = side(raw, do)
            t = raw.get('target') or {}
            units = self.checked(raw)
            if target_kind(t) == 'sequence':
                return self.d.sequences.start(parse_sequence(self._sequence(t)), dict(t.get('params') or {}),
                                              who=who, via='api', dry_run=True)
            rows = []
            for u in units:
                code, res = self.d.submit(u.dev, u.client, t['command'], dict(u.send), who=who, ip=ip,
                                          via='api', dry_run=True)
                rows.append({'device': u.dev.id, 'http_status': code, **res})
        except Gone as e:
            return 409, {'status': 'rejected', 'reason': str(e), 'problem': e.view}
        return 200, {'status': 'dry_run', 'units': rows}

    # ── the end, now ──
    def stop(self, raw: Dict, *, who: str) -> Tuple[int, Dict[str, Any]]:
        """The end of the action's time, now: the lease it took runs out and the gateway writes the
        safe value on the path it would have taken by itself. For a switch: the rules it paused decide again. While it is still being sent, the units
        that wait are not written any more. A sequence is cancelled."""
        aid, t = str(raw['id']), raw.get('target') or {}
        idle = 409, {'status': 'rejected', 'reason': "this action is not active"}
        sid = self._sequence_of(aid, t)
        if sid is not None and not self.d.leases.runs(self._run_id(aid)):
            with self._lock:
                if aid in self._sending:
                    return 409, {'status': 'sending', 'reason': "this action is being sent now; stop it when it is active"}
            running = self.d.sequences.view(sid)['running'] or {}
            if running.get('source') != RUN_PREFIX + aid or not self.d.sequences.cancel(sid, who=who):
                return idle
            return 200, {'status': 'stopping'}
        with self._lock:
            run, sent = self._going.pop(aid, None), self._sending.pop(aid, None)
            if run is not None:
                run.stopped = True                       # asked by every unit under its bus lock, before its first frame
                if sent and sent[0]:                     # the same press again starts nothing
                    self._presses[(aid, sent[0])] = (200, {'status': 'stopped', 'reason': "stopped while it was being sent",
                                                           'at': round(self._clock(), 3), 'by': who})
        held = self.d.leases.runs(self._run_id(aid))
        resumed = self._give_back(aid) if is_switch(raw) else 0
        if run is None and (not held or resumed or (is_switch(raw) and raw.get('pause_s'))):      # a switch: what it wrote stays, also under the command's own dead-man
            return (200, {'status': 'resumed', 'at': round(self._clock(), 3), 'by': who,
                          'reason': "the rules it had paused decide again; nothing was written"}) if resumed else idle
        left = self.d.leases.end_runs(self._run_id(aid))
        res = self._ended_by(aid, who, left)
        if not held and not int(raw.get('duration_s') or 0):
            res['reason'] = "a device that was written before this keeps the value: this action has no end"
        self.tidy()
        self._note_presses()
        return (502 if left else 200), res

    def redefined(self, aid: str) -> None:
        """What the action does was changed: how the old one's last press ended says nothing of it, and
        what it paused is given back."""
        self._give_back(aid)
        with self._lock:
            self._last.pop(aid, None)
            self._ended.pop(aid, None)
            self._taken.pop(aid, None)

    def mqtt_shut(self, raw: Dict) -> Optional[str]:
        """The command it runs, when that one is not to be written over MQTT (its own setting)."""
        if target_kind(raw.get('target') or {}) == 'sequence':
            return None
        try:
            for x in ((side(raw, 'on'), side(raw, 'off')) if is_switch(raw) else (raw,)):
                for u in self.units(x['target'], int(raw.get('duration_s') or 0)):
                    for c in (u.entry, u.real):
                        if not (c.get('faces') or {}).get('mqtt', True):
                            return f"the command '{c['def'].name}' does not accept the mqtt face on '{u.dev.id}'"
        except (Gone, ValueError, KeyError, TypeError):
            return None                           # the action's own problem says it
        return None

    def forget(self, aid: str) -> None:
        self._give_back(aid)
        with self._lock:
            self._last.pop(aid, None)
            self._ended.pop(aid, None)
            self._taken.pop(aid, None)
            for k in [k for k in self._presses if k[0] == aid]:
                del self._presses[k]
        self._note_presses()
