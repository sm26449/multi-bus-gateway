# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The rules runtime — wires the pure engine (multibus/rules.py) to the live
store, the commands, MQTT, the event log and the alerts.

One thread ticks every ``every_s`` (the smallest across rules): resolve each
rule's signal through the calculated-register resolver, read each target
unit's read-back, ask the RuleState for a Decision, and act on it — a command
through the same path every other face uses (``via: rule:<id>``), a sweep of
the read-back's poll group, an event, a retained state topic.

Rules live in ``rules.yaml`` next to ``config.yaml``; the little that must
survive a restart (clamps, overrides, releases still to send) in ``rules_state.json``.
"""
from __future__ import annotations

import contextlib
import hashlib
import itertools
import json
import math
import logging
import os
import threading
import time
import weakref
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait as _wait_futures
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from multibus.core import clock, expressions
from multibus.core import why as _reasons
from multibus.control import input_check, rule_now
from multibus.control.rule_versions import RuleVersions
from multibus.core import role as gateway_role
from multibus.core import write_gate
from multibus.core.config.models import ConfigSaveBlocked
from multibus.control.arbiter import COMBINE, Candidate, ChannelState, beats
from multibus.control.commands import assign_channels, evaluate, normalize_params, plain_params, take_value, turns_on
from multibus.control.rules import (HOLD_TAG, LAYERS, MANUAL, MAX_FORCE_S, NORMAL, PACE_KEYS, STALE, TUNING_RULE_KEYS, TUNING_TIMING_KEYS, Decision, _num,
                    RuleDef, RuleState, Unlike, parse_rule_def, same_definition, tuning_errors, tuning_of,
                    validate_rule_def)

logger = logging.getLogger(__name__)

# the longest a controller may pause a rule for one command (F-09, 3.83.0):
# an unbounded override_s left a safety rule silenced for years
MAX_OVERRIDE_S = 24 * 3600.0
QUICK_TAG = 'quick:'             # a pause a quick action asked for: it ends with its lease (ADR-0080)
ACTION_TAGS = (QUICK_TAG, HOLD_TAG)
RUN_TAGS = ('sequence:', *ACTION_TAGS)
QUICK_MARGIN_S = 60.0            # …so its own time is only a net, and never ends first
CLOCK_STEP_S = 2.0
MAX_CLAMP_EXPIRES_S = 7 * 24 * 3600.0   # F-74

MQTT_ROOT = 'mbg/rules'
RELEASE_RETRY_S = 30            # safe values a unit did not take are sent again this often
SWEEP_MIN_INTERVAL_S = 60.0
FAILURES_BEFORE_ALERT = 3
# a release trusts a read-back only this young (and newer than the rule's
# last write): a Fronius controls group is polled hourly, its "fresh" would
# be hours old
RELEASE_READBACK_MAX_AGE_S = 60.0
# a command a rule sends runs on its device's own writer, never on the rules
# thread: a device that does not answer (retries, seconds) used to hold every
# other rule — safety ones too — until it gave up. A tick still waits up to
# this long for the commands it sent to devices that answered last time (a
# command settles ~1 s, then reads back), so a healthy device is written —
# and its result known — in the same tick, as before; one that is failing is
# not waited for.
COMMAND_WAIT_S = 5.0
STALL_TICKS = 10                  # the watchdog: no tick for this many periods (≥ 30 s) → alert


# Device ids carry hyphens (`pv-u1`), which the expression grammar would read
# as a subtraction. A reference `pv-u1.voltage_l1_n` is rewritten before
# parsing and mapped back when resolved — the operator writes ids as they are.
# One implementation for rules and calculated fields (expressions.py), which
# knows the gateway's device ids.
def _carries(expect, mine: str) -> bool:
    """This register holds the value itself, for one side of a condition at least ("under 6 A
    the limit stays at 6, else the value")."""
    return isinstance(expect, dict) and mine in (expect.get('then'), expect.get('else'))


def _listed(values) -> str:
    return ', '.join(f'{float(v):g}' for v in values)


def _prepare(expr: str) -> str:
    return expressions.prepare_refs(expr)


def _unprepare(name: str) -> str:
    return expressions.unprepare_ref(name)


def _wrap_resolver(resolve):
    def wrapped(name):
        return resolve(_unprepare(name))
    return wrapped


def _validate_expr(expr: str) -> Optional[str]:
    ok, err, _refs = expressions.validate_expression(_prepare(expr))
    if not ok:
        return err
    if not all('.' in r for r in _refs):
        # an id the gateway does not have, written with a hyphen, parses as a
        # subtraction: name THAT, not the symptom (the message only — this
        # branch refused the rule before and still does)
        dashed = expressions.dashed_unknown(expr)
        if dashed:
            return expressions.dashed_unknown_text(dashed[0])
        return "every reference must name its device (device.register)"
    return None


# the expressions a rule reads its inputs through
_INPUT_KEYS = ('signal', 'when', 'release', 'keep_on_while')


class RulesFileUnreadable(Exception):
    """rules.yaml cannot be read: nothing may be written over it."""


class RuleStore:
    """rules.yaml: a list under `rules:`. Written whole, atomically."""

    def __init__(self, path: Path):
        self.path = Path(path)
        # why the last load returned [] although the file EXISTS — the runtime
        # raises an alert on it: every armed protection rule silently
        # vanishing behind one unreadable file is an operator emergency, not
        # a log line (audit 2026-10-01)
        self.load_error: Optional[str] = None
        # entries of the last load that are not a rule (a hand edit gone
        # wrong): kept so a save writes them back as they were — an operator's
        # edit is fixed by the operator, never erased by the next UI save
        self.skipped: List[Any] = []
        self.missing = False

    def load(self) -> List[Dict]:
        self.load_error = None
        self.skipped = []
        self.missing = False
        try:
            text = self.path.read_text(encoding='utf-8')
        except FileNotFoundError:
            self.missing = True
            return []
        except Exception as e:  # noqa: BLE001
            logger.error("rules.yaml unreadable: %s", e)
            self.load_error = str(e)
            return []
        if not text.strip():
            # an editor that truncates before it writes, a copy gone wrong:
            # "no rules" is said by the API as `rules: []`, never by nothing
            self.load_error = "rules.yaml is empty"
            return []
        try:
            data = yaml.safe_load(text) or {}
        except Exception as e:  # noqa: BLE001
            logger.error("rules.yaml unreadable: %s", e)
            self.load_error = str(e)
            return []
        rules = data.get('rules') if isinstance(data, dict) else data
        out = [r for r in (rules or []) if isinstance(r, dict)]
        if isinstance(rules, list):
            self.skipped = [r for r in rules if not isinstance(r, dict)]
        # `rules: []` is a gateway with no rules (the last one deleted); what
        # is not a list, or a list of no rules, is a file gone wrong
        if not out and (rules or (data and not isinstance(rules, list))):
            self.load_error = "rules.yaml exists but holds no rule entries"
        return out

    def rows_to_rewrite(self, holding: bool = False) -> List[Dict]:
        """The file's rules, to rewrite with a change — refused while the file
        cannot be read (or is gone while the gateway holds rules): writing
        over it would erase the operator's file and every other rule with it."""
        rows = self.load()
        if self.load_error:
            raise RulesFileUnreadable(self.load_error)
        if self.missing and holding:
            raise RulesFileUnreadable("rules.yaml is missing")
        return rows

    def save(self, rules: List[Dict], since: Optional[int] = None) -> None:
        # temp + fsync + replace: a power loss mid-save must leave either the
        # old file or the new one, never a torn/empty rules.yaml whose next
        # load would silently disable every armed rule
        tmp = self.path.with_suffix('.yaml.tmp')
        payload = yaml.safe_dump({'rules': list(rules) + list(self.skipped)},
                                 sort_keys=False, allow_unicode=True)
        # refused (ConfigSaveBlocked) while another thread applies a bundle, or when
        # one ran since ``since`` was read (A5-08b)
        with write_gate.writing(self.path, since):
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(self.path)


_MISS = object()


def _kept_pauses(kept) -> List[Tuple[Optional[float], Optional[str]]]:
    """The pauses that stand aside under a run's, the nearest first: ``(until, by[, the next one])``."""
    out = []
    while isinstance(kept, (list, tuple)) and len(kept) >= 2:
        out.append((kept[0], kept[1]))
        kept = kept[2] if len(kept) > 2 else None
    return out


def _keep_pauses(rows: List[Tuple[Optional[float], Optional[str]]]) -> Optional[tuple]:
    kept = None
    for until, by in reversed(rows):
        kept = (until, by, kept) if kept else (until, by)
    return kept


def _put_pauses(st, rows: List[Tuple[Optional[float], Optional[str]]]) -> None:
    """These pauses, each with its own end: the longest is in force, the others are under it."""
    rows = sorted((r for r in rows if r[0]), key=lambda r: -r[0])
    st.paused_until, st.paused_by = rows[0] if rows else (None, None)
    st.paused_before = _keep_pauses(rows[1:])


def _pauses_of(st) -> List[Tuple[Optional[float], Optional[str]]]:
    return [(st.paused_until, st.paused_by), *_kept_pauses(st.paused_before)] if st.paused_until else []


def _pauses_to_store(st) -> Dict[str, Any]:
    """The pause of a rule as rules_state.json holds it. One a quick action asked for ends with the
    lease of the action, which a version before the quick actions does not know: it is kept in a key
    of its own, and ``paused_until`` says what was there without it, so such a version started on this
    file does not leave the rule paused for the rest of the action's time (QA-L5)."""
    rows = _pauses_of(st)
    if not any(str(by or '').startswith(ACTION_TAGS) for _until, by in rows):
        return {'paused_until': st.paused_until,
                **({'paused_by': st.paused_by, 'paused_before': st.paused_before} if rows and st.paused_by else {})}
    others = [p for p in rows if p[0] and not str(p[1] or '').startswith(ACTION_TAGS)]
    until, by = others[0] if others else (None, None)
    return {'paused_until': until, **({'paused_by': by, 'paused_before': _keep_pauses(others[1:])} if by else {}),
            'action_pause': _keep_pauses(rows)}


def _stored_pauses(p: Dict[str, Any]) -> tuple:
    """``_pauses_to_store`` read back: (until, by, what is under it)."""
    rows = _kept_pauses(p.get('action_pause')) or [(p.get('paused_until'), p.get('paused_by')),
                                                   *_kept_pauses(p.get('paused_before'))]
    return float(rows[0][0]), rows[0][1], _keep_pauses(rows[1:])


class HoldChanged(Exception):
    """What a person was shown is not what stands now: nothing was done. ``now``: what stands, for the answer."""

    def __init__(self, text: str, **now: Any):
        super().__init__(text)
        self.now = now


class RulesRuntime:
    # every live runtime, for test teardown: a leaked background thread from
    # one test used to sweep ITS units while a later test ran (the 9162777
    # flake fixed one victim; conftest stops the source for all of them)
    _instances = weakref.WeakSet()

    def __init__(self, *, config_dir: Path, resolver_factory: Callable, find_device: Callable,
                 endpoint_devices: Callable, commands_for: Callable, run_command: Callable,
                 poll_now: Callable, event_log=None, alert_mgr=None, mqtt=None, audit_log=None,
                 influx=None,
                 gates: Callable[[], bool] = lambda: True, clock: Callable[[], float] = time.time,
                 mqtt_refused: Callable[[], Optional[str]] = lambda: None,
                 mono: Callable[[], float] = time.monotonic,
                 fields_of: input_check.FieldsOf = lambda _id: None,
                 took_channel: Optional[Callable] = None):
        self.store = RuleStore(Path(config_dir) / 'rules.yaml')
        self.mqtt_refused = mqtt_refused      # why a control message over MQTT must be ignored, or None
        self._state_path = Path(config_dir) / 'rules_state.json'
        self._state_lost = False              # both copies were there and neither could be read
        self._unknown_since: Optional[float] = None      # …and since when what the motors did is not known
        self.versions = RuleVersions(Path(config_dir) / 'rule_versions.json')
        self._resolver_factory = resolver_factory      # store -> resolve(name)
        self._find_device = find_device                # id -> (idx, cfg, client)
        self._endpoint_devices = endpoint_devices      # endpoint id -> [cfg]
        self._commands_for = commands_for              # cfg -> [{'def': CommandDef, 'enabled': bool}]
        self._run_command = run_command                # (cfg, client, name, params, who, ip, via) -> (code, res)
        self._poll_now = poll_now                      # (cfg, client, group) -> None
        self.event_log, self.alert_mgr, self.mqtt, self.audit_log = event_log, alert_mgr, mqtt, audit_log
        self.influx = influx                           # the decisions' history: rule_event in the unit's bucket
        self._gates = gates                            # writes allowed at all?
        self._clock = clock
        self._mono = mono                              # ages come from the monotonic stamps in the store
        self._took_channel = took_channel              # (cfg, command): adopted without a write
        self._fields_of = fields_of                    # id -> the names it reads (input_check); never under the lock
        self.rules: Dict[str, RuleDef] = {}
        self.raw: Dict[str, Dict] = {}
        self.states: Dict[Tuple[str, str], RuleState] = {}
        self.decisions: Dict[str, deque] = {}
        self._last_action: Dict[Tuple[str, str], str] = {}
        self._last_drift: Dict[Tuple[str, str], bool] = {}     # RULE-REASON-STICKY-1
        self._last_pub: Dict[str, str] = {}
        self._last_sweep: Dict[str, float] = {}
        self._alerted: Dict[Tuple[str, str], bool] = {}
        self.errors: Dict[str, str] = {}               # rule id -> why it cannot run (bad binding)
        self.tick_errors: Dict[str, str] = {}          # rule id -> why its last evaluation failed
        self._lock = threading.RLock()
        # one write sequence for every channel of the runtime (D2)
        self._write_seq = itertools.count(1)
        # rules_state.json is written by one save at a time, never an older
        # snapshot over a newer one (RL-LOAD-R7). Order: _lock → _save_lock.
        self._save_lock = threading.Lock()
        self._save_seq = itertools.count(1)
        self._saved_gen = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_tick: Optional[float] = None
        self._saved_at: float = 0.0
        self.channels: Dict[Tuple[str, str], ChannelState] = {}   # (device, channel) → on/off, starts
        self._chan_cache: Dict[Tuple[str, str], Optional[Tuple[str, Dict, Any]]] = {}
        self._refs: Dict[str, bool] = {}               # expression -> reads any live value?
        RulesRuntime._instances.add(self)
        # rule id → the units its last disarm / delete is returning to safe
        # values in the background (the API says so; the event log says how)
        self.released: Dict[str, List[str]] = {}
        expressions.set_rule_stats_provider(self._rule_stat)

    # ── loading and binding ──────────────────────────────────────────────────

    def load(self) -> None:
        with self._lock:
            raws = self.store.load()
            if self.store.load_error:
                # every armed protection rule silently vanishing behind one
                # unreadable file is an operator emergency, not a log line
                self._alert('error', 'rules:store',
                            f'rules.yaml could not be loaded — ALL rules are '
                            f'inactive until it is repaired: {self.store.load_error}')
            persisted = self._load_state()
            self.__dict__.setdefault('_chan_cache', {}).clear()
            if not self.__dict__.get('channels'):
                if self.__dict__.get('_state_lost'):
                    self._unknown_since = self._mono()
                self.__dict__.setdefault('channels', {}).update(self._saved_channels(persisted, self._mono()))
            driving = {rid for rid, r in self.rules.items()
                       if r.mode == 'armed' and r.enabled and rid not in self.errors}
            self.rules, self.raw, self.errors = {}, {}, {}
            keep = {}
            for raw in list(raws) + list(getattr(self.store, 'skipped', None) or []):
                # one rule that cannot be read (a hand edit: `target: true`, a
                # list where a mapping goes) is that rule's error — never a
                # load that stops every rule, the armed protection ones too
                if not isinstance(raw, dict):
                    logger.error("rules.yaml: an entry that is not a rule was skipped: %r", raw)
                    self._alert('error', 'rules:entry', 'rules.yaml holds an entry that is not a rule; it was skipped')
                    continue
                try:
                    rid = str(raw.get('id', '') or '')
                    if rid in self.rules:
                        # hand-edited rules.yaml with a duplicate id: the API
                        # upsert refuses these, so say which copy wins here
                        logger.warning("rules.yaml: duplicate rule id %r — "
                                       "the LAST definition wins", rid)
                    errs = validate_rule_def(raw, validate_expr=_validate_expr)
                    rule = parse_rule_def(raw)
                    self.raw[rid] = raw
                    self.rules[rid] = rule
                    bind_err = self._bind(rule) if not errs else None
                    if not errs and not bind_err and rule.mode == 'armed' and rule.enabled:
                        # what the API refuses (Q5) but a file holds: loaded as
                        # it is — a protection is never disarmed at boot — and said
                        for msg in self.pace_conflicts(rule):
                            logger.warning("rule %s: %s — loaded as it is", rid, msg)
                    if errs or bind_err:
                        self.errors[rid] = '; '.join(errs) if errs else bind_err
                        if errs:
                            # its signal is broken, perhaps not its target: what its
                            # release needs (the command's safe values) comes from the
                            # command its target offers now, or the rule has none
                            self._bind(rule)
                    for cfg, _client in self._targets(rule):
                        key = (rid, cfg.id)
                        st = self.states.get(key) or RuleState(rule)
                        st.rule = rule
                        p = persisted.get(f"{rid}:{cfg.id}") or {}
                        if p.get('clamp') and st.clamp is None:
                            st.clamp = dict(p['clamp'])
                        if (p.get('paused_until') or p.get('action_pause')) and st.paused_until is None:
                            st.paused_until, st.paused_by, st.paused_before = _stored_pauses(p)
                        if p.get('forced') and st.forced is None and float(p['forced'].get('until') or 0) > self._clock():
                            st.forced = {'params': dict(p['forced'].get('params') or {}), 'until': float(p['forced']['until'])}
                        if p.get('counters') and not st.on_total_s and not st.on_today_s:
                            st.restore_counters(p['counters'], clock.day_key(self._clock()))
                        keep[key] = st
                    self.decisions.setdefault(rid, deque(maxlen=200))

                except Exception as e:  # noqa: BLE001 — this rule only
                    rid = str(raw.get('id', '') or '')
                    logger.exception("rule %r could not be loaded", rid)
                    # a stand-in keeps it listed and deletable (and so fixable):
                    # off and in shadow, never bound, never evaluated
                    label = raw.get('label')
                    self.rules[rid] = parse_rule_def({'id': rid, 'mode': 'shadow', 'enabled': False,
                                                      'label': label if isinstance(label, str) else rid})
                    self.raw[rid] = raw
                    self.errors[rid] = f'could not be loaded: {e}'
                    self._alert('error', f'rules:{rid}:load',
                                f"rule '{rid}' could not be loaded and is inactive: {e}")
            self.states = keep
            # a reload (an import, a restore, a hand edit) that stops a rule
            # driving takes back its unsent writes too — the API paths do it
            # in _release (§7)
            for rid in driving:
                r = self.rules.get(rid)
                if r is None or r.mode != 'armed' or not r.enabled or rid in self.errors:
                    self._cancel_queued(rid)
            # an armed rule gone from the file as read now (a hand edit, a file
            # replaced or half-written, a rule mis-indented) is NOT released: a
            # read can be wrong in many ways, and lifting an OV limit on a wrong
            # read is the dangerous direction. Its target holds the last value;
            # the operator is told, and releases it from the device if meant
            # (a delete from the API releases, as always) — RL-LOAD-R4.
            vanished = sorted(driving - set(self.rules))
            if vanished:
                why = (self.store.load_error
                       or ('file missing' if self.store.missing
                           else 'not in the file as read now'))
                self._alert('error', 'rules:vanished',
                            f"armed rule(s) {', '.join(vanished)} stopped ({why}) — nothing was released: "
                            f"their targets hold their last values. Repair rules.yaml, or send the safe "
                            f"value from the device page if the rule was meant to go")
            if '_release_retry' not in self.__dict__:         # a reload keeps the ones it holds
                self._release_retry = {}
                self._restore_releases(persisted.get('_releases'))
            if not self.store.load_error:
                self.versions.seen(self.raw, self._clock())      # what changed, however it came (ADR-0088)
            self._sync_mqtt()

    @staticmethod
    def _saved_release(key: Tuple[str, str], r: Dict) -> Dict[str, Any]:
        """A release waiting for its retry, as rules_state.json keeps it: enough to send it without its
        rule, which may be deleted by then, and what the rule had set, to know it again."""
        rule = r['rule']
        return {'rule': rule.id, 'label': rule.label, 'device': key[1], 'command': rule.target.get('command'),
                'param': rule.param, 'params': dict(r['params']), 'tolerance': rule.tolerance,
                'held': r.get('held'), 'why': r['why']}

    def _restore_releases(self, saved: Any) -> None:
        """The releases a restart found waiting (AUD5-R11). What wrote the unit meanwhile is not known:
        each is sent only where a reading taken now still shows what the rule had set."""
        for d in saved if isinstance(saved, list) else []:
            try:
                rid, dev = str(d['rule']), str(d['device'])
                if not gateway_role.wire_allowed():          # the devices are the partner's
                    self._alarm_over(f'rule:{rid}:release:{dev}', 'this gateway is the standby')
                    continue
                rule = parse_rule_def({'id': rid, 'label': d.get('label'), 'mode': 'shadow', 'enabled': False,
                                       'target': {'device': dev, 'command': d['command'], 'param': d['param']}})
                params, tolerance = dict(d['params']), float(d['tolerance'])
                err = self._bind(rule) or ('' if d.get('held') is not None else 'what the rule had set is not known')
                if err:
                    self._alert('error', f'rule:{rid}:release:{dev}',
                                f"rule {rid} left armed before the restart and {dev} was not put back to safe "
                                f"({err}) — check the device")
                    continue
                rule.tolerance = tolerance
                self._release_retry[(rid, dev)] = {'rule': rule, 'params': params, 'why': str(d.get('why') or ''),
                                                   'due': None, 'seq': None, 'held': float(d['held']), 'unproven': True}
            except Exception as e:  # noqa: BLE001 — this entry only
                logger.warning("rules_state.json: a waiting release could not be read: %r", e)

    def _bind(self, rule: RuleDef) -> Optional[str]:
        """Take the command's value parameter, safe values and verify tolerance
        from what the first target unit offers."""
        targets = self._targets(rule)
        if not targets:
            return "target: no such device or group"
        cfg, _client = targets[0]
        cname = rule.target.get('command')
        cm = next((c for c in self._commands_for(cfg) if c['def'].name == cname), None)
        if cm is None:
            return f"target: '{cfg.id}' offers no command '{cname}'"
        if not cm['enabled']:
            return f"target: command '{cname}' is not enabled on '{cfg.id}'"
        cd = cm['def']
        if cd.alias:
            return f"target: '{cname}' is an alias; point the rule at '{cd.alias.get('command')}'"
        if rule.param not in cd.params:
            return f"target.param: '{rule.param}' is not a parameter of '{cname}'"
        rule.safe_params = dict(cd.safe or {})
        rule.takes = lambda given, _cd=cd: plain_params(_cd, given)
        rule.default = _num(plain_params(cd, {rule.param: cd.params[rule.param].default})[rule.param])
        # what the device must read back depends on what is asked for ("run" 1 is the command word
        # 6): those rows, the plain one first, are what a read-back is compared through
        mine = '${%s}' % rule.param
        rows = [v for v in (cd.verify or []) if v.get('read') and mine in json.dumps(v.get('expect'))]
        if not rows:
            # nothing says how it reads back: as it is written (a limit of 50 % is the code 306, RULE-PAGE-21).
            # What is checked for another parameter says nothing of this one (CLAMP-12)
            rows = [{'read': w['register'], 'expect': w['value']} for w in cd.writes or [] if mine in json.dumps(w.get('value'))][:1]
        rows.sort(key=lambda v: 0 if v['expect'] == mine else 1 if _carries(v['expect'], mine) else 2)
        # a declared tolerance is the device's resolution, of the register it is declared on (TOL-ROW-1); the
        # default 1.0 must not merge two of the rule's own values (RULE-TOL-1, ADR-0055)
        tol = next((float(v['tolerance']) for v in rows if v.get('tolerance') is not None), None)
        rule.tolerance = tol if tol is not None else rule.readback_tolerance(1.0, cd.params[rule.param].allowed)
        rule.target['_readback'] = rows[0]['read'] if rows else None         # None: nothing in the device carries it
        rule.target['_readback_plain'] = not rows or rows[0]['expect'] == mine
        rule.target['_verify'] = rows
        rule.target['_prove'] = [v for v in cd.verify or [] if v.get('read')]
        rule.target['_verify_params'] = {**{k: p.default for k, p in cd.params.items() if p.default is not None}, **plain_params(cd, rule.params or {})}
        rule.target['_allowed'] = list(cd.params[rule.param].allowed or [])
        rule.target['_min'] = cd.params[rule.param].min
        rule.target['_readback_group'] = cd.readback_group
        return None

    def _command_def(self, rule: RuleDef, cfg) -> Any:
        ch = self._chan(cfg, rule.target.get('command'))
        return ch[2] if ch else None

    def _drove(self, rule: RuleDef, cfg) -> Dict[str, str]:
        """What a decision is about, kept with it: the same rule may drive another command, in another
        unit, by the time it is read (F09)."""
        cdef = self._command_def(rule, cfg)
        p = cdef.params.get(rule.param) if cdef is not None else None
        return {'command': str(rule.target.get('command') or ''), 'param': rule.param,
                'unit': (getattr(p, 'unit', '') or '') if p is not None else '', 'signal_unit': rule.signal_unit or ''}

    def _refused(self, rule: RuleDef, cfg, want: Optional[Dict]) -> Optional[Dict[str, Any]]:
        """A value the command does not take (a clamp or a trim between two listed ones), and what it
        does take: said on the rule, never sent (RULE-PAGE-25). None: it takes it."""
        cdef = self._command_def(rule, cfg) if want else None
        if cdef is None:
            return None
        try:
            normalize_params(cdef, {**(rule.params or {}), **want})
        except ValueError as e:
            p = cdef.params.get(rule.param)
            return {'value': want.get(rule.param), 'why': str(e),
                    **({k: v for k in ('allowed', 'min', 'max') if (v := getattr(p, k)) not in (None, [])} if p else {})}
        return None

    def _targets(self, rule: RuleDef) -> List[Tuple[Any, Any]]:
        t = rule.target or {}
        out = []
        if t.get('device'):
            _i, cfg, client = self._find_device(t['device'])
            if cfg is not None:
                out.append((cfg, client))
        elif t.get('endpoint') and t.get('group'):
            for cfg in self._endpoint_devices(t['endpoint']):
                if (getattr(cfg, 'group_id', '') or 'units') == t['group']:
                    _i, _c, client = self._find_device(cfg.id)
                    out.append((cfg, client))
        return out

    def _state_copies(self) -> Tuple[Path, Path]:
        """The state and its second copy, written after it: one of them is whole whatever happened to the other."""
        return self._state_path, self._state_path.with_name('rules_state.bak.json')

    @staticmethod
    def _saved_channels(doc: Dict, now: float) -> Dict[Tuple[str, str], ChannelState]:
        """The motors' on/off and starts as the file holds them, aged by the time the gateway was down.
        Raises when they are not what a save writes."""
        saved = doc.get('_channels') or {}
        gone = max(0.0, time.time() - float(saved.get('saved_at') or time.time()))
        out = {}
        for key, d in (saved.get('channels') or {}).items():
            dev, _, cid = key.partition('\t')
            if dev and cid:
                aged = {k: (None if d.get(k) is None else float(d[k]) + gone)
                        for k in ('on_since', 'off_since', 'last_write')}
                out[(dev, cid)] = ChannelState.from_mirror(
                    {**d, **aged, 'starts': [float(a) + gone for a in d.get('starts') or []]}, now)
        return out

    def _load_state(self) -> Dict:
        bad = ''
        self._state_lost = False
        for path in self._state_copies():
            try:
                doc = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(doc, dict) or any(not isinstance(v, dict) for k, v in doc.items() if k != '_releases'):
                    raise ValueError('not what a save writes')
                self._saved_channels(doc, 0.0)
            except FileNotFoundError:
                continue
            except Exception as e:  # noqa: BLE001
                bad = bad or str(e) or type(e).__name__
                logger.error("%s unreadable: %s", path.name, e)
                continue
            if path != self._state_path:
                logger.error("rules_state.json is taken from its second copy")
                if bad:
                    self._alert('warn', 'rules:state', f'rules_state.json unreadable — its second copy is used ({bad})')
            return doc
        if bad:
            # operator clamps (setpoint ceilings!) and overrides silently vanishing is worth more than a
            # debug line, and what a motor did before is not known: see ``_chan_state``
            self._state_lost = True
            self._alert('warn', 'rules:state', f'rules_state.json unreadable, its second copy too — operator clamps and '
                                               f'overrides were lost, and a motor with a shortest stop waits that long '
                                               f'before it may start ({bad})')
        return {}

    def _save_state(self) -> None:
        # the data from a snapshot taken under the rules lock (the tick saves
        # without it, while a delete pops states), written under _save_lock:
        # a save never iterates a dict another thread changes, two saves never
        # share the .tmp at once, and an older snapshot never lands over a
        # newer one (RL-LOAD-R7). Order: _lock → _save_lock, never the reverse.
        with self.__dict__.get('_lock') or contextlib.nullcontext():
            gen = next(self.__dict__.setdefault('_save_seq', itertools.count(1)))
            data = {}
            for (rid, dev), st in list(self.states.items()):
                rec = {}
                if st.clamp or st.paused_until:
                    rec = {'clamp': dict(st.clamp) if st.clamp else st.clamp, **_pauses_to_store(st)}
                if st.forced:
                    rec['forced'] = dict(st.forced)
                if st.saved_counters():
                    rec['counters'] = st.saved_counters()
                if rec:
                    data[f"{rid}:{dev}"] = rec
            live = set(self.states)
            errors = dict(self.__dict__.get('errors') or {})
            store = self.__dict__.get('store')
            unreadable = bool(store is not None and (store.load_error or store.missing))
            # the channels' protection (a motor's last start, its starts of the
            # hour) outlives a restart too: ages, plus when they were taken
            chans = dict(self.__dict__.get('channels') or {})
            if chans:
                now = self._mono()
                data['_channels'] = {'saved_at': time.time(),
                                     'channels': {f"{d}\t{c}": st.export_mirror(now) for (d, c), st in chans.items()}}
            left = [self._saved_release(k, r) for k, r in list((self.__dict__.get('_release_retry') or {}).items())]
            if left:
                data['_releases'] = left
        with self.__dict__.setdefault('_save_lock', threading.Lock()):
            if gen < self.__dict__.get('_saved_gen', 0):
                return                                # a newer snapshot is on disk already
            self._saved_gen = gen
            self._write_state(data, live, errors, unreadable)

    def _write_state(self, data: Dict, live: set, errors: Dict, unreadable: bool) -> None:
        if errors or unreadable:
            # a rule in error has no state here (it is not evaluated): what was
            # saved for it — an operator clamp, a pause, its counters — waits
            # for it to be repaired instead of being dropped (RL-LOAD-R4)
            try:
                old = self._load_state()
            except Exception:  # noqa: BLE001
                old = {}
            for k, v in old.items():
                # only for a unit with no live state: one that has a state
                # said what it holds now (a force ended, a clamp cleared)
                if k not in ('_channels', '_releases') and k not in data and tuple(k.split(':', 1)) not in live \
                        and (unreadable or k.split(':', 1)[0] in errors):
                    data[k] = v
        try:
            text = json.dumps(data)
            for path in self._state_copies():
                # temp + fsync + replace — a crash mid-write used to leave a torn
                # file whose next load silently dropped every clamp/override
                tmp = path.with_suffix('.json.tmp')
                fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    f.write(text)
                    f.flush()
                    os.fsync(f.fileno())
                tmp.replace(path)
        except Exception as e:  # noqa: BLE001
            logger.warning("rules_state.json: %s", e)

    # ── the thread ───────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        # the stall watchdog measures from here until a tick completes: a first tick that
        # hangs is a stall too (RULES-STALL-1)
        self.__dict__['_started_mono'] = self._mono()
        self._thread = threading.Thread(target=self._loop, name='rules', daemon=True)
        self._thread.start()
        self._watchdog = threading.Thread(target=self._watch, name='rules-watchdog', daemon=True)
        self._watchdog.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)
            self._thread = None
        for w in self.__dict__.get('_writers', {}).values():
            w.shutdown(wait=False)
        kept = self.__dict__.get('versions')
        if kept is not None and not kept.flush(2.0):
            logger.warning("rule versions: the last changes may not be in the history")

    def _watch(self) -> None:
        """The rules' own failsafe: a rules thread that stopped ticking (stuck
        or dead) is said, as an alert, instead of silently deciding nothing."""
        stalled = False
        while not self._stop.wait(10.0):
            try:
                self.check_stall()
                stalled = False
            except Exception:  # noqa: BLE001
                if not stalled:
                    logger.exception("rules watchdog")
                stalled = True

    def check_stall(self, now: Optional[float] = None) -> Optional[str]:
        """Alert once when no tick ran for STALL_TICKS periods (at least
        30 s) while some rule is enabled; say when it is back."""
        now = self._mono() if now is None else now
        last = self.__dict__.get('_last_tick_mono')
        started = self.__dict__.get('_started_mono')
        # the later of the last completed tick and the last start (a restart must not be
        # judged by the previous run's tick); neither = never started, nothing to judge
        since = max((t for t in (last, started) if t is not None), default=None)
        live = any(r.enabled for r in self.rules.values())
        limit = max(30.0, STALL_TICKS * self._period())
        stalled = live and since is not None and now - since > limit
        was = self.__dict__.get('_stall_alerted', False)
        if stalled and not was:
            self._stall_alerted = True
            why = (f"the rules engine has not run for {int(now - last)} s — no rule is deciding"
                   if since == last else
                   f"the rules engine has not completed a tick since it started {int(now - since)} s"
                   f" ago — no rule is deciding")
            logger.error(why)
            self._alert('error', 'rules:stalled', why, episode='rules:stalled')
            return why
        if not stalled and was:
            self._stall_alerted = False
            self._alert('info', 'rules:stalled', 'the rules engine runs again',
                        episode='rules:stalled', resolves=True)
        return None

    def _period(self) -> float:
        ev = [r.timing.every_s for r in self.rules.values() if r.enabled and r.id not in self.errors]
        return max(0.5, min(ev)) if ev else 2.0

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not gateway_role.wire_allowed():
                # a standby gateway runs no rule: the active one does. Its
                # state stays as it was, and the stall watchdog knows the
                # pause is on purpose.
                self.__dict__['_last_tick_mono'] = self._mono()
                self._stop.wait(self._period())
                continue
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 — one bad tick must not stop the controller
                logger.exception("rules tick: %s", e)
            self._stop.wait(self._period())

    # ── one tick ─────────────────────────────────────────────────────────────

    def _signal(self, rule: RuleDef, now: float) -> Tuple[Any, Optional[float], Optional[float]]:
        """Returns (value, age_s, sample_mono). ``sample_mono`` is the OLDEST
        input's raw monotonic stamp — the stable identity of this reading.
        It must travel to RuleState.evaluate unchanged: reconstructing it as
        now-age jitters by the walk time between two clock reads, so every
        tick looked like a new sample — the debounce counted ticks, and the
        max_step plausibility guard confirmed a spike against ITSELF on the
        next tick (a one-sample spike; audit 2026-10-01)."""
        if rule.kind == 'schedule' and not rule.when.strip():
            return True, 0.0, self._mono()            # the clock alone: always current
        expr = rule.signal if rule.kind in ('steps', 'trim') else rule.when
        exprs = [expr] + ([rule.release] if rule.kind == 'condition' and rule.release else [])
        timeless = not any(self._reads_values(e) for e in exprs)
        resolve = self._resolver_factory({})
        # what each input was, with its own stamp: the plausibility guard asks which one moved
        inputs = self.__dict__.setdefault('_inputs', {})[rule.id] = {}

        def read(name):
            v = resolve(_unprepare(name))
            inputs[name] = (v, (getattr(resolve, 'touched_mono', None) or [None])[-1])
            return v
        # fresh(), count_fresh() and age() answer from the same resolver;
        # first() keeps its rules behaviour (no staleness passed to it)
        _fresh = ((lambda n: resolve.is_stale(_unprepare(n))) if hasattr(resolve, 'is_stale') else None)
        _age = ((lambda n: resolve.age_of(_unprepare(n))) if hasattr(resolve, 'age_of') else None)
        # what ema() and hysteresis() remember, per rule and per formula
        memos = self.__dict__.setdefault('_expr_memo', {})
        try:
            tree = expressions.compile_expression(_prepare(expr))
            val = expressions.evaluate_tree(tree, read, fresh=_fresh, age=_age,
                                            memo=memos.setdefault((rule.id, expr), {}))
            # hysteresis: the release is read with the same resolver, so its
            # inputs count in the signal's age (the oldest input decides)
            rel = None
            if rule.kind == 'condition' and rule.release:
                rel = expressions.evaluate_tree(expressions.compile_expression(_prepare(rule.release)),
                                                _wrap_resolver(resolve), fresh=_fresh, age=_age,
                                                memo=memos.setdefault((rule.id, rule.release), {}))
        except expressions.MissingValue:
            return None, None, None
        except expressions.ExpressionError as e:
            logger.debug("rule %s: %s", rule.id, e)
            return None, None, None
        # the store stamps every value with a monotonic time; a value without
        # one has no known age and is treated as stale (fail closed)
        # — also when only ONE of the inputs has none (CX-LOGIC-02)
        smono = expressions.oldest_mono(getattr(resolve, 'touched_mono', None))
        age = (self._mono() - smono) if smono is not None else None
        if timeless:
            # only the clock and the rules' own counters: always current, and
            # every tick is a new sample
            smono = self._mono()
            age = 0.0
        if rule.kind == 'condition':
            return ((bool(val), bool(rel)) if rule.release else bool(val)), age, smono
        if rule.kind == 'schedule':
            return bool(val), age, smono
        return val, age, smono

    def _keep(self, rule: RuleDef) -> Optional[bool]:
        """Does `keep_on_while` hold now (ADR-0086)? None when it cannot be told: a value missing, or older
        than the rule's own limit. Apart from the signal: what is not known here only lets the target stop."""
        expr = rule.keep_on_while
        if not expr:
            return None
        resolve = self._resolver_factory({})
        _fresh = ((lambda n: resolve.is_stale(_unprepare(n))) if hasattr(resolve, 'is_stale') else None)
        _age = ((lambda n: resolve.age_of(_unprepare(n))) if hasattr(resolve, 'age_of') else None)
        try:
            val = expressions.evaluate_tree(expressions.compile_expression(_prepare(expr)), _wrap_resolver(resolve),
                                            fresh=_fresh, age=_age, memo=self.__dict__.setdefault('_expr_memo', {})
                                            .setdefault((rule.id, 'keep_on_while', expr), {}))
        except (expressions.MissingValue, expressions.ExpressionError) as e:
            logger.debug("rule %s keep_on_while: %s", rule.id, e)
            return None
        if self._reads_values(expr):
            mono = expressions.oldest_mono(getattr(resolve, 'touched_mono', None))
            if mono is None or self._mono() - mono > rule.stale_after_s:
                return None
        return bool(val)

    # ── channels and the referee (rules phase 3) ───────────────────────────

    def _chan(self, cfg, command: str) -> Optional[Tuple[str, Dict, Any]]:
        """(channel id, the template's channel settings, the command's
        definition — an alias resolved) for a command of a device."""
        cache = self.__dict__.setdefault('_chan_cache', {})
        key = (cfg.id, command)
        got = cache.get(key, _MISS)
        if got is not _MISS:
            return got
        cmds = self._commands_for(cfg) or []
        defs = {c['def'].name: c['def'] for c in cmds}
        if command not in defs:
            got = None
        else:
            cid = assign_channels(defs)[command]
            ccfg = dict(((cmds[0].get('channels') or {}) if cmds else {}).get(cid) or {})
            d = defs[command]
            if d.alias and d.alias.get('command') in defs:
                d = defs[d.alias['command']]
            got = (cid, ccfg, d)
        # the value computed here is returned, not re-read from the cache: the
        # API clears it from other threads (a binding saved), which raised
        # KeyError between the store and the read (CR2-9)
        cache[key] = got
        return got

    def _pace_of(self, cfg, command: str) -> Dict[str, float]:
        """The channel's pace keys that are set (non-zero), from its
        effective settings (the template's, a device's override)."""
        ch = self._chan(cfg, command) if command else None
        if ch is None:
            return {}
        out = {}
        for k in PACE_KEYS:
            try:
                v = float(ch[1].get(k) or 0)
            except (TypeError, ValueError):
                v = 0.0
            if v:
                out[k] = v
        return out

    @staticmethod
    def _fast_steps(rule: RuleDef) -> bool:
        return rule.kind == 'steps' and any(s.fast for s in rule.steps)

    def pace_conflicts(self, rule: RuleDef) -> List[str]:
        """A `steps` rule with a `fast` step on a channel with a pace — what
        the API refuses (ADR-0022, operator Q5): its emergency step passes the
        pace, its other reasserts wait on it."""
        if not self._fast_steps(rule):
            return []
        out = []
        for c, _ in self._targets(rule):
            ch = self._chan(c, rule.target.get('command'))
            pace = self._pace_of(c, rule.target.get('command'))
            if ch is not None and pace:
                said = ', '.join(f"{k} {v:g}" for k, v in pace.items())
                out.append(f"target: channel {ch[0]} of {c.id} has a pace ({said}) — a steps rule with a fast "
                           f"step may not drive a paced channel (its emergency step would pass the pace, its "
                           f"other reasserts wait on it): remove the pace from the device's channel, or `fast` "
                           f"from the step")
        return out

    def armed_devices(self) -> Dict[str, set]:
        """{rule id: the device ids it reads or writes} of every armed,
        enabled rule that can run — what a bus scan must not slow down
        unasked (L3.7). Reads are the `device.field` references of its
        formulas; writes, its target's units."""
        with self._lock:
            live = [(rid, r, dict(self.raw.get(rid) or {})) for rid, r in self.rules.items()
                    if r.mode == 'armed' and r.enabled and rid not in self.errors]
            targets = {rid: {getattr(cfg, 'id', '') for cfg, _c in self._targets(r)} for rid, r, _raw in live}
        out: Dict[str, set] = {}
        for rid, r, raw in live:
            devs = set(targets.get(rid) or ())
            if (r.target or {}).get('device'):
                devs.add(str(r.target['device']))
            for key in _INPUT_KEYS:
                expr = str(raw.get(key) or getattr(r, key, '') or '').strip()
                if expr:
                    devs |= {ref.split('.', 1)[0] for ref in input_check.refs_of(expr)}
            out[rid] = {d for d in devs if d}
        return out

    def fast_rule_on(self, device_id: str, cid: str) -> Optional[str]:
        """An armed, enabled `steps` rule with a `fast` step that drives
        channel ``cid`` of the device — a pace may not be given to it (Q5)."""
        for rid, rule in list(self.rules.items()):
            if rule.mode != 'armed' or not rule.enabled or rid in self.errors or not self._fast_steps(rule):
                continue
            for c, _ in self._targets(rule):
                ch = self._chan(c, rule.target.get('command')) if c.id == device_id else None
                if ch is not None and ch[0] == cid:
                    return rid
        return None

    # ── to a partner gateway (high availability) ──
    def export_mirror(self) -> Dict[str, Any]:
        """Every rule's state on every unit and every channel's protection, for
        a standby partner to hold: what it needs to carry on, not restart."""
        now = self._mono()
        with self._lock:
            states = {f"{rid}\t{dev}": st.export_mirror(now) for (rid, dev), st in self.states.items()}
            chans = {f"{dev}\t{cid}": c.export_mirror(now)
                     for (dev, cid), c in (self.__dict__.get('channels') or {}).items()}
        return {'states': states, 'channels': chans}

    def import_mirror(self, data: Dict[str, Any]) -> Dict[str, int]:
        """Take the partner's states and channels. Rules or units this gateway
        does not have are left out (counted)."""
        now = self._mono()
        took = left = 0
        with self._lock:
            for key, d in (data.get('states') or {}).items():
                rid, _, dev = key.partition('\t')
                rule = self.rules.get(rid) if isinstance(self.rules, dict) else None
                if rule is None or not isinstance(d, dict):
                    left += 1
                    continue
                st = self.states.get((rid, dev)) or RuleState(rule)
                st.import_mirror(d, now)
                self.states[(rid, dev)] = st
                took += 1
            chans = self.__dict__.setdefault('channels', {})
            for key, d in (data.get('channels') or {}).items():
                dev, _, cid = key.partition('\t')
                if isinstance(d, dict) and dev and cid:
                    chans[(dev, cid)] = ChannelState.from_mirror(d, now)
        return {'states': took, 'states_left_out': left, 'channels': len(data.get('channels') or {})}

    def _chan_state(self, dev: str, cid: str) -> ChannelState:
        chans = self.__dict__.setdefault('channels', {})
        c = chans.get((dev, cid))
        if c is None:
            c = ChannelState()
            # the saved state could not be read: the motor may have stopped a moment before this process
            # started, so its shortest stop runs from there. Nothing is known of whether it runs
            c.off_since = self.__dict__.get('_unknown_since')
            c = chans.setdefault((dev, cid), c)
        return c

    def _eff_prio(self, rule: RuleDef, st: Optional[RuleState]) -> Tuple[int, bool]:
        forced = bool(st is not None and st.forced and st.forced.get('until', 0) > self._clock())
        return (max(rule.prio(), MANUAL) if forced else rule.prio()), forced

    @staticmethod
    def _bid(rule: RuleDef, cdef, want: Optional[Dict], param: str = '') -> Optional[float]:
        """What a want asks for, as the lowest or the highest value of a channel compares it: the rule's
        parameter, or ``param``, with the command's default when the want leaves it out."""
        from multibus.control.rules import _num
        v = (want or {}).get(param or rule.param)
        if v is None and param and cdef is not None and param in cdef.params:
            v = cdef.params[param].default
        return _num(v)

    def _comparable(self, dev: str, mine: Candidate, others: List[Candidate], cdef, want: Optional[Dict]) -> None:
        """Rules of one channel that ask through different parameters (a limit, its timer) are compared on
        the one the command is about: 0 seconds is not lower than 25 % (CHAN-CMP-1)."""
        if all(o.param == mine.param for o in others):
            return
        def about(cd) -> str:
            return 'value' if 'value' in cd.params else next(iter(cd.params), '')
        mine.value = self._bid(self.rules.get(mine.rule), cdef, want, about(cdef)) if self.rules.get(mine.rule) else mine.value
        for o in others:
            rule, st = self.rules.get(o.rule), self.states.get((o.rule, dev))
            ch = next((self._chan(c, rule.target.get('command')) for c, _ in self._targets(rule) if c.id == dev), None) if rule else None
            if ch is not None and st is not None:
                o.value = self._bid(rule, ch[2], st.want, about(ch[2]))

    def _candidates(self, dev: str, cid: str, exclude: str = '') -> List[Candidate]:
        """The armed rules with an opinion on this channel of this device."""
        out = []
        now = self._clock()
        for rid, rule in list(self.rules.items()):
            if rid == exclude or not rule.enabled or rule.mode != 'armed' or rid in self.errors:
                continue
            st = self.states.get((rid, dev))
            if st is None or st.want is None or (st.paused_until is not None and now < st.paused_until):
                continue
            ch = next((self._chan(c, rule.target.get('command')) for c, _ in self._targets(rule) if c.id == dev), None)
            if ch is None or ch[0] != cid:
                continue
            prio, forced = self._eff_prio(rule, st)
            out.append(Candidate(rid, prio, self._bid(rule, ch[2], st.want), forced, rule.param))
        return out

    _ONOFF_KEYS = ('min_on_s', 'min_off_s', 'max_starts_per_h')

    def _rule_timers(self, dev: str, cid: str, prio: Optional[int] = None) -> Dict[str, Tuple[float, str]]:
        """The strictest on/off timers of the armed, enabled, unpaused,
        error-free rules on this channel of this device — with an effective
        priority of at least ``prio`` when given — as {key: (value, rule)}
        (A9-03, ADR-0059): the largest minimum run / stop time, the fewest
        starts per hour."""
        out: Dict[str, Tuple[float, str]] = {}
        now = self._clock()
        for rid, rule in list(self.rules.items()):
            t = rule.timing
            if not rule.enabled or rule.mode != 'armed' or rid in self.errors or not t.onoff():
                continue
            st = self.states.get((rid, dev))
            if st is not None and st.paused_until is not None and now < st.paused_until:
                continue
            ch = next((self._chan(c, rule.target.get('command')) for c, _ in self._targets(rule) if c.id == dev), None)
            if ch is None or ch[0] != cid:
                continue
            if prio is not None and self._eff_prio(rule, st)[0] < prio:
                continue
            for k in self._ONOFF_KEYS:
                v = float(getattr(t, k, 0) or 0)
                if not v:
                    continue
                if k not in out or (v < out[k][0] if k == 'max_starts_per_h' else v > out[k][0]):
                    out[k] = (v, rid)
        return out

    @staticmethod
    def _merged(ccfg: Dict[str, Any], timers: Dict[str, Tuple[float, str]]) -> Dict[str, Any]:
        """The channel's own settings, made as strict as the rules' timers."""
        if not timers:
            return ccfg
        m = dict(ccfg)
        for k, (v, _) in timers.items():
            cur = float(m.get(k) or 0)
            m[k] = (min(cur, v) if cur else v) if k == 'max_starts_per_h' else max(cur, v)
        return m

    def _gate(self, rule: RuleDef, cfg):
        """The referee's word for one rule on one unit, asked at the moment
        it would write: yield to a rule that wins the channel, or hold for
        the channel's own protection (minimum run / stop, starts per hour)."""
        ch = self._chan(cfg, rule.target.get('command'))
        if ch is None:
            return None
        cid, ccfg, cdef = ch
        combine = ccfg.get('combine', 'priority') if ccfg.get('combine') in COMBINE else 'priority'

        def gate(want, urgent):
            st = self.states.get((rule.id, cfg.id))
            prio, forced = self._eff_prio(rule, st)
            me = Candidate(rule.id, prio, self._bid(rule, cdef, want), forced, rule.param)
            others = self._candidates(cfg.id, cid, exclude=rule.id)
            if combine in ('min', 'max'):
                self._comparable(cfg.id, me, others, cdef, want)
            for o in sorted(others, key=lambda c: (-c.prio, c.rule)):
                if beats(o, me, combine):
                    if combine in ('min', 'max') and o.value is not None:
                        # a tie is not "lower": both ask the same (RULE-TIE-TEXT-1)
                        how = (f"it asks the same {rule.param} {o.value:g}" if o.value == me.value else
                               f"{rule.param} {o.value:g} is {'lower' if combine == 'min' else 'higher'}")
                    else:
                        how = f"priority {o.prio}{' (forced)' if o.forced else ''} over {prio}"
                    return ('yield', f"yields to {o.rule} on {cid}: {how}", o.rule)
            if urgent:
                return None
            # a rule's write is held by the strictest rule of its rank or above
            # on the channel, not only by its own timers (A9-03, ADR-0059)
            eff = self._merged(ccfg, self._rule_timers(cfg.id, cid, prio))
            why = self._chan_state(cfg.id, cid).hold(eff, turns_on(cdef, dict(want or {})), self._mono())
            return ('hold', f'{cid}: {why}', '') if why else None
        return gate

    def _shares_timers(self, rule: RuleDef, cfg) -> bool:
        """Rules' on/off timers hold this rule's writes on its channel: its
        reasserts ask the gate too (ADR-0059) — also when its own timers are
        the strictest, since the channel's on/off may be another writer's."""
        ch = self._chan(cfg, rule.target.get('command'))
        if ch is None:
            return False
        st = self.states.get((rule.id, cfg.id))
        return bool(self._rule_timers(cfg.id, ch[0], self._eff_prio(rule, st)[0]))

    def channel_hold(self, cfg, command: str, params: Dict) -> Optional[str]:
        """For a command from outside (API, MQTT, HA): why the channel's
        protection holds it now, or None."""
        ch = self._chan(cfg, command)
        if ch is None:
            return None
        cid, ccfg, cdef = ch
        why = self._chan_state(cfg.id, cid).hold(ccfg, turns_on(cdef, dict(params or {})), self._mono())
        return f'{cid}: {why}' if why else None

    def channel_hold_s(self, cfg, command: str, params: Dict) -> Optional[Tuple[str, float]]:
        """channel_hold with the seconds until the channel opens (the
        `retry_after_s` a controller is told, ADR-0018)."""
        ch = self._chan(cfg, command)
        if ch is None:
            return None
        cid, ccfg, cdef = ch
        got = self._chan_state(cfg.id, cid).hold_s(ccfg, turns_on(cdef, dict(params or {})), self._mono())
        return (f'{cid}: {got[0]}', got[1]) if got else None

    def channel_reconcile(self, cfg, command: str, params: Dict) -> None:
        """Nothing was written, the device already held it: an unknown
        on/off is learnt, no start counted, no write stamped (CMD-Q-5)."""
        ch = self._chan(cfg, command)
        if ch is not None:
            c = self._chan_state(cfg.id, ch[0])
            # the sequence moves only when the channel's state did (an on/off
            # learnt): a no-op refresh must not make a rule's next reassert
            # ask the hold, judged on its own earlier write (RC-4)
            if c.reconcile(turns_on(ch[2], dict(params or {})), self._mono()):
                c.seq = self._next_seq()
                self._save_state()

    def channel_note(self, cfg, command: str, params: Dict, pace_only: bool = False, unsure: bool = False) -> None:
        """A write went out on the channel — whoever sent it. ``pace_only``:
        a write that says nothing about on/off (a legacy raw lease revert on a
        command's register, ADR-0022 D8) stamps the pace only. ``unsure``: it
        went out and nobody knows whether it arrived. A start or a stop is on
        disk at once: a restart must not forget it (CMD-CHAN-2)."""
        ch = self._chan(cfg, command)
        if ch is not None:
            c = self._chan_state(cfg.id, ch[0])
            was = (c.on, c.by_itself, c.pending)
            (c.note_unsure if unsure else c.note)(None if pace_only else turns_on(ch[2], dict(params or {})), self._mono())
            c.pending = None
            c.seq = self._next_seq()
            if was != (c.on, c.by_itself, None):
                self._save_state()

    def channel_intend(self, cfg, command: str, params: Dict) -> None:
        """A start or a stop is about to go out (under the bus lock): kept on disk until
        ``channel_note`` or ``channel_unsent`` says how it ended."""
        ch = self._chan(cfg, command)
        on = turns_on(ch[2], dict(params or {})) if ch is not None else None
        if on is not None:
            c = self._chan_state(cfg.id, ch[0])
            if on != c.on or c.by_itself:
                c.pending = on
                self._save_state()

    def channel_unsent(self, cfg, command: str) -> None:
        """Nothing went out after all."""
        c = self._channel_of(cfg, command)
        if c is not None and c.pending is not None:
            c.pending = None
            self._save_state()

    def _next_seq(self) -> int:
        # runtime-wide (ADR-0021 D2): a channel replaced at load or by an HA
        # import starts again at None, never at a number a job captured
        return next(self.__dict__.setdefault('_write_seq', itertools.count(1)))

    def _seq_of(self, cfg, command: str) -> Optional[int]:
        """The channel's write sequence number now, or None (never stamped,
        or no channel). Read without creating the channel's state."""
        c = self._channel_of(cfg, command)
        return c.seq if c is not None else None

    def _channel_of(self, cfg, command: str) -> Optional[ChannelState]:
        ch = self._chan(cfg, command)
        return (self.__dict__.get('channels') or {}).get((cfg.id, ch[0])) if ch is not None else None

    def _recheck_for(self, rule: RuleDef, cfg, want: Optional[Dict], urgent: bool,
                     seq: Optional[int]) -> Callable[[], Optional[Tuple[str, str]]]:
        """What the head of the bus asks for a rule's job (ADR-0021 D3), on
        what the rules thread captured when it decided (D1) — never on the
        live RuleState, which the next tick may already have changed."""
        want = dict(want or {})
        st = self.states.get((rule.id, cfg.id))
        until = st.forced['until'] if st is not None and st.forced and st.state == 'forced' else None
        asker = st if st is not None and st.want else None                # a rest, a release: asked with nothing wanted
        return lambda: self._recheck(rule, cfg, want, bool(urgent), seq, until, asker)

    def _recheck(self, rule: RuleDef, cfg, want: Dict, urgent: bool,
                 seq: Optional[int], until: Optional[float] = None,
                 asker: Optional[RuleState] = None) -> Optional[Tuple[str, str]]:
        """Under the bus lock, just before a rule's write: (dropped, why) or
        None. Paused since the decision (any rule under safety, urgent
        included: someone took the channel to set it — decided 2026-10-25);
        over a ceiling set since; the rule asks for something else since, or the force
        it was for is over (``until``);
        the referee gave the channel to another rule; the channel was written
        since the decision and holds. Reads rules / states / channels without
        rt._lock (as _candidates and safety_holder do) and never calls
        owner_of: nothing holding rt._lock waits for a bus (lock order bus →
        rt._lock).

        The rule as it is now (a reload may have changed its priority since
        the decision — RC-6); one deleted meanwhile is judged as it was
        decided (its delete released the channel; nothing newer to ask)."""
        rule = self.rules.get(rule.id) or rule
        st = self.states.get((rule.id, cfg.id))
        if rule.prio() < LAYERS['safety'] and st is not None and st.paused_until is not None:
            left = st.paused_until - self._clock()
            if left > 0:
                return 'paused', f'paused by an override for {int(left)} s'
        # over the rule's own ceiling, set since the decision (CLAMP-2): any rule, an urgent want too — the
        # next evaluation asks for the ceiling, as urgently
        top = st.ceiling(self._clock()) if st is not None else None
        if top is not None and st.over(want, top):
            return 'capped', f'{rule.asked(want):g} is over the ceiling set meanwhile, {top:g}'
        # the rule asks for something else by now: that is what goes out, at the next evaluation (QUEUE-1)
        if st is not None and st.want and any(st.want.get(k, v) != v for k, v in want.items()):
            return 'superseded', 'the rule asks for something else by now'
        # or for nothing any more (QUEUE-2); a state made anew by a reload has not asked yet, and says nothing
        if st is not None and st is asker and not st.want:
            return 'superseded', 'the rule asks for nothing by now'
        if until is not None and self._clock() >= until:
            return 'expired', 'the time of the force is up'
        # the yield is asked always, an urgent want's too: an emergency write
        # must not overwrite a stricter want of a rule that won the channel
        # since (ADR-0022, review MED 2); urgency exempts from the hold only
        gate = self._gate(rule, cfg)
        g = gate(want, bool(urgent)) if gate is not None else None
        if g is None:
            return None
        if g[0] == 'yield':
            return 'yielded', g[1]
        # the hold only when the channel moved since the decision: what the
        # tick saw it already judged (a reassert is not held there)
        cur = self._seq_of(cfg, rule.target.get('command'))
        if cur is None or cur != seq:
            return 'held', g[1]
        return None

    def safety_holder(self, device_id: str, command: str) -> Optional[str]:
        """An armed safety rule (priority ≥ 90) with an opinion on this
        command's channel: an outside command may not pause it."""
        cfg = next((c for r in self.rules.values() for c, _ in self._targets(r) if c.id == device_id), None)
        ch = self._chan(cfg, command) if cfg is not None else None
        if ch is None:
            return None
        safe = [c for c in self._candidates(device_id, ch[0]) if c.prio >= LAYERS['safety']]
        return safe[0].rule if safe else None

    def pause_channel(self, device_id: str, command: str, seconds: float, *, who: str, via: str,
                      params: Optional[Dict[str, Any]] = None) -> Dict[str, tuple]:
        """An outside command takes the channel for a while: every armed
        rule on it under the safety layer is paused. An action's pause is on this device only. Gives
        what ``unhold`` needs, should a switch's write not be done."""
        undo: Dict[str, tuple] = {}
        cfg = next((c for r in self.rules.values() for c, _ in self._targets(r) if c.id == device_id), None)
        ch = self._chan(cfg, command) if cfg is not None else None
        for rid, rule in list(self.rules.items()):
            if rule.mode != 'armed' or not rule.enabled or rule.prio() >= LAYERS['safety']:
                continue
            mine = next((self._chan(c, rule.target.get('command')) for c, _ in self._targets(rule) if c.id == device_id), None)
            if mine is not None and ch is not None and mine[0] == ch[0]:
                st = self.states.get((rid, device_id))
                was = next((u for u, by in _pauses_of(st) if by == via), None) if st is not None else None
                switched = st._switched if st is not None else None
                self.override(rid, seconds, who=who, via=via, device=device_id if str(via).startswith(ACTION_TAGS) else None)
                if st is not None:
                    undo[rid] = (was, next((u for u, by in _pauses_of(st) if by == via), None), switched)
                    if str(via).startswith(HOLD_TAG) and rule.target.get('command') == command:
                        st.note_switch(params or {}, self._mono())
        return undo

    def unhold(self, via: str, device_id: str, undo: Dict[str, tuple]) -> None:
        """The switch's write this pause was for was not done: back to what an earlier press of it had
        asked for, or none. A pause lifted, or set again, meanwhile is not touched."""
        now = self._clock()
        with self._lock:
            for rid, (was, put, switched) in undo.items():
                st = self.states.get((rid, device_id))
                if st is None or put is None or (put, via) not in _pauses_of(st):
                    continue
                rows = [p for p in _pauses_of(st) if p[1] != via]
                _put_pauses(st, rows + ([(was, via)] if was and was > now else []))
                st._switched = switched
                st.after_hold = True                  # a write that failed may have reached the device
            self._save_state()

    def run_pauses(self, prefix: str) -> List[Tuple[str, str]]:
        """(whose, device) of every pause a run whose tag starts with ``prefix`` put on a rule here."""
        with self._lock:
            return sorted({(by, dev) for (_rid, dev), st in self.states.items()
                           for _until, by in [(None, st.paused_by), *_kept_pauses(st.paused_before)]
                           if str(by or '').startswith(prefix)})

    def pauses_by(self, via: str) -> List[Tuple[str, str, float]]:
        """(rule, device, until) of the pauses ``via`` holds now."""
        now = self._clock()
        with self._lock:
            return sorted((rid, dev, until) for (rid, dev), st in self.states.items()
                          for until, by in _pauses_of(st) if by == via and until is not None and until > now)

    def channel_view(self, cfg) -> List[Dict[str, Any]]:
        """Every channel of a device: its commands, settings, the rules on it
        (winner first) and the motor's state."""
        cmds = self._commands_for(cfg) or []
        defs = {c['def'].name: c['def'] for c in cmds}
        ids = assign_channels(defs) if defs else {}
        settings = (cmds[0].get('channels') or {}) if cmds else {}
        now = self._mono()
        wall = self._clock()
        out = []
        for cid in sorted(set(ids.values())):
            ccfg = dict(settings.get(cid) or {})
            combine = ccfg.get('combine', 'priority')
            rules = []
            paused = 0.0
            for rid, rule in self.rules.items():
                for c, _ in self._targets(rule):
                    ch = self._chan(c, rule.target.get('command')) if c.id == cfg.id else None
                    if ch is None or ch[0] != cid:
                        continue
                    st = self.states.get((rid, cfg.id))
                    if (st is not None and st.paused_until is not None and rule.mode == 'armed'
                            and rule.enabled and rid not in self.errors):   # a rule in error drives nothing
                        paused = max(paused, st.paused_until - wall)
                    prio, forced = self._eff_prio(rule, st)
                    rules.append({'rule': rid, 'command': rule.target.get('command'),     # whose parameters `want` holds
                                  'mode': rule.mode, 'enabled': rule.enabled, 'layer': rule.layer or 'schedule',
                                  'priority': prio, 'forced': forced, 'want': st.want if st else None,
                                  'yielding_to': st.yielding_to if st else None})
            cands = self._candidates(cfg.id, cid)
            from multibus.control.arbiter import winner as _winner
            w = _winner(cands, combine)
            names = sorted(n for n, i in ids.items() if i == cid)
            # who an outside command meets on this channel: the rule driving
            # it (a paused one is not), an armed safety rule it may not pause,
            # and how long a pause still runs
            out.append({'channel': cid, 'label': ccfg.get('label', ''), 'combine': combine,
                        'commands': names, 'settings': ccfg,
                        # the strictest rules' on/off timers a rule's write meets here (ADR-0059)
                        'rule_timers': {k: {'value': v, 'rule': r_} for k, (v, r_)
                                        in self._rule_timers(cfg.id, cid).items()},
                        'winner': w.rule if w else None, 'rules': sorted(rules, key=lambda x: -x['priority']),
                        'state': self._chan_state(cfg.id, cid).snapshot(now),
                        'owner': self.owner_of(cfg.id, names[0], now=wall) if names else None,
                        'safety_holder': self.safety_holder(cfg.id, names[0]) if names else None,
                        'paused_until_s': round(paused, 1) if paused > 0 else None,
                        'max_override_s': MAX_OVERRIDE_S})
        return out

    def _reads_values(self, expr: str) -> bool:
        """Does the expression read any live value (a device.field)? One
        that reads only the clock or the counters has no age to go stale."""
        seen = self.__dict__.setdefault('_refs', {})
        if expr not in seen:
            ok, _err, refs = expressions.validate_expression(expr)
            seen[expr] = bool(refs) or not ok
        return seen[expr]

    def _rule_stat(self, rid: str, stat: str) -> Optional[float]:
        """run_today_h("id") & co.: hours on are the longest of the rule's
        units, starts are summed; None for a rule that does not exist."""
        units = [st for (r, _d), st in list(self.states.items()) if r == rid]
        if not units:
            return None
        if stat == 'run_today_h':
            return round(max(u.on_today_s for u in units) / 3600.0, 4)
        if stat == 'run_total_h':
            return round(max(u.on_total_s for u in units) / 3600.0, 4)
        if stat == 'starts_today':
            return sum(u.starts_today for u in units)
        if stat == 'starts_last_h':
            # counted, never trimmed: a page may ask too, beside the tick that holds a start on this list
            now = self._mono()
            return sum(sum(1 for t in tuple(u._starts) if now - t < 3600) for u in units)
        return None

    def _code_of(self, cfg, name: str, text: str) -> Any:
        """A state register reads back as its text ("On"); the rule asks for
        its code (1). Map the text back through the register's own states, so
        "the device already holds it" and drift work on such registers too.
        Unknown → the text unchanged (the state machine then never compares it)."""
        try:
            _i, _c, client = self._find_device(cfg.id)
            regs = list(getattr(client, 'registers', None) or [])
            # a device read several ways keeps its maps on its parts
            for part in getattr(client, 'parts', None) or []:
                drv = part[1] if isinstance(part, tuple) else part
                regs += list(getattr(drv, 'registers', None) or [])
        except Exception:  # noqa: BLE001
            regs = []
        reg = next((r for r in regs if getattr(r, 'name', None) == name), None)
        for code, label in ((getattr(reg, 'enum', None) or {}).items() if reg is not None else ()):
            if str(label) == text:
                try:
                    return float(code)
                except (TypeError, ValueError):
                    return text
        return text

    def _read_back(self, cfg, name: str) -> Tuple[Any, Optional[float], Optional[float]]:
        """One register of the unit as its number, how old it is, and when that is too old."""
        val, age, every = self._reading(cfg, name)
        return (None, None, None) if val is None else (val, age, 3.0 * every if every else 3.0 * 3600)

    def _reading(self, cfg, name: str) -> Tuple[Any, Optional[float], Optional[float]]:
        """One register of the unit as its number, how old it is, and how often it is read (None: not said)."""
        resolve = self._resolver_factory({})
        try:
            val = resolve(f"{cfg.id}.{name}")
        except Exception:  # noqa: BLE001
            val = None
        if val is None:
            return None, None, None
        if isinstance(val, str):
            val = self._code_of(cfg, name, val)
        mono = [m for m in (getattr(resolve, 'touched_mono', None) or []) if m is not None]
        iv = getattr(resolve, 'touched_interval', None) or []
        age = (self._mono() - max(mono)) if mono else None
        return val, age, float(iv[0]) if iv and iv[0] else None

    def read_back(self, cfg, name: str) -> Tuple[Any, Optional[float], Optional[float]]:
        """The same reading for who shows it (a quick action's switch, ADR-0082), too old as the pages
        judge it: a rule may lean on a value of an hour ago, a person is not told "on" by it."""
        val, age, every = self._reading(cfg, name)
        return val, age, None if val is None else max(3.0 * (every or 5.0), 60.0)

    def _actual(self, rule: RuleDef, cfg) -> Tuple[Any, Optional[float], Optional[float]]:
        """What the unit holds, in the words of the rule's parameter."""
        rb = rule.target.get('_readback')
        if not rb:
            return None, None, None
        val, age, stale = self._read_back(cfg, rb)
        if val is None or rule.target.get('_readback_plain', True):
            return val, age, stale
        # not the value itself but what it is written as: the value that reads back like this
        st = self.states.get((rule.id, cfg.id))
        allowed = rule.target.get('_allowed') or []
        known = [((st.want if st else None) or {}).get(rule.param), ((st.commanded if st else None) or {}).get(rule.param),
                 *allowed, (rule.safe_params or {}).get(rule.param), *([] if allowed else [val, rule.target.get('_min')])]
        # (a charger at 16 A nobody asked for reads 16: its current register carries the value)
        for v in known:
            if isinstance(v, (int, float)) and not isinstance(v, bool) and self._reads_as(rule, cfg, v, rb, val):
                return v, age, stale
        return Unlike(f"{rb} {val:g}" if isinstance(val, (int, float)) else f"{rb} {val}"), age, stale     # none: never a match

    def _reads_as(self, rule: RuleDef, cfg, value, primary: str, held, age: Optional[float] = None,
                  since_write: Optional[float] = None) -> bool:
        """Every register that must follow this value agrees with it, as far as it is known.
        ``age``: how old the primary read-back is; one much older says nothing, nor does one
        read before the rule's last write, ``since_write`` seconds ago."""
        for row in rule.target.get('_verify') or []:
            got, got_age = (held, None) if row['read'] == primary else self._read_back(cfg, row['read'])[:2]
            if age is not None and got_age is not None and got_age > age + 5.0:
                continue
            if since_write is not None and row['read'] != primary and (got_age is None or got_age >= since_write):
                continue
            try:
                want = evaluate(row['expect'], {**(rule.target.get('_verify_params') or {}), rule.param: value})
                if got is not None and abs(float(got) - float(want)) > max(float(row.get('tolerance') or 0), 1e-6):
                    return False
            except Exception:  # noqa: BLE001 — a text, a parameter without a value: not comparable
                if row['read'] == primary:
                    return False
        return True

    def _holds(self, rule: RuleDef, cfg, want: Dict) -> bool:
        """The value matches; do the registers that go with it (the enable flag of a limit, the run
        word beside a frequency) say the same?"""
        rb, value = rule.target.get('_readback'), (want or {}).get(rule.param)
        if len(rule.target.get('_verify') or []) < 2 or not isinstance(value, (int, float)):
            return True
        _val, age, _stale = self._read_back(cfg, rb)
        st = self.states.get((rule.id, cfg.id))
        floor = max((t for t in (getattr(st, 'last_cmd_ts', None), getattr(st, 'readback_floor', None)) if t is not None), default=None)
        return self._reads_as(rule, cfg, value, rb, None, age=age if age is not None else 0.0,
                              since_write=None if floor is None else self._mono() - floor)

    def _proves(self, rule: RuleDef, cfg, want: Dict) -> Optional[bool]:
        """Does the device hold ALL of what is asked, by readings of its own? Asked before a write is left
        out: a percentage read alone does not say that the limit is enabled (PROVE-1). None: it is not
        known, a register of the command has not been read since."""
        st = self.states.get((rule.id, cfg.id))
        floor = max((t for t in (getattr(st, 'last_cmd_ts', None), getattr(st, 'readback_floor', None)) if t is not None), default=None)
        known: Optional[bool] = True
        for row in rule.target.get('_prove') or []:
            try:
                expect = float(evaluate(row['expect'], {**(rule.target.get('_verify_params') or {}), **(want or {})}))
            except Exception:  # noqa: BLE001 — a text, a parameter without a value: nothing to compare
                continue
            got, age, stale = self._read_back(cfg, row['read'])
            if age is None or (stale is not None and age > stale) or (floor is not None and self._mono() - age <= floor):
                known = None
                continue
            tol = rule.tolerance if row['read'] == rule.target.get('_readback') else float(row.get('tolerance') or 0)
            try:
                if abs(float(got) - expect) > max(tol, 1e-6):
                    return False
            except (TypeError, ValueError):
                return False
        return known

    def tick(self, now: Optional[float] = None) -> List[Dict]:
        now = self._clock() if now is None else now
        # The state machine's INTERVAL math (rate limit, reassert, staleness,
        # debounce identity) runs on the monotonic clock — a chrony step
        # of minutes froze or prematurely expired those windows
        # on the wall clock, delaying the reassert that restores a Fronius
        # limit after RvrtTms (audit 2026-10-01). `now` stays the wall clock
        # for Decision timestamps and the wall-persisted paused_until/clamp.
        mono_now = self._mono()
        self._follow_clock()
        out = []
        with self._lock:
            rules = [r for r in self.rules.values() if r.enabled and r.id not in self.errors]
            idle = [r for r in self.rules.values() if not r.enabled or r.id in self.errors]
            # the generation each rule had when it was read: a rule that leaves
            # armed while this tick still evaluates it writes nothing (§7)
            self._tick_gens = dict(self.__dict__.get('_gen') or {})
        self.__dict__.setdefault('_chan_cache', {}).clear()      # commands may have changed
        self._settle()                                           # answers that came back since the last tick
        # the higher priority decides first: a lower rule then sees the
        # channel already taken in the same tick, never writes over it
        rules.sort(key=lambda r: -r.prio())
        for rule in rules:
            try:
                out.extend(self._tick_rule(rule, now, mono_now))
                if self.tick_errors.pop(rule.id, None):
                    self._alarm_over(f'rule-fail:{rule.id}', 'evaluated again')
            except Exception as e:  # noqa: BLE001 — one rule's fault must not stop the others
                # visible where the operator looks (the card, an alert) — a rule
                # that silently stopped deciding must not look healthy
                why = f"evaluation failed: {type(e).__name__}: {e}"
                if self.tick_errors.get(rule.id) != why:
                    logger.exception("rule %s: %s", rule.id, why)
                    if self.alert_mgr is not None:
                        try:
                            self.alert_mgr.fire('error', f'rule-fail:{rule.id}', 'rules', f"rule '{rule.id}': {why}")
                        except Exception:  # noqa: BLE001
                            pass
                self.tick_errors[rule.id] = why
        # a rule that is not evaluated still says so on the broker — its
        # retained state must not keep the last one it had while it ran
        # (disabled mid-curtail, it went on reading "lowering")
        for rule in idle:
            try:
                self._publish_state(rule)
            except Exception:  # noqa: BLE001
                pass
        try:
            self._retry_releases()
        except Exception as e:  # noqa: BLE001 — never the tick
            logger.warning("rule releases: %s", e)
        self._wait_sent()
        self.last_tick = now
        self.__dict__['_last_tick_mono'] = self._mono()
        if now - getattr(self, '_saved_at', 0.0) >= 60:     # the counters survive a restart
            self._saved_at = now
            if any(st.saved_counters() for st in getattr(self, 'states', {}).values()) \
                    or self.__dict__.get('channels'):
                self._save_state()
        return out

    def _tick_rule(self, rule: RuleDef, now: float, mono_now: float) -> List[Dict]:
        out = []
        signal, age, s_mono = self._signal(rule, now)
        keep = self._keep(rule)
        lead = None
        for cfg, client in self._targets(rule):
            key = (rule.id, cfg.id)
            st = self.states.get(key)
            if st is None:
                st = self.states[key] = RuleState(rule)
            # a trim on a group moves the units together: the first decides
            st.leader = lead if rule.kind == 'trim' else None
            if lead is None:
                lead = st
            actual, a_age, a_stale = self._actual(rule, cfg)
            st.keep = keep
            st.gate = self._gate(rule, cfg)
            st.holds = lambda want, _c=cfg: self._holds(rule, _c, want)
            st.proves = lambda want, _c=cfg: self._proves(rule, _c, want)
            st.channel = lambda _c=cfg: self._channel_of(_c, rule.target.get('command'))
            # the reassert meets the channel's pace (ADR-0022 D1) — asked only
            # when the channel has one: no gate call, no channel state otherwise
            st.pace_reassert = bool(self._pace_of(cfg, rule.target.get('command'))) \
                or self._shares_timers(rule, cfg)
            self._learn_stop(rule, cfg, actual, a_age, a_stale)
            # read BEFORE the evaluation: any write landing after the referee
            # looked counts as foreign (ADR-0021 D1)
            seq = self._seq_of(cfg, rule.target.get('command'))
            if key in (self.__dict__.get('_inflight') or {}):
                # its write has not answered yet: no read-back taken so far
                # can show it (RULE-RB-1)
                st.readback_floor = mono_now
            waiting = st.pending
            d = st.evaluate(mono_now, signal, age, actual=actual, actual_age_s=a_age, actual_stale_s=a_stale,
                            sample_ts=s_mono, wall=now, inputs=(self.__dict__.get('_inputs') or {}).get(rule.id))
            if waiting and not st.pending and st.want and d.action not in ('run', 'reassert') \
                    and rule.mode == 'armed' and st.commanded == st.want:
                self._adopted(rule, cfg)
            self._act(rule, cfg, client, st, d, now, seq=seq)
            out.append({'rule': rule.id, 'device': cfg.id, **d.to_dict()})
        self._publish_state(rule)
        return out

    def _learn_stop(self, rule: RuleDef, cfg, actual, age: Optional[float], stale: Optional[float]) -> None:
        """The channel's on/off is what the writes left; a device that stopped by itself says so in its
        read-back (RP-1). Learnt from two readings, or from one that stood for ``reassert_s`` (what the
        rule itself writes on), all taken after the channel's last write. One that then reads on again
        has not stopped: the same proof takes it back."""
        from multibus.control.rules import _num
        ch = self._chan(cfg, rule.target.get('command'))
        if ch is None or not ch[2].on:
            return
        seen = self.__dict__.setdefault('_seen_stopped', {})
        key, now = (rule.id, cfg.id), self._mono()
        c = (self.__dict__.get('channels') or {}).get((cfg.id, ch[0]))
        back = c is not None and c.on is False and c.by_itself       # did it start again?
        floor = max((t for t in (c.last_write, c.on_since, c.off_since) if t is not None), default=None) if c is not None else None
        held = _num(actual)
        if c is None or not (c.on is True or back) or age is None or (stale is not None and age > stale) \
                or (floor is not None and now - age <= floor) or self._inflight_for(cfg.id) \
                or self._reads_stopped(rule, cfg, ch[2], held, now, floor) is back \
                or (back and (held is None or turns_on(
                    ch[2], {**(rule.target.get('_verify_params') or {}), rule.param: held}) is not True)):
            seen.pop(key, None)
            return
        if seen.get(key, (None,))[0] is not back:
            seen[key] = (back, now - age)
        first = seen[key][1]
        # (one stamp read on two ticks differs by the time between the clock reads, never by this much)
        again = now - age - first > 0.5
        if not again and not 0 < rule.timing.reassert_s <= now - first:
            return
        seen.pop(key, None)
        if c.found_running() if back else c.found_stopped(first):
            was, c.seq = c.seq, self._next_seq()
            for (_rid, dev), r in list((self.__dict__.get('_release_retry') or {}).items()):
                if dev == cfg.id and was is not None and r.get('seq') == was:
                    r['seq'] = c.seq                                 # nobody wrote: the retry still stands
            logger.info("%s of %s %s", ch[0], cfg.id, 'runs again' if back else
                        'stopped by itself: its next start waits and counts like any other')
            self._save_state()                                       # as for one this gateway asked for (CMD-CHAN-2)

    def _reads_stopped(self, rule: RuleDef, cfg, cdef, held: Optional[float], now: float,
                       floor: Optional[float]) -> bool:
        """What the unit holds is "off" for the command — by the value itself, or by a register that goes
        with it (the run word beside a frequency that is still there)."""
        if held is None:
            return False
        p, base = rule.param, rule.target.get('_verify_params') or {}
        if turns_on(cdef, {**base, p: held}) is False:
            return True
        safe = (rule.safe_params or {}).get(p)
        if safe is None or turns_on(cdef, {**base, p: safe}) is not False:
            return False
        for row in rule.target.get('_verify') or []:
            if row['read'] == rule.target.get('_readback'):
                continue
            got, age, _stale = self._read_back(cfg, row['read'])
            if got is None or age is None or (floor is not None and now - age <= floor):
                continue
            try:
                on, off = (float(evaluate(row['expect'], {**base, p: v})) for v in (held, safe))
                if on != off and abs(float(got) - off) <= max(float(row.get('tolerance') or 0), 1e-6):
                    return True
            except Exception:  # noqa: BLE001 — a text: not comparable
                continue
        return False

    def _adopted(self, rule: RuleDef, cfg) -> None:
        """The device already held what the rule wants: nothing is sent, and the channel is the rule's
        all the same — an outside dead-man on it ends, as it does when the rule writes (AUD-CMD-1)."""
        hook = self.__dict__.get('_took_channel')
        if hook is None:
            return
        try:
            hook(cfg, rule.target.get('command'))
        except Exception as e:  # noqa: BLE001 — never the rule's evaluation
            logger.warning("rule %s: leases of %s not ended: %s", rule.id, cfg.id, e)

    def _act(self, rule: RuleDef, cfg, client, st: RuleState, d: Decision, now: float,
             seq: Optional[int] = None) -> None:
        key = (rule.id, cfg.id)
        # an idle rule whose read-back stops (or starts) differing from its want
        # is recorded too: the card shows the last recorded decision, and a
        # "read-back 1 ≠ want 0, watching" taken just before a command settled
        # stayed there for up to an hour after the device obeyed
        # (RULE-REASON-STICKY-1)
        drifting = d.action == 'idle' and st.drift_since is not None
        drift_flip = d.action == 'idle' and drifting != self._last_drift.get(key, False)
        self._last_drift[key] = drifting
        notable = d.changed or d.action in ('run', 'reassert', 'shadow') \
            or d.action != self._last_action.get(key) or drift_flip
        self._last_action[key] = d.action
        # what it says NOW: an idle decision is mostly not recorded, and the state on MQTT kept
        # the reason of the last recorded one (RULE-ED-9)
        self.__dict__.setdefault('_idle_reason', {})[key] = d.reason if d.action == 'idle' else None
        rec = {'ts': round(now, 3), 'device': cfg.id, **{k: v for k, v in d.to_dict().items() if k != 'ts'},
               **self._drove(rule, cfg)}
        if d.action in ('run', 'reassert'):
            if not self._gates():
                rec['result'] = 'rejected'
                rec['reason'] += ' — writes are disabled (security.allow_writes)'
                st.note_result(False)
            elif refused := self._refused(rule, cfg, d.want):
                rec['result'] = 'rejected'
                rec['result_reason'] = f"{refused['why']} — nothing is sent"
                st.note_result(False)
                st.confirmed, st.pending = False, True      # looked at again at the rate limit
                st.refused(d.actual)
            elif self._inflight_for(cfg.id):
                # the last command to this device has not answered yet: this
                # one waits for it (in order, never piled up) — sent the first
                # tick the device is free. Nothing left: the send the decision
                # booked is taken back (its rate limit, start, urgency —
                # A1-03, ADR-0059), and its number with it
                st.unsend(st._last_undo)           # it works out `pending` (a reassert stays one)
                st.send_no -= 1
                rec['result'] = 'queued'
                rec['reason'] += ' — the last command to this device is still running'
                spell = (tuple(sorted((d.want or {}).items())), d.action)
                queued = self.__dict__.setdefault('_queued_spell', {})
                if queued.get(key) == spell and not d.changed:
                    notable = False                   # one record per queued spell (and one Influx row)
                    rec['_quiet'] = True
                queued[key] = spell
            else:
                self.__dict__.setdefault('_gen', {})
                gen = (self.__dict__.get('_tick_gens') or {}).get(rule.id, 0)
                # what the head of the bus asks again (ADR-0021 D1/D3), and the
                # send it would take back (D4). A reassert of an emergency want
                # is urgent at the head too (ADR-0022 D3): never held there —
                # `_sent_urgent` itself is left alone (it drives urgent_retries)
                urgent = st._sent_urgent or (d.action == 'reassert' and st.emergency_want())
                fut = self._writer(cfg.id).submit(self._run_command, cfg, client, rule.target['command'],
                                                  dict(d.want or {}), who=f"rule {rule.id}", ip='-', via=f"rule:{rule.id}",
                                                  still_wanted=lambda r=rule.id, g=gen: self._gen.get(r, 0) == g,
                                                  recheck=self._recheck_for(rule, cfg, d.want, urgent, seq))
                rec['result'] = 'sent'
                self.__dict__.setdefault('_inflight', {})[key] = (fut, rule, cfg, st, d, rec,
                                                                   st.send_no, st._last_undo)
                if st.failures == 0:
                    self.__dict__.setdefault('_sent_now', []).append(fut)
            if rec.get('result') == 'rejected':
                self._check_failures(rule, cfg, st, rec)
        elif d.action == 'sweep':
            last = self._last_sweep.get(cfg.id, 0.0)
            _m = self._mono()                  # interval: step-immune
            if _m - last >= SWEEP_MIN_INTERVAL_S:
                self._last_sweep[cfg.id] = _m
                try:
                    self._poll_now(cfg, client, rule.target.get('_readback_group') or '')
                except Exception:  # noqa: BLE001
                    pass
        if rec.get('result') != 'queued':
            (self.__dict__.get('_queued_spell') or {}).pop(key, None)
        if d.changed:
            self._event(rule, cfg, d)
        if d.changed and d.action not in ('run', 'reassert'):
            self._influx_event(rule, cfg, d, rec)
        elif d.action in ('run', 'reassert') and rec.get('result') != 'sent' and not rec.pop('_quiet', False):
            self._influx_event(rule, cfg, d, rec)     # a sent one is recorded with its result (_settle)
        if notable:
            self.decisions.setdefault(rule.id, deque(maxlen=200)).appendleft(rec)

    # ── commands off the rules thread ────────────────────────────────────────

    def wait_released(self, timeout: float = 30.0) -> bool:
        """Wait for the safe writes of disarmed / deleted rules (tests, and a
        clean stop that wants them out first). True when all are done."""
        pend = self.__dict__.get('_releasing') or []
        done, _ = _wait_futures(pend, timeout=timeout)
        self._releasing = [f for f in pend if f not in done]
        return not self._releasing

    def _writer(self, dev: str) -> ThreadPoolExecutor:
        """One writer per device: its commands stay in order, devices do not
        wait for one another, and the rules thread waits for none."""
        ws = self.__dict__.setdefault('_writers', {})
        w = ws.get(dev)
        if w is None:
            w = ws[dev] = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"rule-cmd-{dev}")
        return w

    def _inflight_for(self, dev: str) -> bool:
        return any(k[1] == dev and not v[0].done() for k, v in self.__dict__.get('_inflight', {}).items())

    def _settle(self) -> None:
        """Apply the answers of the commands that came back: the result in
        the decision log and InfluxDB, a failure counted (and alerted after
        three), a failed want sent again at the rate limit."""
        inflight = self.__dict__.get('_inflight', {})
        for key in [k for k, v in inflight.items() if v[0].done()]:
            item = inflight.pop(key)
            fut, rule, cfg, st, d, rec = item[:6]
            bound = item[6:]                      # (send_no, undo) of that send (ADR-0021 D4)
            if fut.cancelled():
                res = {'status': 'cancelled', 'reason': 'its rule left armed before it was sent — nothing written'}
            else:
                try:
                    _code, res = fut.result()
                except Exception as e:  # noqa: BLE001 — a crashed command is a failed one
                    res = {'status': 'error', 'reason': f"{type(e).__name__}: {e}"}
            if res.get('status') == 'cancelled':
                # neither a success nor a failure: the rule stopped driving
                # this target (§7); what it last "commanded" never landed
                dropped = res.get('dropped')
                rec['result'] = 'cancelled'
                rec['result_reason'] = f"{dropped}: {res.get('reason', '')}" if dropped else res.get('reason', '')
                if dropped:
                    rec['dropped'] = dropped
                # it never landed: if the rule drives again (re-armed within the
                # same tick, a reload that bound it back) its want is still to
                # send — never left to the reassert window. A rule that no
                # longer drives ignores both.
                send_no, undo = bound if (dropped and bound) else (None, None)
                if undo is not None and st.send_no == send_no:
                    # dropped at the head (ADR-0021 D4): that send is taken
                    # back by delta, while it is still the last one — what a
                    # later tick set since (an urgent want, a read-back that
                    # matched) stays (RC-3)
                    st.unsend(undo)
                    if dropped == 'expired' and not st.forced and st.want == d.want:
                        st.unask()                 # the force ended while its write waited
                else:
                    st.confirmed, st.commanded = False, None
                    # a newer send owns the state, which only needs sending again
                    st.pending = st.want is not None or bool(dropped and bound)
                self._influx_event(rule, cfg, d, rec)
                continue
            ok = res.get('status') == 'success'
            # whatever it did, it did by now: only a read-back taken after
            # its answer shows what the device holds (RULE-RB-1)
            _m = self._mono()
            st.readback_floor = _m if st.readback_floor is None else max(st.readback_floor, _m)
            rec['result'] = res.get('status')
            if res.get('reason'):
                rec['result_reason'] = res['reason']
            st.note_result(ok)
            # the answer confirms the want it carried — not a newer one the
            # rule decided meanwhile and has not sent yet (REL-BOOT)
            st.confirmed = ok and d.want == st.commanded
            if not ok:
                st.pending = True                 # try again at the rate limit
                if st.rearm_urgent():             # urgent_retries (opt-in): sooner, the same want
                    rec['retry'] = 'urgent'
                logger.warning("rule %s on %s: %s %s", rule.id, cfg.id, res.get('status'), res.get('reason', ''))
            self._check_failures(rule, cfg, st, rec)
            self._influx_event(rule, cfg, d, rec)

    def _check_failures(self, rule: RuleDef, cfg, st: RuleState, rec: Dict) -> None:
        key = (rule.id, cfg.id)
        if st.failures >= FAILURES_BEFORE_ALERT and not self._alerted.get(key):
            self._alerted[key] = True
            self._alert('error', f"rule:{rule.id}:{cfg.id}",
                        f"rule '{rule.label or rule.id}' cannot apply {rule.target['command']} on {cfg.id}: "
                        f"{st.failures} failures in a row ({rec.get('result_reason') or rec.get('result')})")
        elif st.failures == 0:
            if self._alerted.get(key):
                self._alarm_over(f"rule:{rule.id}:{cfg.id}", 'a command went through')
            self._alerted[key] = False

    def _wait_sent(self) -> None:
        """Give this tick's commands a moment: a device that answers is
        written — and its result known — within the tick, as before."""
        pending = [f for f in self.__dict__.pop('_sent_now', []) if not f.done()]
        if pending:
            _wait_futures(pending, timeout=COMMAND_WAIT_S)
        self._settle()

    # ── outward ──────────────────────────────────────────────────────────────

    def _event(self, rule: RuleDef, cfg, d: Decision) -> None:
        msg = f"{rule.label or rule.id} · {cfg.id}: {d.state} — {d.reason}"
        if self.event_log is not None:
            try:
                self.event_log.add('warn' if d.state == STALE else 'info', f"rule:{rule.id}", msg)
            except Exception:  # noqa: BLE001
                pass
        self._mqtt_pub(f"{MQTT_ROOT}/{rule.id}/event",
                       {'rule': rule.id, 'device': cfg.id, 'state': d.state, 'signal': d.signal,
                        'want': d.want, 'actual': d.actual, 'action': d.action, 'reason': d.reason,
                        'ts': round(d.ts, 3)}, retain=False)

    def _influx_event(self, rule: RuleDef, cfg, d: Decision, rec: Dict) -> None:
        """One ``rule_event`` point in the unit's bucket for every state/want
        change and every command the rule sends — the history the UI's OV
        panels and the alerts read (what Node-RED's ``ov_event`` used to be).
        Tags: device, rule, state, action, result. Fields: signal, want_value,
        actual, reason, result_reason, and what it drove: command, param, unit, signal_unit."""
        if self.influx is None or not getattr(cfg, 'influxdb_enabled', True):
            return
        try:
            from influxdb_client import Point, WritePrecision
            p = (Point('rule_event').tag('device', getattr(cfg, 'influxdb_device_tag', '') or cfg.id)
                 .tag('rule', rule.id).tag('state', str(d.state)).tag('action', str(d.action))
                 .tag('result', str(rec.get('result') or ''))
                 .field('reason', str(d.reason or '')[:200]))
            if isinstance(d.signal, (int, float)) and not isinstance(d.signal, bool):
                p = p.field('signal', float(d.signal))
            wv = (d.want or {}).get(rule.param) if isinstance(d.want, dict) else None
            if isinstance(wv, (int, float)) and not isinstance(wv, bool):
                p = p.field('want_value', float(wv))
            if isinstance(d.actual, (int, float)) and not isinstance(d.actual, bool):
                p = p.field('actual', float(d.actual))
            if rec.get('result_reason'):
                p = p.field('result_reason', str(rec['result_reason'])[:200])
            for k in ('command', 'param', 'unit', 'signal_unit'):
                if rec.get(k):
                    p = p.field(k, str(rec[k])[:80])
            p = p.time(int(d.ts * 1e9), WritePrecision.NS)
            self.influx.write_point(p, ts=d.ts, bucket=getattr(cfg, 'influxdb_bucket', None) or None)
        except Exception as e:  # noqa: BLE001 — history must never stall a decision
            logger.debug("rule %s: influx event not written: %s", rule.id, e)

    @property
    def started(self) -> bool:
        """The rules thread was started (the Klopot episode reconciler reads it, ADR-0053)."""
        return self.__dict__.get('_thread') is not None

    @property
    def last_tick_mono(self) -> Optional[float]:
        return self.__dict__.get('_last_tick_mono')

    def _alarm_over(self, key: str, why: str) -> None:
        """Said once and over now: only the alarm list hears it (ADR-0073)."""
        alarms = getattr(self.alert_mgr, 'alarms', None)
        if alarms is not None:
            alarms.over(key, why)

    def _alert(self, severity: str, key: str, message: str, **episode) -> None:
        """``episode``: the stall pair's Klopot episode kwargs (ADR-0053); other alerts keep
        the plain call."""
        if self.alert_mgr is not None:
            try:
                self.alert_mgr.fire(severity, key, 'rules', message, **episode)
            except Exception:  # noqa: BLE001
                pass
        if self.event_log is not None:
            try:
                self.event_log.add('error', 'rules', message)
            except Exception:  # noqa: BLE001
                pass

    def _severity(self, rule: RuleDef, state: str) -> int:
        if state == STALE:
            return 99
        if state in (NORMAL, 'false', 'off', 'holding', 'at min'):
            return 0
        if state in ('true', 'raising', 'lowering', 'at max', 'resting', 'forced'):
            return 1
        if rule.kind == 'schedule':
            return 0
        for i, s in enumerate(rule.steps):
            if s.label == state:
                return i + 1
        return 0

    def live(self, rid: str) -> Dict:
        """The rule's live picture: worst unit, per-unit detail."""
        rule = self.rules[rid]
        units = {}
        worst, worst_sev = NORMAL, -1
        signal = None
        cfgs = {c.id: c for c, _ in self._targets(rule)}
        wall = self._clock()
        for (r, dev), st in self.states.items():
            if r != rid:
                continue
            key = (rid, dev)
            snap = st.snapshot()
            signal = snap['signal']
            actual, a_age, _s = self._actual(rule, cfgs[dev]) if dev in cfgs else (None, None, None)
            left = lambda until: None if not until else round(max(0.0, until - wall), 1)  # noqa: E731
            units[dev] = {'state': st.state, 'want': st.want, 'commanded': st.commanded, 'since': st.since,
                          'actual': actual, 'actual_age_s': None if a_age is None else round(a_age, 1),
                          'clamp': snap['clamp'], 'paused_until': st.paused_until, 'failures': st.failures,
                          'pending': st.pending, 'last_action': self._last_action.get(key),
                          'ignored': st.ignored, 'guarded': st.guarded, **st.counters(),
                          'forced': dict(st.forced) if st.forced else None, 'yielding_to': st.yielding_to,
                          # counted here: the clock of who reads this is not the gateway's (R05)
                          'forced_left_s': left((st.forced or {}).get('until')), 'paused_left_s': left(st.paused_until),
                          'clamp_left_s': left((st.clamp or {}).get('expires_at')),
                          **({'kept_on': True} if st.kept_on else {}),
                          **({'refused': no} if dev in cfgs and (no := self._refused(rule, cfgs[dev], st.want)) else {})}
            sev = self._severity(rule, st.state)
            if sev > worst_sev:
                worst, worst_sev = st.state, sev
        last = next(iter(self.decisions.get(rid, [])), None)
        return {'state': worst if units else 'unbound', 'signal': signal, 'units': units,
                'force_id': self.hold_id(rid, 'force'), 'pause_id': self.hold_id(rid, 'pause'),
                'last': last, 'error': self.errors.get(rid) or self.tick_errors.get(rid), 'last_tick': self.last_tick}

    def hold_id(self, rid: str, kind: str) -> Optional[str]:
        """Which force (or pause) stands on the rule, on all its units: another value, another end or one more
        pause is another one. None when none stands. Worked out from what is kept, so a restart does not move it."""
        now, rows = self._clock(), []
        for (r, dev), st in list(self.states.items()):
            if r != rid:
                continue
            if kind == 'force' and st.forced and st.forced['until'] > now:
                rows.append([dev, st.forced['until'], st.forced['params']])
            elif kind == 'pause' and st.paused_until and st.paused_until > now:
                rows.append([dev, _pauses_of(st)])
        return hashlib.sha256(json.dumps(sorted(rows, key=lambda x: x[0]), sort_keys=True).encode()).hexdigest()[:16] if rows else None

    def _as_seen(self, rid: str, kind: str, seen: Optional[str]) -> None:
        """Under the lock: the force or the pause a person ends is the one they were shown (R01). ``seen`` None:
        not asked; '': they were shown none. One that is over already is nobody's any more."""
        now = None if seen is None else self.hold_id(rid, kind)
        if now is None or now == seen:
            return
        rows = []
        for (r, dev), st in self.states.items():
            if r == rid and kind == 'force' and st.forced:
                rows.append(f"{dev}: {', '.join(f'{k} {v:g}' for k, v in st.forced['params'].items())}, {st.forced['until'] - self._clock():.0f} s left")
            elif r == rid and kind == 'pause' and st.paused_until:
                rows.append(f"{dev}: {st.paused_until - self._clock():.0f} s left")
        raise HoldChanged(f"another {kind} stands now ({'; '.join(rows)}): nothing was ended", now=now)

    def _publish_state(self, rule: RuleDef) -> None:
        lv = self.live(rule.id)
        # not evaluated: what it last decided no longer holds, so neither the
        # rule nor its units keep a state or a want (consumers key alerts on it)
        idle = ('error' if rule.id in self.errors and str(self.errors[rule.id]).startswith('could not be loaded')
                else 'disabled' if not rule.enabled else ('error' if rule.id in self.errors else None))
        units = {d: {k: u.get(k) for k in ('state', 'want', 'clamp', 'paused_until', 'last_action', 'ignored',
                                           'guarded', 'run_today_min', 'run_total_h', 'starts_today', 'forced',
                                           'yielding_to')}
                 for d, u in lv['units'].items()}
        if idle:
            for u in units.values():
                u['state'], u['want'] = idle, None
        body = {'id': rule.id, 'label': rule.label or rule.id, 'mode': rule.mode, 'enabled': rule.enabled,
                'state': idle or lv['state'], 'signal': None if idle else lv['signal'],
                'units': units,
                'decision': (lv['last'] or {}).get('action'), 'reason': (lv['last'] or {}).get('reason'),
                'ts': round(self._clock(), 3)}
        said = {d: r for (rid, d), r in list((self.__dict__.get('_idle_reason') or {}).items())
                if rid == rule.id and d in units}    # not a unit the rule no longer has
        if said and not idle and all(said.values()):          # every unit idles: the reason of this moment
            body['decision'] = 'idle'
            body['reason'] = (next(iter(said.values())) if len(set(said.values())) == 1
                              else '; '.join(f'{d}: {r}' for d, r in said.items()))
        if lv.get('error'):
            body['error'] = lv['error']
        sig = json.dumps({k: v for k, v in body.items() if k != 'ts'}, sort_keys=True, default=str)
        # said once per connection: a broker may have come back without what it kept
        said = (getattr(getattr(self, 'mqtt', None), 'connects', 0), sig)
        if self._last_pub.get(rule.id) != said and self._mqtt_pub(f"{MQTT_ROOT}/{rule.id}/state", body, retain=True) is not False:
            self._last_pub[rule.id] = said            # not when it could not be said (MQTT-STATE-1)

    def _mqtt_pub(self, topic: str, body: Dict, retain: bool) -> bool:
        m = self.mqtt
        if not m or not getattr(m, 'connected', False):
            return False
        try:
            m.client.publish(topic, json.dumps(body, default=str), qos=1, retain=retain)
            return True
        except Exception:  # noqa: BLE001
            return False

    def _sync_mqtt(self) -> None:
        m = self.mqtt
        if not m or not hasattr(m, 'register_command'):
            return
        m.unregister_commands(MQTT_ROOT + '/')
        # a rule that a restore, or a file edited by hand, no longer has: its last state goes (MQTT-LEFT-1).
        # Not when the file could not be read: the rule may be there
        had = self.__dict__.get('_mqtt_rules') or set()
        if not (self.store.load_error or self.store.missing):
            gone = had - set(self.rules)
            for rid in gone:
                self._last_pub.pop(rid, None)         # the same rule back again is said again
                if gateway_role.is_active() and getattr(m, 'connected', False):
                    self._mqtt_pub(f"{MQTT_ROOT}/{rid}/state", {}, retain=True)
                elif hasattr(m, 'clear_topics'):      # it cannot be said now: taken off when it can (UPG-A13)
                    m.clear_topics({f"{MQTT_ROOT}/{rid}/state"})
            had = set()
        self._mqtt_rules = had | set(self.rules)
        for rid in self.rules:
            m.register_command(f"{MQTT_ROOT}/{rid}/set", lambda payload, r=rid: self._mqtt_set(r, payload))

    def _mqtt_set(self, rid: str, payload: str) -> None:
        """`enabled`, `clamp`, `override` over MQTT (with the broker gate);
        arming stays with the API and the UI."""
        try:
            body = json.loads(payload) if str(payload).strip() else {}
        except ValueError:
            return
        if not isinstance(body, dict):
            return
        # the same gate as the command faces: enabling, clamping or pausing a
        # rule from the broker is a control act, refused on an anonymous
        # broker session (3.80.2; the docs had claimed a gate that was not there)
        refused = self.mqtt_refused()
        if refused:
            logger.warning("rule %s: MQTT set ignored: %s", rid, refused)
            return
        who = str(body.get('source') or 'mqtt')
        if 'enabled' in body:
            # the broker may DISABLE a rule (a controller taking over) but
            # never enable one: enabling an armed rule is arming it, and
            # arming stays with the API and the UI (F-74, 3.83.0)
            en = body['enabled']
            if en is True:
                logger.warning("rule %s: enable over MQTT refused — arming stays with the API", rid)
            elif not (en is False or str(en).strip().lower() in ('false', '0', 'off', 'no')):
                # bool("false") is True: an unreadable value is neither a
                # disable nor an enable — say so, the controller is waiting
                logger.warning("rule %s: MQTT enabled must be true or false (got %r) — ignored", rid, en)
            else:
                errs = self.set_enabled(rid, False, who=who, via='mqtt')
                if errs:
                    # a controller taking over believes the rule stopped
                    logger.warning("rule %s: disable over MQTT refused — %s", rid, errs[0])
                    self._alert('warning', f'rule:{rid}:mqtt-disable',
                                f'rule {rid}: a disable over MQTT was refused — {errs[0]}')
        if 'clamp' in body:
            c = body['clamp']
            if c is None:
                self.clear_clamp(rid, who=who, via='mqtt')
            elif isinstance(c, dict) and c.get('max') is not None:
                errs = self.set_clamp(rid, c.get('max'), c.get('expires_s'), who=who, via='mqtt')
                if errs:
                    logger.warning("rule %s: clamp over MQTT rejected — %s", rid, errs[0])
        # a protection is capped or disabled from the broker, never paused or told what to ask for:
        # either would lift it while the card still says it is armed (ADR-0103)
        rule = self.rules.get(rid)
        safe = rule is not None and rule.prio() >= LAYERS['safety']
        f = body.get('force')
        if safe and (isinstance(f, dict) or body.get('override_s') not in (None, 0)):
            logger.warning("rule %s: a safety rule is not paused or forced over MQTT — ignored", rid)
            self._alert('warning', f'rule:{rid}:mqtt-safety', f'rule {rid}: a pause or a force over MQTT was refused — it is a safety rule')
            return
        if 'force' in body:
            errs = (self.force(rid, None, 0, who=who, via='mqtt') if f is None else
                    self.force(rid, f.get('params') if isinstance(f.get('params'), dict) else None,
                               f.get('seconds'), value=f.get('value'), who=who, via='mqtt')
                    if isinstance(f, dict) else ["force: {value, seconds} or null"])
            if errs:
                logger.warning("rule %s: force over MQTT rejected — %s", rid, errs[0])
        if body.get('override_s') is not None:
            errs = self.override(rid, body['override_s'], who=who, via='mqtt')
            if errs:
                logger.warning("rule %s: override over MQTT rejected — %s", rid, errs[0])

    # ── operations (API, UI, MQTT) ───────────────────────────────────────────

    def _audit(self, who: str, via: str, action: str, target: str, detail: Dict) -> None:
        if self.audit_log is None:
            return
        try:
            self.audit_log.append(user=who, ip='-', action=action, target=target, status='ok',
                                  detail={**detail, 'via': via})
        except Exception:  # noqa: BLE001
            pass

    def input_problems(self, raw: Optional[Dict]) -> List[Dict[str, str]]:
        """What the rule's formulas read that this gateway does not have:
        ``[{in, ref, problem, hint?}]`` (input_check). Said, never enforced on
        a rule that runs — a rule reading a device that went away stays stale
        and follows its on_stale. Called outside the lock: the names may come
        from disk, and the armed rules' tick must not wait for them."""
        out: List[Dict[str, str]] = []
        for key, refs in self._refs_by_input(raw):
            out += [{'in': key, **p} for p in input_check.problems(refs, self._fields_of)]
        return out

    @staticmethod
    def _refs_by_input(raw: Optional[Dict]) -> List[tuple]:
        """``[(input key, [device.field refs])]`` of a rule's formulas."""
        if not isinstance(raw, dict):
            return []
        out = []
        for key in _INPUT_KEYS:
            expr = str(raw.get(key) or '').strip()
            if expr:
                out.append((key, input_check.refs_of(expr)))
        return out

    def _view(self, rid: str, r: RuleDef) -> Dict:
        return {**r.to_dict(), 'safe_params': dict(r.safe_params or {}), 'live': self.live(rid),
                'raw': self.raw.get(rid)}

    def _annotate(self, d: Dict, armed: Optional[Dict] = None) -> Dict:
        """``inputs`` (what it reads that is missing) and ``reads`` (the
        device ids its formulas reference, as written, sorted — so a page can
        tie a rule to the device it depends on, ADR-0054); the formulas parsed
        once."""
        by_input = self._refs_by_input(d['raw'])
        d['inputs'] = [{'in': key, **p} for key, refs in by_input
                       for p in input_check.problems(refs, self._fields_of)]
        d['reads'] = sorted({ref.split('.', 1)[0] for _k, refs in by_input for ref in refs})
        return {**d, **self.drives(d, armed)}

    def drives(self, d: Dict, armed: Optional[Dict] = None) -> Dict:
        """What the rule ``d`` drives, so a page can name it (ADR-0087):
        ``asks`` — the command's own words for the value the rule asks for
        (label, unit, bounds) — and ``rivals`` — the other rules armed on a
        channel it drives, with the units they meet on. ``d`` may be a draft
        that is not stored. ``armed``: `_armed_on`, worked out once for a list."""
        command = (d.get('target') or {}).get('command')
        try:
            rule = self.rules.get(d.get('id')) if 'live' in d else None
            rule = rule or parse_rule_def(d)
            # a hand-edited file may hold anything: a command that is no name drives nothing
            cfgs = [c for c, _ in self._targets(rule)] if isinstance(command, str) else []
        except Exception:  # noqa: BLE001 — a target that does not bind drives nothing
            cfgs = []
        asks: Dict = {}
        rivals: Dict[str, Dict] = {}
        armed = self._armed_on() if armed is None else armed
        combine, own = 'priority', rule.prio() if cfgs else None
        for cfg in cfgs:
            cdef = next((c['def'] for c in self._commands_for(cfg) or [] if c['def'].name == command), None)
            if cdef is not None and not asks:
                p = cdef.params.get(rule.param) or cdef.value_param
                asks = {'command': cdef.label or cdef.name,
                        **({'param': p.name} if p is not None else {}),
                        **({k: v for k in ('label', 'unit', 'min', 'max', 'allowed')
                            if (v := getattr(p, k)) not in (None, '', [])} if p is not None else {})}
            ch = self._chan(cfg, command)
            if ch and ch[1].get('combine') in COMBINE:
                combine = ch[1]['combine']
            for rid, label, prio in armed.get((cfg.id, ch[0]), []) if ch else []:
                if rid != d.get('id'):
                    rivals.setdefault(rid, {'rule': rid, 'label': label, 'priority': prio, 'units': []})['units'].append(cfg.id)
        return {'asks': asks, 'rivals': sorted(rivals.values(), key=lambda x: (-x['priority'], x['rule'])),
                # with what it comes to a meeting there, and how that is settled
                **({'prio': own} if own is not None else {}), **({'combine': combine} if rivals else {})}

    def _armed_on(self) -> Dict[Tuple[str, str], List[Tuple[str, str, int]]]:
        """(device, channel) -> the armed, enabled rules without an error on it."""
        out: Dict[Tuple[str, str], List[Tuple[str, str, int]]] = {}
        for rid, rule in list(self.rules.items()):
            if rule.mode != 'armed' or not rule.enabled or rid in self.errors:
                continue
            if not isinstance(rule.target.get('command'), str):
                continue
            for cfg, _ in self._targets(rule):
                ch = self._chan(cfg, rule.target.get('command'))
                if ch is not None:
                    out.setdefault((cfg.id, ch[0]), []).append((rid, rule.label or rid, rule.prio()))
        return out

    def explain(self, rid: str) -> Dict:
        """How the rule reads right now (ADR-0088): ``formulas`` taken apart into
        their conditions, and ``values`` — every value they read, with its age."""
        rule = self.rules[rid]
        memos = self.__dict__.get('_expr_memo') or {}
        resolve = self._resolver_factory({})       # one for the whole answer: a value and what is made of it agree
        formulas = []
        for key in _INPUT_KEYS:
            expr = str(getattr(rule, key, '') or '')       # as the rule keeps it: its memory is under this text
            if expr.strip():
                memo = memos.get((rid, key, expr) if key == 'keep_on_while' else (rid, expr))
                one = rule_now.formula(key, expr, lambda: resolve, _wrap_resolver, memo)
                if one:
                    formulas.append(one)
        refs = list(dict.fromkeys(ref for f in formulas for p in f['parts'] for ref in p['refs']))
        return {'formulas': formulas, 'stale_after_s': rule.stale_after_s,
                'values': [rule_now.reading(ref, lambda: resolve, rule.stale_after_s) for ref in refs if '.' in ref]}

    def places(self, rid: str) -> List[Tuple[str, str, Optional[str]]]:
        """Where the rule's events are kept: ``[(unit, device tag, bucket)]``."""
        return [(c.id, getattr(c, 'influxdb_device_tag', '') or c.id, getattr(c, 'influxdb_bucket', None) or None)
                for c, _client in self._targets(self.rules[rid]) if getattr(c, 'influxdb_enabled', True)]

    def starts_over(self, rid: str, raw: Dict) -> bool:
        """Whether saving ``raw`` over the rule forgets what it had decided:
        between its two thresholds it then asks for nothing until one is crossed."""
        prev = self.rules.get(rid)
        return prev is not None and self._shape_changed(prev, parse_rule_def(raw))

    def list(self) -> List[Dict]:
        with self._lock:
            out = [self._view(rid, r) for rid, r in self.rules.items()]
            armed = self._armed_on()
        return [self._annotate(d, armed) for d in out]

    def get(self, rid: str) -> Optional[Dict]:
        with self._lock:
            r = self.rules.get(rid)
            d = None if r is None else self._view(rid, r)
        return None if d is None else self._annotate(d)

    def warnings(self, raw: Dict) -> List[str]:
        """What a save should be told but does not refuse (ADR-0059): a timed
        rule whose stale value starts its target, and two timed rules on one
        channel that cannot tell on from off."""
        try:
            rule = parse_rule_def(dict(raw))
        except Exception:  # noqa: BLE001 — validate() says what is wrong
            return []
        out: List[str] = self._trim_between(rule)
        t = rule.timing
        if not t.onoff():
            return out
        off = rule.off_value()
        if not isinstance(rule.on_stale, str) and off is not None and abs(float(rule.on_stale) - off) > 1e-9:
            out.append(f"on_stale: {float(rule.on_stale):g} turns the target on when the signal is lost — "
                       "the start waits for the on/off timers (minimum stop time, starts per hour, a rest)")
        if rule.mode != 'armed' or not rule.enabled:
            return out
        for c, _ in self._targets(rule):
            ch = self._chan(c, rule.target.get('command'))
            if ch is None or ch[2].on:
                continue
            for rid, o in list(self.rules.items()):
                if rid == rule.id or o.mode != 'armed' or not o.enabled or not o.timing.onoff():
                    continue
                if any(oc.id == c.id and (self._chan(oc, o.target.get('command')) or (None,))[0] == ch[0]
                       for oc, _ in self._targets(o)):
                    out.append(f"{rid} also drives {ch[0]} on {c.id} with on/off timers; the command does not "
                               "declare what `on` is, so the channel cannot tell on from off and their timers "
                               "do not see each other's writes")
        return out

    def _trim_between(self, rule: RuleDef) -> List[str]:
        """A trim moves through values; a command with a list takes only some of them."""
        targets = self._targets(rule) if rule.kind == 'trim' else []
        cdef = self._command_def(rule, targets[0][0]) if targets else None
        p = cdef.params.get(rule.param) if cdef is not None else None
        if p is None or not p.allowed:
            return []
        takes = [float(x) for x in p.allowed]
        n = int(min((rule.vmax - rule.vmin) / rule.step, 1000)) if rule.step else 0
        if rule.gain is None and all(any(abs(rule.vmin + i * rule.step - x) < 1e-6 for x in takes) for i in range(n + 1)) \
                and abs(rule.vmin + n * rule.step - rule.vmax) < 1e-6:
            return []
        return [f"step: the command takes only {_listed(takes)}; a value between them is refused and not sent"]

    def validate(self, raw: Dict, *, existing: Optional[str] = None) -> List[str]:
        errs = validate_rule_def(raw, validate_expr=_validate_expr)
        if errs:
            return errs
        rule = parse_rule_def(raw)
        inputs = self.input_problems(raw)          # before the lock (see input_problems)
        with self._lock:
            if existing is None and rule.id in self.rules:
                return [f"id: '{rule.id}' already exists"]
            if existing is not None and existing != rule.id:
                return ["id: cannot be changed"]
            e = self._bind(rule)
            if e:
                return [e]
            prev_raw = self.raw.get(existing) if existing is not None else None
            if existing is not None and existing in self.errors and existing in self.rules:
                # a rule that could not be loaded: its raw may not even parse,
                # and its stand-in (off, shadow) is what ran — a PUT repairs it
                try:
                    prev = parse_rule_def(prev_raw) if prev_raw is not None else None
                except Exception:  # noqa: BLE001
                    prev = self.rules[existing]
            else:
                prev = parse_rule_def(prev_raw) if prev_raw is not None else None
            changed = prev is None or self._shape_changed(prev, rule)
            # leaving armed in the same save as an edit (one PUT from the API)
            # is a disarm: never refused, or the rule would stay armed. The
            # release goes to the target it drove (upsert releases `prev`).
            leaving = (prev is not None and prev.mode == 'armed' and prev.enabled
                       and not (rule.mode == 'armed' and rule.enabled))
            if prev is not None and changed and prev.mode == 'armed' and prev.enabled and not leaving:
                # an armed rule's target is held: moving it would leave the old
                # target at its last value and restart every state
                for k, a, b in (('target', prev.target.get('device') or (prev.target.get('endpoint'), prev.target.get('group')),
                                 rule.target.get('device') or (rule.target.get('endpoint'), rule.target.get('group'))),
                                ('target.command', prev.target.get('command'), rule.target.get('command')),
                                ('kind', prev.kind, rule.kind)):
                    if a != b:
                        return [f"{k}: the rule is armed — put it in shadow before changing its {k.split('.')[-1]}"]
            # what it asks for must be something the command accepts — checked
            # when its content changes or it is armed, never on the way to
            # shadow or disabled (disarming is never refused)
            becoming_armed = rule.mode == 'armed' and rule.enabled and (
                prev is None or prev.mode != 'armed' or not prev.enabled)
            if (changed or becoming_armed) and not leaving:
                errs = self._want_errors(rule)
                if errs:
                    return errs
            tuning_changed = tuning_of(prev_raw) != tuning_of(raw)
            if (changed or tuning_changed or becoming_armed) and not leaving:
                errs = tuning_errors(raw)
                if errs:
                    return errs
            # a rule that drives its target cannot read a device that is not
            # here: it could only ever be stale. In shadow it is saved and the
            # reference is said (`inputs`) — a rule imported from another
            # installation is fixed after it arrives
            if (changed or becoming_armed) and rule.mode == 'armed' and rule.enabled:
                gone = [p for p in inputs if p['problem'] == 'no_device']
                if gone:
                    tail = '' if changed else ' — put it in shadow, fix the reference, then arm it'
                    return [f"{p['in']}: {input_check.text(p)}{tail}" for p in gone]
            # several armed rules may share a channel (phase 3) — the referee
            # decides by priority, or by the lowest / highest value; two at
            # the SAME priority on a priority channel could only fight
            if rule.mode != 'armed' or not rule.enabled:
                return []
            # a fast step on a paced channel is refused (ADR-0022, Q5) — on what
            # changes or arms (ADR-0006): a pace a template gains later is said
            # at load, never a reason to refuse a rule's unrelated edit
            if changed or becoming_armed:
                pc = self.pace_conflicts(rule)
                if pc:
                    return pc
            for c, _ in self._targets(rule):
                ch = self._chan(c, rule.target['command'])
                if ch is None:
                    continue
                combine = ch[1].get('combine', 'priority')
                for oid, other in self.rules.items():
                    if oid == rule.id or not other.enabled or other.mode != 'armed' or oid in self.errors:
                        continue
                    if not any(oc.id == c.id and (self._chan(oc, other.target.get('command')) or ('',))[0] == ch[0]
                               for oc, _ in self._targets(other)):
                        continue
                    if combine == 'priority' and other.prio() == rule.prio():
                        return [f"target: rule '{oid}' already drives {ch[0]} on {c.id} at priority {rule.prio()}; "
                                f"give one of them another layer or priority (the higher wins), or let the "
                                f"template's channel combine by min / max"]
        return []

    def _want_errors(self, rule: RuleDef) -> List[str]:
        """Every value the rule may ask for, as the command would receive it
        ({**params, **base}), checked by the command itself: a name it does
        not know, a text, a value out of its range is refused at save time
        instead of failing on every write once armed."""
        targets = self._targets(rule)
        if not targets:
            return []
        cname = rule.target.get('command')
        cm = next((c for c in self._commands_for(targets[0][0]) if c['def'].name == cname), None)
        if cm is None:
            return []
        p = rule.param
        bases: List[Tuple[str, Dict[str, Any]]] = []
        if rule.kind == 'steps':
            bases += [(f"steps[{i}]", {p: s.value}) for i, s in enumerate(rule.steps)]
            if rule.normal is not None:
                bases.append(('normal', dict(rule.normal)))
        elif rule.kind == 'condition':
            for name, x in (('then', rule.then), ('else', rule.otherwise)):
                if isinstance(x, dict):
                    bases.append((name, dict(x.get('params') or {})))
        elif rule.kind == 'schedule':
            for i, e in enumerate(rule.schedule):
                if isinstance(e.get('params'), dict):
                    bases.append((f"schedule[{i}]", dict(e['params'])))
                elif e.get('value') is not None:
                    bases.append((f"schedule[{i}]", {p: e['value']}))
        elif rule.kind == 'trim':
            for name, v in (('min', rule.vmin), ('max', rule.vmax), ('start', rule.start)):
                if v is not None:
                    bases.append((name, {p: v}))
        if rule.off is not None:
            bases.append(('off_value', {p: rule.off}))
        if isinstance(rule.on_stale, (int, float)) and not isinstance(rule.on_stale, bool):
            bases.append(('on_stale', {p: rule.on_stale}))
        errs = []
        for where, base in bases:
            try:
                normalize_params(cm['def'], {**rule.params, **base})
            except ValueError as e:
                errs.append(f"{where}: {e}")
        return errs

    def upsert(self, raw: Dict, *, who='?', via='api', base: Optional[Dict] = None) -> Tuple[List[str], Optional[Dict]]:
        """``base``: the definition ``raw`` was made from; refused when the rule
        is another by the time it is stored."""
        existing = str(raw.get('id', '') or '') if str(raw.get('id', '') or '') in self.rules else None
        errs = self.validate(raw, existing=existing)
        if errs:
            return errs, None
        rid = str(raw['id'])
        began = self._clock()
        with self._lock:
            if base is not None and self.raw.get(rid) != base:
                return ["the rule was changed meanwhile — look at it again"], None
            prev = self.rules.get(rid)
            if prev is not None and rid in self.raw and rid not in self.errors and \
                    same_definition(self.raw[rid], raw):
                # an unchanged save: nothing to store, no state to reset (a rule
                # in error is re-bound instead — its cause may be fixed now).
                # A key the runtime does not read (a description) is a change:
                # stored and audited, the state kept — _shape_changed decides
                # a reset, not this (ADR-0051)
                same = self._view(rid, prev)
            else:
                same = None
                ep = write_gate.epoch(self.store.path)
                try:
                    rows = self.store.rows_to_rewrite(holding=bool(self.rules))
                except RulesFileUnreadable as e:
                    return [f"rules.yaml cannot be read ({e}) — repair the file first; nothing was saved"], None
                # a restore running: refused before anything is released, and none can
                # begin until the file is written (A5-08b); a caller that is leaving
                # catches it and leaves in memory
                with write_gate.writing(self.store.path, ep):
                    # a rule that drove its target stops: release it once — a rule
                    # already disabled released when it was disabled, and may since
                    # have lost the channel to another rule it must not overwrite
                    if prev is not None and prev.mode == 'armed' and prev.enabled \
                            and (raw.get('mode') != 'armed' or not raw.get('enabled', True)):
                        self.__dict__.setdefault('released', {})[rid] = self._release(prev, f"{'shadow' if raw.get('mode') != 'armed' else 'disabled'} by {who}")
                    rules = [raw if str(r.get('id')) == rid else r for r in rows]
                    if prev is None:
                        rules.append(raw)
                    self.store.save(rules, since=ep)
                if prev is None or self._shape_changed(prev, parse_rule_def(raw)):
                    # a new shape starts from scratch — the debounce rebuilds it
                    for key in [k for k in self.states if k[0] == rid]:
                        self.states.pop(key)
                elif raw.get('mode') == 'armed' and raw.get('enabled', True) and \
                        (prev.mode != 'armed' or not prev.enabled):
                    # it starts driving now (armed from shadow, or enabled again):
                    # what it "sent" before was never on the wire, or was undone by
                    # the release — it asks for its current want now (unless the
                    # device holds it)
                    for key, st in self.states.items():
                        if key[0] == rid:
                            st.commanded, st.last_cmd_ts, st.pending = None, None, st.want is not None
                            if prev.kind == 'trim':
                                # a trim's want is a position reached step by
                                # step: armed, it starts again from what the
                                # device holds (read back), never from where the
                                # shadow wandered to
                                st.want, st.pending, st._trim = None, False, None
                                st._trim_dir, st._trim_count, st._trim_since = 0, 0, None
                self.load()
        if same is not None:
            same['inputs'] = self.input_problems(same['raw'])
            return [], same
        self.versions.signed(rid, who, via, began)
        self._audit(who, via, 'rule ' + ('updated' if prev else 'created'), rid, {'mode': raw.get('mode'), 'kind': raw.get('kind')})
        return [], self.get(rid)

    @staticmethod
    def _shape_changed(a: RuleDef, b: RuleDef) -> bool:
        da, db = a.to_dict(), b.to_dict()
        for k in ('mode', 'enabled', 'label') + TUNING_RULE_KEYS:
            da.pop(k, None); db.pop(k, None)
        # the opt-in tuning keys change how a want is sent, not what is
        # wanted: setting them keeps the live step (ADR-0012)
        for d in (da, db):
            for k in TUNING_TIMING_KEYS:
                (d.get('timing') or {}).pop(k, None)
            d.pop('keep_on_while', None)          # when a stop waits, not what is wanted (ADR-0086)
            (d.get('timing') or {}).pop('keep_on_max_s', None)
        return da != db

    def delete(self, rid: str, *, who='?', via='api') -> bool:
        with self._lock:
            rule = self.rules.get(rid)
            if rule is None:
                return False
            ep = write_gate.epoch(self.store.path)
            try:
                rows = self.store.rows_to_rewrite(holding=bool(self.rules))
            except RulesFileUnreadable as e:
                raise ValueError(f"rules.yaml cannot be read ({e}) — repair the file first; nothing was saved") from e
            with write_gate.writing(self.store.path, ep):     # a restore running: 409, nothing released
                if rule.mode == 'armed' and rule.enabled:
                    self.__dict__.setdefault('released', {})[rid] = self._release(rule, f"deleted by {who}")
                self.store.save([r for r in rows if str(r.get('id')) != rid], since=ep)
            for key in [k for k in self.states if k[0] == rid]:
                self.states.pop(key)
            self.decisions.pop(rid, None)
            self.rules.pop(rid, None)           # released above: the reload must not take it as vanished
            self.load()
            # what was saved for it (an operator clamp, a pause) goes now: a
            # rule recreated with the same id must not get it back (RL-LOAD-R7)
            self._save_state()
        self._audit(who, via, 'rule deleted', rid, {})
        return True

    def set_mode(self, rid: str, mode: str, *, who='?', via='api') -> List[str]:
        if mode not in ('shadow', 'armed'):
            return ["mode: shadow or armed"]
        with self._lock:
            raw = self.raw.get(rid)
            if raw is None:
                return ["no such rule"]
            if self.errors.get(rid) and mode == 'armed':
                return [f"cannot arm: {self.errors[rid]}"]
            if str(raw.get('mode', 'shadow')) == mode:
                return []                              # already so: nothing to do, nothing to audit
        errs = self._upsert_leaving({**raw, 'mode': mode}, mode == 'shadow', who=who, via=via, base=raw)
        if errs and mode == 'shadow':
            errs = self._leave_unchecked(rid, {'mode': 'shadow'}, errs[0], who=who)
        if not errs:
            self._audit(who, via, 'rule ' + ('armed' if mode == 'armed' else 'shadowed'), rid, {})
        return errs

    def set_enabled(self, rid: str, enabled: bool, *, who='?', via='api') -> List[str]:
        with self._lock:
            raw = self.raw.get(rid)
            if raw is None:
                return ["no such rule"]
            if bool(raw.get('enabled', True)) == bool(enabled):
                return []                              # already so: nothing to do, nothing to audit
        errs = self._upsert_leaving({**raw, 'enabled': bool(enabled)}, not enabled, who=who, via=via, base=raw)
        if errs and not enabled:
            errs = self._leave_unchecked(rid, {'enabled': False}, errs[0], who=who)
        if not errs:
            self._audit(who, via, 'rule ' + ('enabled' if enabled else 'disabled'), rid, {})
        return errs

    def _upsert_leaving(self, raw: Dict, leaving: bool, *, who: str, via: str, base: Optional[Dict] = None) -> List[str]:
        """upsert; a restore running refuses the save (409) — unless the rule is
        leaving (to shadow, disabled), which is never refused: the caller then
        leaves in memory through _leave_unchecked (A5-08b)."""
        try:
            errs, _ = self.upsert(raw, who=who, via=via, base=None if leaving else base)
        except ConfigSaveBlocked as e:
            if not leaving:
                raise
            return [str(e)]
        return errs

    def leave(self, rid: str, change: Dict[str, Any], why: str, *, who: str) -> List[str]:
        """To shadow or disabled whatever refuses the save (its checks, an unreadable
        rules.yaml, a restore running): for a route whose edit also leaves."""
        return self._leave_unchecked(rid, change, why, who=who)

    def _leave_unchecked(self, rid: str, change: Dict[str, Any], why: str, *, who: str) -> List[str]:
        """To shadow, or disabled, for a rule its own checks refuse (a device it
        reads or drives is gone, its command was disabled, a hand-edited
        rules.yaml): leaving is never refused — a rule that cannot be stopped
        holds its target at the last value it sent. The change is stored as
        it is, without the checks, and an armed rule releases its target with
        the safe values it last ran with."""
        with self._lock:
            raw = self.raw.get(rid)
            if raw is None:
                return ["no such rule"]
            prev = self.rules.get(rid)
            if prev is not None and prev.mode == 'armed' and prev.enabled:
                self.__dict__.setdefault('released', {})[rid] = self._release(
                    prev, f"{'shadow' if change.get('mode') == 'shadow' else 'disabled'} by {who}")
            new = {**raw, **change}
            try:
                ep = write_gate.epoch(self.store.path)
                rows = self.store.rows_to_rewrite(holding=bool(self.rules))
                self.store.save([new if str(r.get('id')) == rid else r for r in rows], since=ep)
            except (RulesFileUnreadable, ConfigSaveBlocked) as e:
                # leaving is never refused: the rule stops driving now, in
                # memory — the unreadable file is not written over, and says
                # what it says again once repaired; a restore running (A5-08b)
                # writes its own rules.yaml, which the reload after it follows
                import dataclasses
                if prev is not None:
                    left = dataclasses.replace(prev, **{k: v for k, v in change.items()
                                                       if k in ('mode', 'enabled')})
                    self.rules[rid] = left
                    for key, st in self.states.items():
                        if key[0] == rid:
                            st.rule = left          # the tick evaluates the states' rule
                self.raw[rid] = new
                self._cancel_queued(rid)
                if prev is not None:
                    self._publish_state(left)       # the card and MQTT say it now, not next tick
                how = 'put in shadow' if change.get('mode') == 'shadow' else 'disabled'
                if isinstance(e, ConfigSaveBlocked):
                    self._alert('error', 'rules:store',
                                f"rules.yaml was not written ({e}): rule '{rid}' was {how} in memory "
                                f"only — the restored rules.yaml decides once the restore ends")
                else:
                    self._alert('error', 'rules:store',
                                f"rules.yaml cannot be read ({e}): rule '{rid}' was {how} in memory "
                                f"only — repair the file, or the next reload follows what it says")
                return []
            began = self._clock()
            self.load()
        self.versions.signed(rid, who, 'api', began)
        logger.warning("rule %s: %s although its checks refuse it (%s)", rid,
                       'put in shadow' if change.get('mode') == 'shadow' else 'disabled', why)
        return []

    def set_clamp(self, rid: str, max_value: float, expires_s=None, *, who='?', via='api') -> List[str]:
        # a clamp is a setpoint ceiling: a finite, non-negative number, with a
        # finite expiry of at most a week (F-74, 3.83.0)
        try:
            max_value = float(max_value)
        except (TypeError, ValueError):
            return ["clamp max must be a number"]
        if not math.isfinite(max_value) or max_value < 0:
            return ["clamp max must be a finite, non-negative number"]
        if expires_s not in (None, 0, ''):
            try:
                expires_s = float(expires_s)
            except (TypeError, ValueError):
                return ["clamp expires_s must be a number"]
            if not math.isfinite(expires_s) or expires_s < 0 or expires_s > MAX_CLAMP_EXPIRES_S:
                return [f"clamp expires_s must be within 0..{int(MAX_CLAMP_EXPIRES_S)} seconds"]
        with self._lock:
            if rid not in self.rules:
                return ["no such rule"]
            err = self._clamp_error(self.rules[rid], max_value)
            if err:
                return [err]
            exp = (self._clock() + float(expires_s)) if expires_s else None
            for key, st in self.states.items():
                if key[0] == rid:
                    st.set_clamp(max_value, exp)
            self._save_state()
        self._audit(who, via, 'rule clamp', rid, {'max': max_value, 'expires_s': expires_s})
        return []

    def _clamp_error(self, rule: RuleDef, top: float) -> Optional[str]:
        """A ceiling is itself asked for when it cuts: it must be a value the command takes
        (RULE-PAGE-25, CLAMP-9). One above all of them never cuts. Nor may it exclude the value that
        stops the target: a rest would not be one (CLAMP-6)."""
        off = rule.must_go_out()
        if off is not None and top < off:
            return f"clamp max: {top:g} is under the rule's off value, {off:g}, which must always be able to go out"
        for cfg, _client in self._targets(rule):
            cdef = self._command_def(rule, cfg)
            p = cdef.params.get(rule.param) if cdef is not None else None
            if p is None:
                continue
            takes = [float(x) for x in p.allowed or []]
            if takes and top < max(takes) and top not in takes:
                return f"clamp max: {top:g} is not a value the command takes — it takes only {_listed(takes)}"
            if p.min is not None and top < float(p.min):
                return f"clamp max: {top:g} is below the lowest value the command takes, {float(p.min):g}"
            if not takes and (p.max is None or top < float(p.max)):
                try:
                    take_value(rule.param, p, top)
                except ValueError as e:
                    return f"clamp max: {e}"
        return None

    def clear_clamp(self, rid: str, *, who='?', via='api') -> List[str]:
        with self._lock:
            if rid not in self.rules:
                return ["no such rule"]
            for key, st in self.states.items():
                if key[0] == rid:
                    st.clear_clamp()
            self._save_state()
        self._audit(who, via, 'rule clamp cleared', rid, {})
        return []

    def lift_pauses(self, via: str, device: Optional[str] = None, unless: Callable[[], bool] = lambda: False) -> int:
        """End the pauses ``via`` (a run of a sequence or of a quick action) put on rules, on one device
        or on all, and only those: one an operator set meanwhile stays, and one that was there before
        comes back for the time it had left (AUD-SEQ-2). ``unless`` is asked under the rules lock: no
        pause of a run that began meanwhile is lifted."""
        n = 0
        with self._lock:
            if unless():
                return 0
            for (_rid, dev), st in self.states.items():
                kept = _kept_pauses(st.paused_before)
                rest = [p for p in kept if p[1] != via]
                if (device is not None and dev != device) or (st.paused_by != via and len(rest) == len(kept)):
                    continue
                n += 1
                held = [p for p in _pauses_of(st) if str(p[1] or '').startswith(HOLD_TAG)]
                if st.paused_by == via:
                    before, by = rest.pop(0) if rest else (None, None)
                    st.paused_until = before if before is not None and before > self._clock() else None
                    st.paused_by = by if st.paused_until is not None else None
                    rest = rest if st.paused_until is not None else []
                st.paused_before = _keep_pauses(rest)
                if any(p not in _pauses_of(st) for p in held):               # also one that ran out under this one
                    st.after_hold = True                                     # the rule asks again, as when its time ends
            if n:
                self._save_state()
        return n

    def _follow_clock(self) -> None:
        """A quick action's pause lasts as long as its lease, which counts on the monotonic clock: a
        step of the wall clock moves the pause's end with it (QA-L4). Other pauses end at an hour of
        the day a person was told, and stay."""
        offset = self._clock() - self._mono()
        step = offset - self.__dict__.get('_clock_offset', offset)
        self._clock_offset = offset
        if abs(step) < CLOCK_STEP_S:
            return
        with self._lock:
            moved = [st for st in self.states.values() if any(str(by or '').startswith(ACTION_TAGS) for _u, by in _pauses_of(st))]
            for st in moved:
                _put_pauses(st, [(u + step if u and str(by or '').startswith(ACTION_TAGS) else u, by) for u, by in _pauses_of(st)])
            if moved:
                self._save_state()

    def override(self, rid: str, seconds: float, *, who='?', via='api', device: Optional[str] = None,
                 seen: Optional[str] = None) -> List[str]:
        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            return ["override_s must be a number"]
        if seconds != seconds or seconds < 0 or seconds > MAX_OVERRIDE_S:
            return [f"override_s must be within 0..{int(MAX_OVERRIDE_S)} seconds"]
        with self._lock:
            if rid not in self.rules:
                return ["no such rule"]
            if not seconds:
                self._as_seen(rid, 'pause', seen)
            until = self._clock() + max(0.0, float(seconds))
            for key, st in self.states.items():
                if key[0] == rid and (device is None or key[1] == device):
                    if seconds > 0 and str(via).startswith(HOLD_TAG):
                        _put_pauses(st, [p for p in _pauses_of(st) if p[1] != via] + [(until, via)])
                    elif seconds > 0 and str(via).startswith(RUN_TAGS):
                        # a run's pause ends with the run: what was there before it is kept aside
                        kept = _kept_pauses(st.paused_before)
                        if st.paused_by != via:
                            kept = [(st.paused_until, st.paused_by)] + [p for p in kept if p[1] != via]
                            st.paused_before = _keep_pauses(kept)
                        margin = QUICK_MARGIN_S if str(via).startswith(QUICK_TAG) else 0.0
                        st.paused_until = max(until + margin, kept[0][0] or 0.0 if kept else 0.0)
                        st.paused_by = via
                    else:
                        st.after_hold = st.after_hold or any(str(by or '').startswith(HOLD_TAG) for _u, by in _pauses_of(st))
                        st.paused_until = until if seconds > 0 else None
                        st.paused_by = st.paused_before = None
            self._save_state()
        self._audit(who, via, 'rule override', rid, {'seconds': seconds, **({'device': device} if device else {})})
        return []

    def force(self, rid: str, params: Optional[Dict[str, Any]], seconds, *, value=None,
              who='?', via='api', seen: Optional[str] = None, ceiling: Any = _MISS) -> List[str]:
        """Ask for ``params`` (or ``value`` on the rule's parameter) for
        ``seconds``, whatever the signal says, then go back to deciding; 0
        ends a force now. The clamp still caps it and the on/off timers still
        hold a start. ``seen``: the force to end, by its ``force_id``; ``ceiling``: the one
        the person was shown (None: none). Another by now raises HoldChanged."""
        try:
            seconds = float(seconds or 0)
        except (TypeError, ValueError):
            return ["seconds: a number"]
        if not math.isfinite(seconds) or seconds < 0 or seconds > MAX_FORCE_S:
            return [f"seconds: 0..{int(MAX_FORCE_S)} (0 ends the force)"]
        with self._lock:
            rule = self.rules.get(rid)
            if rule is None:
                return ["no such rule"]
            if seconds > 0:
                if params is None:
                    try:
                        v = float(value)
                    except (TypeError, ValueError):
                        return ["value: a number (or params: {...})"]
                    if not math.isfinite(v):
                        return ["value: a finite number"]
                    params = {rule.param: v}
                bad = [k for k, v in params.items() if isinstance(v, bool) or not isinstance(v, (int, float))
                       or not math.isfinite(float(v))]
                if not params or bad:
                    return [f"params: numbers ({', '.join(bad) or 'empty'})"]
                # a value the command refuses would hold the rule's own decisions for as long and send nothing
                for cfg, _client in self._targets(rule):
                    cdef = next((c['def'] for c in self._commands_for(cfg) or [] if c['def'].name == rule.target.get('command')), None)
                    if cdef is not None:
                        try:
                            normalize_params(cdef, {**(rule.params or {}), **params})
                        except ValueError as e:
                            return [f"value: {e}"]
                tops = {st.ceiling(self._clock()) for (r, _d), st in self.states.items() if r == rid}
                if ceiling is not _MISS and tops and ceiling not in tops:
                    top, v = min((t for t in tops if t is not None), default=None), params.get(rule.param)
                    raise HoldChanged("the rule's ceiling changed meanwhile: nothing was forced", ceiling=top,
                                      effective=v if None in (top, v) else min(float(v), top))
            else:
                self._as_seen(rid, 'force', seen)
            until = (self._clock() + seconds) if seconds > 0 else None
            for key, st in self.states.items():
                if key[0] == rid:
                    st.force(params or {}, until)
            self._save_state()
        self._audit(who, via, 'rule force' if seconds else 'rule force ended', rid,
                    {'params': params, 'seconds': seconds})
        return []

    def owner_of(self, device_id: str, command: str, now: Optional[float] = None) -> Optional[str]:
        """The armed rule that drives this command on this device, if any
        (an overridden rule is not an owner while its pause lasts)."""
        now = self._clock() if now is None else now
        with self._lock:
            for rid, rule in self.rules.items():
                if not rule.enabled or rule.mode != 'armed' or rid in self.errors:
                    continue
                mine = next((c for c, _ in self._targets(rule) if c.id == device_id), None)
                if mine is None:
                    continue
                theirs, ours = self._chan(mine, command), self._chan(mine, rule.target.get('command'))
                if rule.target.get('command') != command and (theirs is None or ours is None or theirs[0] != ours[0]):
                    continue                          # another channel of this device
                st = self.states.get((rid, device_id))
                if st is not None and st.paused_until is not None and now < st.paused_until:
                    continue
                return rid
        return None

    def _cancel_queued(self, rid: str) -> None:
        """A rule that stops driving (disarmed, disabled, deleted) takes back
        the writes it has not put on the wire (OV-F4, design §7): one not yet
        started is cancelled; one waiting for the bus asks `still_wanted`
        once the bus is free and writes nothing. The release, if any, goes
        after them on the same writer."""
        gen = self.__dict__.setdefault('_gen', {})
        gen[rid] = gen.get(rid, 0) + 1
        for key, v in list(self.__dict__.get('_inflight', {}).items()):
            if key[0] == rid:
                v[0].cancel()
        qs = self.__dict__.get('_queued_spell') or {}
        for key in [k for k in qs if k[0] == rid]:
            del qs[key]                          # a rule that comes back records its first queue again

    def _release(self, rule: RuleDef, why: str) -> List[str]:
        """An armed rule stops driving its target: `on_disable: safe` runs the
        command's safe parameters on every unit it moved away from them.

        The writes go to each device's writer, in order with whatever that
        device was already sent, and the caller does not wait: on a slow
        device (a Fronius Datamanager answers in ~5 s) four units held the
        API request — and every other one, behind the rules lock — for ~20 s.
        Answers the units being released."""
        from multibus.control.rules import _num
        self._cancel_queued(rule.id)
        warns = self.__dict__.setdefault('release_warnings', {})
        whys = self.__dict__.setdefault('release_whys', {})      # the same, each with its code (core/why.py)
        warns.pop(rule.id, None)
        whys.pop(rule.id, None)
        command = rule.target.get('command')
        if rule.on_disable != 'safe':
            return []
        targets = self._targets(rule)
        if rule.id in self.errors and (not targets or not rule.safe_params):
            # a broken rule leaving armed: never a silent "nothing to release",
            # and never a promise of a write its target would refuse
            whys[rule.id] = [_reasons.reason('rel_no_target', command=command,
                                             device=rule.target.get('device') or rule.target.get('endpoint'))
                             if not targets else
                             _reasons.reason('rel_no_command', command=command, error=str(self.errors[rule.id]))]
            warns[rule.id] = str(whys[rule.id][0])
            logger.warning("rule %s release: %s", rule.id, warns[rule.id])
            if self.event_log is not None:
                self.event_log.add('warn', f"rule:{rule.id}", f"{rule.label or rule.id}: {warns[rule.id]} — {why}")
            # a controller taking over must hear it, not only the event log
            self._alert('warning', f'rule:{rule.id}:release', f'rule {rule.id} left armed: {warns[rule.id]}')
            return []
        if not rule.safe_params:
            return []
        out = []
        left = []
        overridden = []
        for cfg, client in targets:
            # another armed rule drives this channel now: it keeps it — the
            # safe values would write over what it holds (and it re-sends only
            # after its reassert window)
            ch = self._chan(cfg, rule.target.get('command'))
            holders = self._candidates(cfg.id, ch[0], exclude=rule.id) if ch is not None else []
            if holders:
                left.append(_reasons.reason('rel_left', device=cfg.id, rule=holders[0].rule))
                continue
            st = self.states.get((rule.id, cfg.id))
            # paused: another system was let to command this target. Only
            # what it really set is left alone — a fresh read-back, taken
            # after the rule's own last write, that differs from what the
            # rule sent. A pause with nobody writing leaves the rule's own
            # limit, and that is released like any other (R2-1)
            if st is not None and st.paused_until is not None and self._clock() < st.paused_until \
                    and self._set_by_another(rule, cfg, st):
                until = time.strftime('%H:%M', time.localtime(st.paused_until))
                overridden.append(_reasons.reason('rel_override', device=cfg.id, until=until))
                continue
            if self._at_safe(rule, cfg, st):
                continue
            params = dict(rule.params); params.update(rule.safe_params)
            held = _num((st.commanded or {}).get(rule.param)) if st is not None else None
            if held is None:
                held = self._held_now(rule, cfg, st)
            fut = self._writer(cfg.id).submit(self._release_one, rule, cfg, client, params, why, held=held)
            self.__dict__.setdefault('_releasing', []).append(fut)
            out.append(cfg.id)
        if left or overridden:
            whys[rule.id] = left + overridden
        if left:
            warns[rule.id] = '; '.join(left)
            logger.info("rule %s release: %s", rule.id, warns[rule.id])
            if self.event_log is not None:
                self.event_log.add('info', f"rule:{rule.id}", f"{rule.label or rule.id}: {warns[rule.id]} — {why}")
        if overridden:
            # not back to safe, and the rule no longer watches it: someone
            # must know, as when writes are off
            note = '; '.join(overridden)
            warns[rule.id] = '; '.join(filter(None, [warns.get(rule.id), note]))
            logger.warning("rule %s release: %s", rule.id, note)
            if self.event_log is not None:
                self.event_log.add('warn', f"rule:{rule.id}", f"{rule.label or rule.id}: {note} — {why}")
            self._alert('warning', f'rule:{rule.id}:release', f'rule {rule.id} left armed: {note}')
        if out and not self._gates():
            # writes off or a standby gateway: the release is tried and the
            # device refuses it like any write — said now, not only later in
            # the event log, so nobody believes the target went back to safe
            note = _reasons.reason('rel_writes_off', devices=', '.join(out), command=command)
            whys.setdefault(rule.id, []).append(note)
            warns[rule.id] = '; '.join(filter(None, [warns.get(rule.id), note]))
            logger.warning("rule %s release: %s", rule.id, note)
            if self.event_log is not None:
                self.event_log.add('warn', f"rule:{rule.id}", f"{rule.label or rule.id}: {note} — {why}")
            self._alert('warning', f'rule:{rule.id}:release', f'rule {rule.id} left armed: {note}')
        return out

    def _at_safe(self, rule: RuleDef, cfg, st: Optional[RuleState]) -> bool:
        """True when a unit needs no release (REL-BOOT). What the device reads
        back decides first: a fresh read-back at its safe value needs nothing,
        any other value is released. Without a fresh read-back, only a
        CONFIRMED last send of the safe value counts — a restart forgets what
        was sent, a write can fail, a shadow want never left — so an unknown
        unit is released, to be sure."""
        from multibus.control.rules import _num
        p = rule.param
        safe = _num(rule.safe_params.get(p))
        if safe is None:
            return False
        # a write still on its way (or queued, or sent and not verified) can
        # land after any read-back: the safe values go after it, on the same
        # writer, so the device ends where the release says
        if self._inflight_for(cfg.id) or (st is not None and st.pending):
            return False
        held = self._held_now(rule, cfg, st)
        if held is not None:
            return abs(held - safe) <= rule.tolerance
        if st is None or st.commanded is None or not st.confirmed:
            return False
        sent = _num(st.commanded.get(p))
        return sent is not None and abs(sent - safe) <= rule.tolerance

    def _held_now(self, rule: RuleDef, cfg, st: Optional[RuleState]) -> Optional[float]:
        """What the unit holds, as a release may trust it: a read-back at
        most RELEASE_READBACK_MAX_AGE_S old, taken after the rule's last write
        to it — else None."""
        from multibus.control.rules import _num
        actual, age, _stale = self._actual(rule, cfg)
        if actual is None or age is None or age > RELEASE_READBACK_MAX_AGE_S:
            return None
        if st is not None and st.last_cmd_ts is not None and self._mono() - age <= st.last_cmd_ts:
            return None
        return _num(actual)

    def _set_by_another(self, rule: RuleDef, cfg, st: RuleState) -> bool:
        """During a pause: the unit holds something other than what the rule
        sent, read after the rule's last write — another source set it."""
        from multibus.control.rules import _num
        if self._inflight_for(cfg.id) or st.pending or not st.commanded:
            return False
        held, sent = self._held_now(rule, cfg, st), _num(st.commanded.get(rule.param))
        return held is not None and sent is not None and abs(held - sent) > rule.tolerance

    def _retry_releases(self) -> None:
        """Send the safe values again where they were not taken — unless a rule drives the channel by
        now, or anything else wrote it since."""
        from multibus.control.rules import _num
        retries = self.__dict__.get('_release_retry') or {}
        now = self._mono()
        if retries and not gateway_role.wire_allowed():
            # the devices are the partner's now: what it set is never written over later
            for key in list(retries):
                retries.pop(key, None)
                self._alarm_over(f'rule:{key[0]}:release:{key[1]}', 'this gateway is the standby')
            self._save_state()
            return
        for key, r in list(retries.items()):
            if r['due'] is None:                             # found at the start: the rules look first
                r['due'] = now + RELEASE_RETRY_S
            if now < r['due'] or self._inflight_for(key[1]) or not self._gates():
                continue
            rule, dev = r['rule'], key[1]
            _i, cfg, client = self._find_device(dev)
            over, lost = self._release_over(rule, cfg, r['seq']), False
            if not over and client is not None and r.get('unproven'):
                held = self._held_now(rule, cfg, None)
                if held is None:                             # not read since the start: asked, never assumed
                    r['due'] = now + RELEASE_RETRY_S
                    try:
                        self._poll_now(cfg, client, rule.target.get('_readback_group') or '')
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                if abs(held - r['held']) > rule.tolerance:
                    over = f'holds {held:g}, not the {r["held"]:g} the rule had set'
                    safe = _num(r['params'].get(rule.param))
                    lost = safe is None or abs(held - safe) > rule.tolerance      # not safe either: said
                r['unproven'] = False
            if over:
                retries.pop(key, None)
                self._save_state()
                self._alarm_over(f'rule:{rule.id}:release:{dev}', over)
                if lost:
                    self._alert('warning', f'rule:{rule.id}:release',
                                f'rule {rule.id} left armed before the restart: {dev} {over}; nothing was written')
                continue
            if client is None:
                continue
            r['due'] = now + 10 * RELEASE_RETRY_S            # until this one answers and sets its own
            fut = self._writer(dev).submit(self._release_one, rule, cfg, client, r['params'], r['why'], r['seq'],
                                           held=r.get('held'))
            self.__dict__.setdefault('_releasing', []).append(fut)

    def _release_over(self, rule: RuleDef, cfg, seq: Optional[int]) -> str:
        """Why a release that failed is not to be sent again, or ''."""
        if cfg is None:
            return 'the device is gone'
        command = rule.target.get('command')
        ch = self._chan(cfg, command)
        live = self.rules.get(rule.id)
        if live is not None and live.enabled and live.mode == 'armed' and live.id not in self.errors \
                and any(c.id == cfg.id for c, _ in self._targets(live)):
            # armed on another unit or another channel, or broken, it does not drive this one
            its = self._chan(cfg, live.target.get('command'))
            if ch is not None and its is not None and its[0] == ch[0]:
                return 'the rule is armed again'
        if ch is not None and self._candidates(cfg.id, ch[0]):
            return 'another rule drives it'
        return 'something else wrote it since' if self._seq_of(cfg, command) != seq else ''

    _FIRST = object()

    def _release_one(self, rule: RuleDef, cfg, client, params: Dict[str, Any], why: str, seq: Any = _FIRST,
                     held: Optional[float] = None) -> None:
        """One unit back to its safe values — on the device's writer. ``seq``: this is a retry, of a
        release that left the channel at that write; asked again with the bus in hand. ``held``: what the
        rule had set, for a retry after a restart."""
        outcome, reason, res, code = 'released to safe', '', None, 0
        kw = {}
        if seq is not self._FIRST:
            def recheck():
                over = self._release_over(rule, cfg, seq)
                return ('replaced', over) if over else None
            kw['recheck'] = recheck
        try:
            code, res = self._run_command(cfg, client, rule.target['command'], params,
                                          who=f"rule {rule.id}", ip='-', via=f"rule:{rule.id}:release", **kw)
            if (res or {}).get('status') not in ('success', 'mismatch'):
                # the verdict is the truth, not the attempt (F-10, 3.83.0)
                outcome, reason = 'release to safe FAILED', str((res or {}).get('reason') or (res or {}).get('status'))
        except Exception as e:  # noqa: BLE001
            outcome, reason = 'release to safe FAILED', str(e)
        retries = self.__dict__.setdefault('_release_retry', {})
        rkey, akey = (rule.id, cfg.id), f'rule:{rule.id}:release:{cfg.id}'
        if (res or {}).get('dropped') == 'replaced':
            retries.pop(rkey, None)
            self._save_state()
            self._alarm_over(akey, reason)
            return
        # what this gateway refuses (writes off, the lock, no such command, bad parameters) no retry
        # changes; what the DEVICE did not take — silent, a guard, an MQTT source gone quiet — it may
        ours = (res or {}).get('status') in ('cancelled', 'superseded') or code in (403, 404, 503) \
            or (code == 422 and 'command' not in (res or {}))
        if reason and not ours:
            # the unit still holds what the rule set, and no rule watches it now: tried again until it
            # answers, like an expired lease (AUD-RULE-5)
            first = rkey not in retries
            retries[rkey] = {'rule': rule, 'params': dict(params), 'why': why, 'due': self._mono() + RELEASE_RETRY_S,
                             'seq': self._seq_of(cfg, rule.target.get('command')), 'held': held}
            if not first:
                logger.debug("rule %s release on %s still failing: %s", rule.id, cfg.id, reason)
                return
            self._save_state()                                # a restart does not forget it (AUD5-R11)
            self._alert('error', akey, f"rule {rule.id} left armed and {cfg.id} did not take the safe values "
                                       f"({reason}) — tried again every {RELEASE_RETRY_S} s")
        elif reason:
            if retries.pop(rkey, None) is not None:
                self._save_state()
            self._alert('error', akey, f"rule {rule.id} left armed and {cfg.id} was not put back to safe ({reason})")
        elif retries.pop(rkey, None) is not None:
            self._save_state()
            self._alarm_over(akey, 'the safe values were taken')
        if reason:
            logger.warning("rule %s release on %s: %s", rule.id, cfg.id, reason)
        if self.event_log is not None:
            self.event_log.add('info' if not reason else 'warn', f"rule:{rule.id}",
                               f"{rule.label or rule.id} · {cfg.id}: {outcome} — {why}"
                               + (f" ({reason})" if reason else ''))

    def evaluate_now(self, raw: Dict) -> Dict:
        """What the rule would see and want right now, with no state kept —
        the editor's live preview."""
        errs = validate_rule_def(raw, validate_expr=_validate_expr)
        if errs:
            return {'errors': errs}
        rule = parse_rule_def(raw)
        e = self._bind(rule)
        if e:
            return {'errors': [e]}
        now = self._clock()
        signal, age, _s_mono = self._signal(rule, now)
        out = {'signal': signal, 'signal_age_s': None if age is None else round(age, 1),
               'stale': signal is None or age is None or age > rule.stale_after_s, 'units': {}}
        probe = RuleState(rule)
        live = next((st for (rid, _d), st in self.states.items() if rid == rule.id), None)
        if signal is not None and rule.kind == 'trim':
            v = float(signal)
            sv = rule.signal_valid
            if (sv.get('min') is not None and v < float(sv['min'])) or (sv.get('max') is not None and v > float(sv['max'])):
                out['invalid'] = True
                state, base = 'invalid', None
            else:
                if live is not None:
                    probe._trim = live._trim
                first = self._targets(rule)[:1]
                a = self._actual(rule, first[0][0]) if first else (None, None, None)
                state, base = probe.preview_trim(v, probe._fresh(*a))
        elif signal is not None and rule.kind == 'schedule':
            probe._wall = now
            state, base = probe._schedule_desired(signal)
        elif signal is not None and rule.kind == 'steps':
            v = float(signal)
            sv = rule.signal_valid
            if (sv.get('min') is not None and v < float(sv['min'])) or (sv.get('max') is not None and v > float(sv['max'])):
                out['invalid'] = True
                state, base = 'invalid', None
            else:
                # in the dead band the answer depends on where the rule is:
                # the live state when it runs, else what the first unit holds
                if live is not None:
                    probe.state, probe._base, probe.want = live.state, live._base, live.want
                first = self._targets(rule)[:1]
                a = self._actual(rule, first[0][0]) if first else (None, None, None)
                state, base, _fast = probe._desired(v, a[0])
        elif signal is not None:
            # the live state's latch, so the preview answers what the rule would do now
            if live is not None:
                probe.state = live.state
            truth = probe._truth(signal)
            if truth is None:
                state, base = 'dead band — waiting for a threshold', None
            else:
                state = 'true' if truth else 'false'
                oc = rule.then if truth else rule.otherwise
                base = dict((oc or {}).get('params') or {}) if oc is not None else None
        else:
            state, base = 'stale', None
        out['state'] = state
        out['want'] = probe._want_for(base) if base is not None else None
        for cfg, _client in self._targets(rule):
            actual, a_age, _s = self._actual(rule, cfg)
            out['units'][cfg.id] = {'actual': actual, 'actual_age_s': None if a_age is None else round(a_age, 1)}
        out['inputs'] = self.input_problems(raw)
        return out
