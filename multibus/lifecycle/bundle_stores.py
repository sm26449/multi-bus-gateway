# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Every file the gateway keeps in its configuration directory, and which copies hold it
(ADR-0077). A new store is named here or ``tests/config/test_bundle_stores.py`` fails.

The copies are four: the backup a person downloads (export), its import, the restore points
(snapshots) and what a standby takes from its partner (a snapshot, plus the OPC UA certificate
when both serve one address).

An import adds rules and sequences to those that are here, and arms nothing:

* a rule arrives in shadow, whatever it was in the backup;
* a rule that is armed here is not replaced;
* a sequence that is here with other steps is not replaced: it has no shadow, so it could be run at once;
* a rule or a sequence that a save would refuse is left out and named;
* a quick action that is here with another definition is not replaced, for the same reason; none is run;
* the grid operator's inputs are taken only when none are set up here: armed rules may follow them;
* what the backup does not hold stays as it is. A backup of an older version holds none, and says so.
"""
from __future__ import annotations

import json
import zipfile
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional

import yaml

BACKUP_VERSION = 2               # 2: the rules, the sequences and the MQTT finder's own rules
# Not under their own names: a version before 2 would write them over the live files, an armed
# rule included. It skips a name it does not know (as in ADR-0065).
RULES, SEQUENCES, QUICK, DRM = 'control/rules.yaml', 'control/sequences.yaml', 'control/quick_actions.yaml', 'control/drm.yaml'
_ROOT_NAME = {RULES: 'rules.yaml', SEQUENCES: 'sequences.yaml', QUICK: 'quick_actions.yaml', DRM: 'drm.yaml'}
CONTROL_NAMES = (*_ROOT_NAME, *_ROOT_NAME.values())


class Store(NamedTuple):
    pattern: str                 # under the configuration directory; * stays within one name
    export: str                  # 'yes' | 'secrets' (only in a backup with secrets) | 'no'
    snapshot: bool
    what: str                    # what it holds; for one left out of the export, why


STORES = (
    # what a person configures
    Store('config.yaml', 'yes', True, "devices, installations, bridges, outputs, security, alerts, Virtual BMS"),
    Store('selected_registers.json', 'yes', True, "the primary device's measurements"),
    Store('devices/*/selected_registers.json', 'yes', True, "each device's measurements"),
    Store('devices/*/sources/*/selected_registers.json', 'yes', True, "each source's measurements"),
    Store('device_templates/*', 'yes', True, "your device templates"),
    Store('templates/*', 'yes', True, "virtual meter templates"),
    Store('virtual_meters.yaml', 'yes', True, "virtual meters"),
    Store('rules.yaml', 'yes', True, "rules"),
    Store('sequences.yaml', 'yes', True, "sequences"),
    Store('quick_actions.yaml', 'yes', True, "quick actions"),
    Store('drm.yaml', 'yes', True, "what the grid operator's inputs mean"),
    Store('calculated_templates.json', 'yes', True, "saved formulas"),
    Store('canonical_fields_user.json', 'yes', True, "your standard names"),
    Store('attributes.yaml', 'yes', True, "facts about the equipment and the site"),
    Store('mqtt_discovery.json', 'yes', True, "what the MQTT finder looks for and ignores"),
    Store('passkeys.json', 'secrets', True, "the passkeys: they open this gateway"),
    # left out on purpose: a person has to know
    Store('service_tokens.json', 'no', False, "the tokens of other programs: they open this gateway; make new ones"),
    Store('certs/*', 'no', False, "the certificate of this machine; made again at the first start"),
    Store('opcua/*', 'no', False, "the OPC UA certificate of this machine; made again, clients must trust the new one"),
    Store('devices/*/device.json', 'no', True, "what a deleted device keeps for its restore"),
    Store('role.json', 'no', False, "whether this machine is the active one of a pair"),
    Store('audit.jsonl*', 'no', False, "who did what: a history of this machine"),
    Store('audit-machine.jsonl*', 'no', False, "what programs did: a history of this machine"),
    Store('events.jsonl', 'no', False, "the event log: a history of this machine"),
    Store('alarms.json', 'no', False, "the alarm list: a history of this machine"),
    Store('snapshots/*', 'no', False, "the restore points themselves"),
    # what the gateway remembers while it works: worthless or wrong on another machine
    Store('sessions.json', 'no', False, "who is logged in"),
    Store('write_leases.json', 'no', False, "running write leases"),
    Store('rules_state.json', 'no', False, "where each rule is now"),
    Store('rules_state.bak.json', 'no', False, "its second copy, read when the first is damaged"),
    Store('rule_versions.json', 'no', False, "what each rule was before: a history of this machine"),
    Store('sequences_running.json', 'no', False, "the sequence that runs now"),
    Store('quick_presses.json', 'no', False, "the last presses of the quick actions, so that one sent again is not run again"),
    Store('drm_state.json', 'no', False, "the grid operator's last order and the log of them: a history of this machine"),
    Store('drm_state.bak.json', 'no', False, "its second copy, read when the first is damaged"),
    Store('updates.json', 'no', False, "the newest versions known, and which one is not to be said again"),
    Store('influx_buffer.jsonl', 'no', False, "measurements waiting for the database"),
    Store('mqtt_clears_owed.json', 'no', False, "topics still to clear on the broker"),
    Store('day_counters.json', 'no', False, "since when each day counter is read from where it is now"),
    Store('ha_discovery_cleared.json', 'no', False, "Home Assistant entities already taken back"),
    Store('endpoint_topics.json', 'no', False, "topics the installations used"),
    Store('alertd_episodes.json', 'no', False, "alerts that are open now"),
    Store('vbms_admission.json', 'no', False, "battery packs admitted now"),
    Store('vbms_retained.json', 'no', False, "Virtual BMS topics on the broker"),
    Store('pq_state_*.json', 'no', False, "the last power quality event read"),
    Store('backfill_state.json', 'no', False, "how far a repair of the history went"),
    Store('config_mirror.json', 'no', False, "the last configuration taken from the partner"),
    Store('.lock-writes-pending', 'no', False, "a restore that still has to lock the writes"),
    Store('.restore-journal', 'no', False, "a restore that was cut short"),
    Store('base.yaml', 'no', False, "a mirror of config.yaml"),
    Store('config.d/*', 'no', False, "a mirror of config.yaml"),
)
# beside any of them: the last good copy, a broken one set aside, a write in progress
COMPANIONS = ('.good', '.bad', '.tmp', '.bundle-tmp', '.before-lkg', '.new', '.lock')


def store_of(name: str) -> Optional[Store]:
    """The store a file under the configuration directory belongs to, or None."""
    for s in STORES:
        if name.count('/') == s.pattern.count('/') and fnmatchcase(name, s.pattern):
            return s
    for c in COMPANIONS:
        if name.endswith(c):
            return store_of(name[:-len(c)])
    return None


def not_included(secrets: bool) -> List[Dict[str, str]]:
    """What the export leaves out, for its manifest."""
    return [{'file': s.pattern, 'why': s.what} for s in STORES
            if s.export == 'no' or (s.export == 'secrets' and not secrets)]


def _definition(rule: Dict) -> Dict:
    return {k: v for k, v in rule.items() if k not in ('mode', 'enabled')}


# ── the export ───────────────────────────────────────────────────────────────

def write_control(z: zipfile.ZipFile, cfg_dir: Path) -> Dict[str, Any]:
    """The rules, every one in shadow, and the sequences. Always written, also when there are
    none: that is how a backup says that it knows of them. Returns what the manifest adds."""
    from multibus.control.drm import DrmStore
    from multibus.control.quick_actions import QuickActionStore
    from multibus.control.rules_runtime import RuleStore
    from multibus.control.sequences import SequenceStore
    said: Dict[str, Any] = {'armed_rules': [], 'unreadable': []}
    store = RuleStore(Path(cfg_dir) / 'rules.yaml')
    rows = store.load()
    if store.load_error:
        said['unreadable'].append('rules.yaml')
    else:
        said['armed_rules'] = [str(r.get('id')) for r in rows if r.get('mode') == 'armed']
        z.writestr(RULES, _dump('rules', [{**r, 'mode': 'shadow'} for r in rows]))
    seqs = SequenceStore(Path(cfg_dir) / 'sequences.yaml')
    rows = seqs.load()
    if seqs.load_error:
        said['unreadable'].append('sequences.yaml')
    else:
        z.writestr(SEQUENCES, _dump('sequences', rows))
    quick = QuickActionStore(Path(cfg_dir) / 'quick_actions.yaml')
    rows = quick.load()
    if quick.load_error:
        said['unreadable'].append('quick_actions.yaml')
    else:
        z.writestr(QUICK, _dump('quick_actions', rows))
    drm = DrmStore(Path(cfg_dir) / 'drm.yaml')
    doc = drm.load()
    if drm.load_error:
        said['unreadable'].append('drm.yaml')
    else:
        z.writestr(DRM, yaml.safe_dump({'drm': doc}, sort_keys=False, allow_unicode=True))
    return said


def _dump(key: str, rows: List[Any]) -> str:
    return yaml.safe_dump({key: rows}, sort_keys=False, allow_unicode=True)


# ── the import ───────────────────────────────────────────────────────────────

def member(zf: zipfile.ZipFile, name: str) -> Optional[str]:
    """The name a bundle holds ``name`` (RULES, SEQUENCES) under: its own, or that of a restore
    point somebody downloaded. None: it does not hold it."""
    names = zf.namelist()
    return next((n for n in (name, _ROOT_NAME[name]) if n in names), None)


def _rows(zf: zipfile.ZipFile, name: str, key: str) -> Optional[List[Any]]:
    n = member(zf, name)
    if n is None:
        return None
    try:
        doc = yaml.safe_load(zf.read(n)) or {}
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ValueError(f"{n}: not valid YAML ({e})") from e
    rows = doc.get(key) if isinstance(doc, dict) else doc
    if rows is not None and not isinstance(rows, list):
        raise ValueError(f"{n}: {key} must be a list")
    return list(rows or [])


def _expr_error(expr: str) -> Optional[str]:
    """The check a save makes. The devices of the backup may not be here yet, so a hyphenated
    name before a dot may also be one of them (`battery-bank.soc`)."""
    from multibus.control.rules_runtime import _validate_expr
    from multibus.core import expressions
    err = _validate_expr(expr)
    if err is None:
        return None
    ok, _e, refs = expressions.validate_expression(expr, check_places=False,
                                                   assume_ids=expressions.ids_in(expr))
    return None if ok and all('.' in r for r in refs) else err


def _rule_errors(raw: Any) -> List[str]:
    from multibus.control.rules import validate_rule_def
    return validate_rule_def(raw, validate_expr=_expr_error) if isinstance(raw, dict) else ["not a rule (a mapping)"]


def _sequence_errors(raw: Any) -> List[str]:
    from multibus.control.sequences import validate_sequence
    # which devices it names is asked when it runs, and said by the import (`dangling`)
    return [e for e in validate_sequence(raw, devices=lambda d: None, validate_expr=_expr_error)
            if "no device '" not in e]


class ControlPlan:
    """What an import does to the rules and the sequences. Nothing is written here. Raises
    ValueError when the backup, or the file here that it would be added to, cannot be read."""

    def __init__(self, zf: zipfile.ZipFile, cfg_dir: Path):
        from multibus.control.quick_actions import QuickActionStore, validate_quick_action
        from multibus.control.rules_runtime import RuleStore
        from multibus.control.sequences import SequenceStore
        try:
            manifest = json.loads(zf.read('manifest.json'))
        except (KeyError, ValueError):
            manifest = {}
        armed = manifest.get('armed_rules') if isinstance(manifest, dict) else None
        armed = {str(x) for x in armed} if isinstance(armed, list) else set()
        self.files: Dict[str, str] = {}              # name on disk → its new text
        # asked here, not by the restore of a restore point: the gateway runs with a damaged one,
        # and that must not make every restore point useless
        if 'mqtt_discovery.json' in zf.namelist():
            wrong = finder_errors(zf.read('mqtt_discovery.json'))
            if wrong:
                raise ValueError(wrong[0])
        rules = _rows(zf, RULES, 'rules')
        self.rules = self._plan(RuleStore(Path(cfg_dir) / 'rules.yaml'), 'rules', rules, _rule_errors)
        self.rules['were_armed'] = [str(r.get('id')) for r in rules or [] if isinstance(r, dict)
                                    and (r.get('mode') == 'armed' or str(r.get('id')) in armed)]
        self.sequences = self._plan(SequenceStore(Path(cfg_dir) / 'sequences.yaml'), 'sequences',
                                    _rows(zf, SEQUENCES, 'sequences'), _sequence_errors)
        # which device it names is asked when it is shown and pressed
        self.quick_actions = self._plan(QuickActionStore(Path(cfg_dir) / 'quick_actions.yaml'), 'quick_actions',
                                        _rows(zf, QUICK, 'quick_actions'), validate_quick_action)
        self.drm = self._plan_drm(zf, Path(cfg_dir) / 'drm.yaml')

    def _plan(self, store, key: str, incoming: Optional[List[Any]], errors_of) -> Dict[str, Any]:
        rows = store.load()
        out: Dict[str, Any] = {'in_backup': incoming is not None, 'here': len(rows), 'added': [], 'replaced': [],
                               'same': [], 'kept_armed': [], 'kept': [], 'refused': []}
        at = {str(r.get('id')): i for i, r in enumerate(rows)}
        seen = set()
        for n, r in enumerate(incoming or [], 1):
            rid = str((r.get('id') if isinstance(r, dict) else '') or f'#{n}')
            try:
                errs = errors_of(r)
            except Exception as e:  # noqa: BLE001 — a value of a kind the checks do not expect
                errs = [f"cannot be read ({type(e).__name__}: {e})"]
            errs = errs or ([f"id '{rid}' appears twice"] if rid in seen else [])
            seen.add(rid)
            if errs:
                out['refused'].append({'id': rid, 'errors': errs})
                continue
            new = {**r, 'mode': 'shadow'} if key == 'rules' else dict(r)
            here = rows[at[rid]] if rid in at else None
            if here is None:
                at[rid] = len(rows)
                rows.append(new)
                out['added'].append(rid)
            elif here.get('mode') == 'armed':
                out['same' if _definition(here) == _definition(new) else 'kept_armed'].append(rid)
            elif (here if key != 'rules' else {**here, 'mode': new.get('mode')}) == new:
                out['same'].append(rid)
            elif key != 'rules':
                out['kept'].append(rid)
            else:
                rows[at[rid]] = new
                out['replaced'].append(rid)
        if out['added'] or out['replaced']:
            if store.load_error:
                raise ValueError(f"{key}.yaml here cannot be read, so nothing can be added to it "
                                 f"({store.load_error}): repair it or remove it first")
            self.files[f'{key}.yaml'] = _dump(key, rows + list(getattr(store, 'skipped', None) or []))
        return out

    def _plan_drm(self, zf: zipfile.ZipFile, path: Path) -> Dict[str, Any]:
        """'added' | 'same' | 'kept' | 'refused' | 'none' (the backup holds no inputs)."""
        from multibus.control.drm import DrmStore, validate_drm
        n = member(zf, DRM)
        try:
            raw = ((yaml.safe_load(zf.read(n)) or {}).get('drm') if n else None) or {}
        except (yaml.YAMLError, UnicodeDecodeError, AttributeError) as e:
            raise ValueError(f"{n}: not valid YAML ({e})") from e
        errs = validate_drm(raw)
        if errs:
            return {'result': 'refused', 'errors': errs}
        if not raw.get('inputs'):
            return {'result': 'none'}
        store = DrmStore(path)
        here = store.load()
        if here['inputs'] or store.load_error:
            return {'result': 'same' if here['inputs'] == raw['inputs'] and here['meter'] == raw.get('meter', '') else 'kept'}
        self.files['drm.yaml'] = yaml.safe_dump({'drm': raw}, sort_keys=False, allow_unicode=True)
        return {'result': 'added', 'inputs': len(raw['inputs'])}

    def said(self) -> Dict[str, Any]:
        return {'rules': self.rules, 'sequences': self.sequences, 'quick_actions': self.quick_actions, 'drm': self.drm}


def merge_mqtt_finder(live: Optional[bytes], incoming: bytes) -> bytes:
    """mqtt_discovery.json: the backup's own rules win over those of the same id, what is only
    here stays, and so does everything ignored on either side."""
    def doc(raw):
        try:
            d = json.loads(raw) if raw else {}
        except ValueError:
            d = {}
        return d if isinstance(d, dict) else {}
    mine, theirs = doc(live), doc(incoming)
    named = {str(r.get('id')): r for d in (mine, theirs) for r in (d.get('rules') or []) if isinstance(r, dict)}
    ignored = [str(x) for d in (mine, theirs) for x in (d.get('ignored') or [])]
    return json.dumps({'enabled': bool(theirs.get('enabled', mine.get('enabled', True))),
                       'ignored': list(dict.fromkeys(ignored)), 'rules': list(named.values())}, indent=1).encode('utf-8')


def finder_errors(raw: bytes) -> List[str]:
    try:
        d = json.loads(raw)
    except ValueError as e:
        return [f"mqtt_discovery.json: not valid JSON ({e})"]
    if not isinstance(d, dict) or not all(isinstance(d.get(k) or [], list) for k in ('ignored', 'rules')):
        return ["mqtt_discovery.json: an object with the lists ignored and rules"]
    return []
