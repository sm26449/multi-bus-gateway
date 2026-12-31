# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Config snapshots, rollback, and the last-known-good boot seatbelt.

A snapshot is a VERBATIM ZIP of the config bundle (config.yaml with secrets —
same trust domain as the live file on the same disk, per-device register
files, calculated templates, user device templates, virtual meters), taken
automatically after every successful config mutation. Rollback restores one
through the same validated writer the backup import uses.

LKG ("last known good") is a separate snapshot marked only after the app has
BOOTED AND STAYED HEALTHY — at startup, a config.yaml that no longer parses
is restored from it automatically, so a bad edit can't brick an unattended
box.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import zipfile

import yaml
from pathlib import Path
from typing import Dict, List, Optional

# the field names a sanitized export drops and a merge-import refills (shared with
# the export route and the save merge; canonical in core.redact, ADR-0056)
from multibus.core import storage
from multibus.core.redact import SECRET_FIELDS, is_redaction_of as _is_redaction_of, redact_url, same_address  # noqa: F401

logger = logging.getLogger(__name__)

BUNDLE_EXTRAS = ("calculated_templates.json",
                 "rules.yaml", "sequences.yaml", "quick_actions.yaml", "drm.yaml", "passkeys.json",
                 "mqtt_discovery.json", "canonical_fields_user.json",
                 "attributes.yaml")               # beside the classic backup set
ACTING_FILES = ("rules.yaml", "sequences.yaml", "quick_actions.yaml", "virtual_meters.yaml", "drm.yaml")      # they write, or are served
RESTORE_JOURNAL = ".restore-journal"
_INDEX = "index.json"
_LKG_ZIP = "lkg.zip"
_LKG_META = "lkg.json"
_SNAP_ID = re.compile(r"\d{8}-\d{6}-\d{4,}")
# one source's own selection inside a bundle. Not its path on disk: a version
# before 3.101.8 writes every devices/…/selected_registers.json over the
# DEVICE's selection, and skips a name it does not know (ADR-0065)
_SOURCE_DIR = "source_registers"
# raised when a bundle gains files an older reader skips: a standby that took one
# with an older reader takes it again after its update
BUNDLE_FORMAT = 4
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def write_selections(z: zipfile.ZipFile, cfg_dir: Path, device_ids, registers_path_for,
                     deleted: bool = False) -> None:
    """Every register selection of the devices: the device's own and each
    source's (CX-CFG-02). With ``deleted`` also those kept for a device or an
    installation that is gone, for its restore (CX-CFG-03). A directory whose
    name is no id is left out: the reader refuses a bundle that holds one."""
    ids = list(device_ids)
    base = Path(cfg_dir) / "devices"
    if deleted and base.is_dir():
        ids += [d.name for d in sorted(base.iterdir()) if d.is_dir() and d.name not in ids
                and _is_id(d) and registers_path_for(d.name).parent == d]
    for dev_id in ids:
        p = registers_path_for(dev_id)
        if p.is_file():
            z.writestr(f"devices/{dev_id}/selected_registers.json", p.read_text())
        for p in sorted((base / dev_id / "sources").glob("*/selected_registers.json")):
            if _is_id(p.parent):
                z.writestr(f"{_SOURCE_DIR}/{dev_id}/{p.parent.name}.json", p.read_text())


def _is_id(d: Path) -> bool:
    if _SEGMENT.fullmatch(d.name):
        return True
    logger.warning("%s is not an id the gateway makes: left out of the backup", d)
    return False


def _source_selection(name: str):
    """(device, source) of a source selection in a bundle, or None. The path it
    has on disk is understood too (an archive packed by hand)."""
    parts = name.split("/")
    if len(parts) == 3 and parts[0] == _SOURCE_DIR and name.endswith(".json"):
        ids = parts[1], parts[2][:-len(".json")]
    elif len(parts) == 5 and parts[0] == "devices" and parts[2] == "sources" \
            and parts[4] == "selected_registers.json":
        ids = parts[1], parts[3]
    else:
        return None
    if not all(_SEGMENT.fullmatch(i) for i in ids):
        raise ValueError(f"unsafe path in archive: {name}")
    return ids


def _reinject_secret_tree(incoming, live, any_peer: bool = False) -> None:
    """Refill, in place, what a sanitized export stripped from ``incoming``:
    every secret-named field that is absent or empty but present in the
    matching ``live`` node, and every URL that is exactly the live URL's
    redacted form. Walks dicts by key and lists of ``{id: …}`` items by id, so
    a device's sources and an installation's groups and sources are covered
    as well as the device itself (3.83.0).

    A secret is refilled only into a node that points at the same peer
    (``same_address``) unless ``any_peer`` — a configuration save by a caller
    allowed to store it, where a host change (DHCP) keeps the credential
    (ADR-0056 §4). An import of a backup keeps the same-peer rule."""
    if isinstance(incoming, dict) and isinstance(live, dict):
        if any_peer or same_address(incoming, live):
            for k in SECRET_FIELDS:
                if not incoming.get(k) and live.get(k):
                    incoming[k] = live[k]
            if _is_redaction_of(live.get("url"), incoming.get("url")):
                incoming["url"] = live["url"]
        for k, v in incoming.items():
            if k in SECRET_FIELDS:
                continue
            lv = live.get(k)
            if isinstance(v, (dict, list)) and isinstance(lv, (dict, list)):
                _reinject_secret_tree(v, lv, any_peer)
    elif isinstance(incoming, list) and isinstance(live, list):
        live_by_id = {d.get("id"): d for d in live
                      if isinstance(d, dict) and d.get("id") is not None}
        for item in incoming:
            if isinstance(item, dict) and item.get("id") in live_by_id:
                _reinject_secret_tree(item, live_by_id[item.get("id")], any_peer)


def _merge_devices(live_list, incoming_list):
    """Merge the devices[] list per id: the incoming list is authoritative for
    the device SET, but each device's stripped secret fields (connection /
    http / mqtt_in / rest_push / sources[] passwords, headers, redacted URLs)
    are refilled from the matching live device when the incoming value is
    absent, empty, or the live value's redacted form."""
    out = [dev for dev in incoming_list]
    _reinject_secret_tree(out, live_list)
    return out


def _merge_endpoints(live_list, incoming_list):
    """Same contract as _merge_devices for endpoints[]: the incoming set wins,
    stripped source credentials come back from the live installation."""
    out = [ep for ep in incoming_list]
    _reinject_secret_tree(out, live_list)
    return out


def _reinject_stripped_secrets(merged, live):
    """Restore secrets a sanitized export blanked at the top level
    (alerts.webhook_url, rest_push.url, influxdb.url — device secrets are
    handled per-id in _merge_devices)."""
    m_al, l_al = merged.get("alerts"), live.get("alerts")
    if isinstance(m_al, dict) and isinstance(l_al, dict):
        m_url, l_url = m_al.get("webhook_url", ""), l_al.get("webhook_url", "")
        # the export strips the query/userinfo; if the live URL is the same
        # endpoint with more (a token), the imported bare form loses it — keep
        # the live one so the webhook still authenticates.
        if l_url and m_url and l_url.startswith(m_url) and l_url != m_url:
            m_al["webhook_url"] = l_url
    # rest_push.url / influxdb.url are exported through redact_url — keep the
    # live URL when the import carries exactly its redacted form
    for sect in ("rest_push", "influxdb"):
        m_s, l_s = merged.get(sect), live.get(sect)
        if isinstance(m_s, dict) and isinstance(l_s, dict):
            if _is_redaction_of(l_s.get("url"), m_s.get("url")):
                m_s["url"] = l_s["url"]


def validate_bundle(zf: zipfile.ZipFile, *, allow_nonlan: bool = False,
                    live: Optional[Dict] = None, namespace: str = "refuse") -> List[str]:
    """The checks the live routes make, applied to a backup or snapshot BEFORE
    any of it is written (F-18, 3.83.0): an allowlist or trusted-proxy entry
    that does not parse, a webhook that is not http(s), a write flag that is
    not a boolean, an HTTP source outside the LAN, a rule that would not
    validate. Returns the error list (empty = fine).

    ``live``: the running config.yaml when the bundle is MERGED into it (an
    import): a top-level list the bundle does not carry stays the live one, so
    the id namespace is judged on what the merge will hold (R2D-NAMESPACE-1).
    ``namespace``: ``refuse`` (an import), ``warn`` (the restore of the gateway's own
    snapshot — a collision it was taken with is logged, never a block on the way back) or
    ``off`` (the caller judges the result of its own merge)."""
    import ipaddress
    from urllib.parse import urlsplit
    errors: List[str] = []
    names = zf.namelist()
    for n in names:
        try:
            _source_selection(n)
        except ValueError as e:
            errors.append(str(e))
    if errors:
        return errors
    if "config.yaml" in names:
        try:
            data = yaml.safe_load(zf.read("config.yaml")) or {}
        except Exception as e:  # noqa: BLE001
            return [f"config.yaml: not valid YAML ({e})"]
        if not isinstance(data, dict):
            return ["config.yaml: not a mapping"]
        # every Virtual BMS instance passes the same schema the UI routes enforce — an
        # import must not bring in what a PATCH refuses (R2D-VBMS-2)
        vb = data.get("virtual_bms")
        if vb is not None:
            if not isinstance(vb, list):
                errors.append("virtual_bms: must be a list of instances")
            else:
                from multibus.vbms.vbms_registry import structural_errors
                seen_ids = set()
                for n, inst in enumerate(vb):
                    label = (inst.get("id") if isinstance(inst, dict) else None) or f"#{n}"
                    errors += [f"virtual_bms {label}: {e}" for e in structural_errors(inst)]
                    if isinstance(inst, dict) and isinstance(inst.get("id"), str):
                        if inst["id"] in seen_ids:
                            errors.append(f"virtual_bms {label}: the id is used twice")
                        seen_ids.add(inst["id"])
        # one id, one MQTT identity: no Virtual BMS under a device, component or installation
        # unit id — judged on what the config will hold after the write (R2D-NAMESPACE-1)
        from multibus.vbms.vbms_registry import namespace_errors
        _keys = ("devices", "endpoints", "virtual_bms")
        _eff = {k: data[k] if k in data else (live or {}).get(k) for k in _keys}
        _ns = namespace_errors(_eff) if namespace != "off" else []
        if namespace == "warn":
            for _e in _ns:
                logger.warning("restore: %s — kept as the snapshot holds it", _e)
        else:
            errors += _ns
        sec = data.get("security") or {}
        if not isinstance(sec, dict):
            errors.append("security: must be a mapping")
            sec = {}
        for k in ("allow_writes", "allow_nonlan_http_devices", "primary_write_locked"):
            if k in sec and not isinstance(sec[k], bool):
                errors.append(f"security.{k}: must be true or false")
        for key in ("allowlist", "metrics_allowlist"):
            al = sec.get(key)
            if al is None:
                continue
            if not isinstance(al, list):
                errors.append(f"security.{key}: must be a list of CIDRs")
                continue
            for entry in al:
                try:
                    ipaddress.ip_network(str(entry).strip(), strict=False)
                except ValueError:
                    errors.append(f"security.{key}: {entry!r} is not an address or CIDR")
        ui = data.get("ui") or {}
        tp = ui.get("trusted_proxies") if isinstance(ui, dict) else None
        if tp is not None:
            if not isinstance(tp, list):
                errors.append("ui.trusted_proxies: must be a list")
            else:
                for entry in tp:
                    try:
                        ipaddress.ip_network(str(entry).strip(), strict=False)
                    except ValueError:
                        errors.append(f"ui.trusted_proxies: {entry!r} is not an address or CIDR")
        cu = ui.get("canonical_url") if isinstance(ui, dict) else None
        if cu and not str(cu).startswith(("http://", "https://")):
            errors.append("ui.canonical_url: must start with http:// or https://")
        al_ = data.get("alerts") or {}
        wh = al_.get("webhook_url") if isinstance(al_, dict) else None
        if wh and not str(wh).startswith(("http://", "https://")):
            errors.append("alerts.webhook_url: must start with http:// or https://")
        nonlan = bool(sec.get("allow_nonlan_http_devices", allow_nonlan))
        if not nonlan:
            try:
                from multibus.commissioning.discovery import lan_host_error
            except Exception:  # noqa: BLE001
                lan_host_error = None

            def _urls(node, where):
                if isinstance(node, dict):
                    for k, v in node.items():
                        if k == "url" and isinstance(v, str) and v.startswith(("http://", "https://")):
                            host = urlsplit(v).hostname or ""
                            err = lan_host_error(host) if lan_host_error else None
                            if err:
                                errors.append(f"{where}.url: {redact_url(v)!r} — {err} (set security.allow_nonlan_http_devices to allow it)")
                        else:
                            _urls(v, f"{where}.{k}")
                elif isinstance(node, list):
                    for i, v in enumerate(node):
                        _urls(v, f"{where}[{i}]")
            _urls(data.get("devices"), "devices")
            _urls(data.get("endpoints"), "endpoints")
            if isinstance(data.get("rest_push"), dict):
                _urls(data.get("rest_push"), "rest_push")
    if "rules.yaml" in names:
        try:
            from multibus.control.rules import validate_rule_def
            rdoc = yaml.safe_load(zf.read("rules.yaml")) or {}
            rules = rdoc.get("rules") if isinstance(rdoc, dict) else rdoc
            for i, raw in enumerate(rules or []):
                for e in validate_rule_def(raw if isinstance(raw, dict) else {}):
                    errors.append(f"rules.yaml[{i}]: {e}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"rules.yaml: {e}")
    if "attributes.yaml" in names:
        errors.extend(validate_attributes_doc(zf.read("attributes.yaml")))
    if "sequences.yaml" in names:
        try:
            from multibus.control.sequences import validate_sequence
            sdoc = yaml.safe_load(zf.read("sequences.yaml")) or {}
            for i, raw in enumerate((sdoc.get("sequences") if isinstance(sdoc, dict) else None) or []):
                # its devices are this installation's question, asked when it
                # is saved or run; a restore checks only its shape
                for e in validate_sequence(raw, devices=lambda d: None):
                    if "no device '" not in e:
                        errors.append(f"sequences.yaml[{i}]: {e}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"sequences.yaml: {e}")
    if "drm.yaml" in names:
        try:
            from multibus.control.drm import validate_drm
            ddoc = yaml.safe_load(zf.read("drm.yaml")) or {}
            errors.extend(f"drm.yaml: {e}" for e in validate_drm((ddoc.get("drm") if isinstance(ddoc, dict) else None) or {}))
        except Exception as e:  # noqa: BLE001
            errors.append(f"drm.yaml: {e}")
    if "quick_actions.yaml" in names:
        try:
            from multibus.control.quick_actions import validate_quick_action
            qdoc = yaml.safe_load(zf.read("quick_actions.yaml")) or {}
            for i, raw in enumerate((qdoc.get("quick_actions") if isinstance(qdoc, dict) else None) or []):
                errors.extend(f"quick_actions.yaml[{i}]: {e}" for e in validate_quick_action(raw))
        except Exception as e:  # noqa: BLE001
            errors.append(f"quick_actions.yaml: {e}")
    return errors


def validate_attributes_doc(raw: bytes) -> List[str]:
    """attributes.yaml as a restore would install it: a mapping of known
    levels, each category checked against the catalog."""
    from multibus.catalog.attribute_catalog import validate as _validate
    try:
        doc = yaml.safe_load(raw) or {}
    except Exception as e:  # noqa: BLE001
        return [f"attributes.yaml: not valid YAML ({e})"]
    if not isinstance(doc, dict):
        return ["attributes.yaml: not a mapping"]
    errors: List[str] = []

    def _cats(level, node, where):
        if not isinstance(node, dict):
            errors.append(f"attributes.yaml {where}: a mapping of categories")
            return
        for c, v in node.items():
            _clean, errs, _w = _validate(str(c), v, level=level)
            errors.extend(f"attributes.yaml {where}: {e}" for e in errs)
    from multibus.catalog.attribute_catalog import PUBLISH_MODES
    for lv in ('settings', 'site', 'installation', 'device'):
        if lv in doc and doc[lv] is not None and not isinstance(doc[lv], dict):
            errors.append(f"attributes.yaml {lv}: a mapping")
    if errors:
        return errors
    mode = (doc.get('settings') or {}).get('location_publish')
    if mode is not None and mode not in PUBLISH_MODES:
        errors.append(f"attributes.yaml settings.location_publish: one of {', '.join(PUBLISH_MODES)}")
    serials = (doc.get('settings') or {}).get('publish_serials')
    if serials is not None and not isinstance(serials, bool):
        errors.append("attributes.yaml settings.publish_serials: true or false")
    _cats('site', doc.get('site') or {}, 'site')
    for lv in ('installation', 'device'):
        held = doc.get(lv) or {}
        if not isinstance(held, dict):
            errors.append(f"attributes.yaml {lv}: a mapping of ids")
            continue
        for tid, node in held.items():
            _cats(lv, node or {}, f"{lv} {tid}")
    return errors


def merge_attributes_doc(live_raw: Optional[bytes], incoming_raw: bytes) -> bytes:
    """A merge import of attributes.yaml, the way config.yaml merges devices:
    what the backup holds replaces the same category of the same id; what
    only the live file holds stays. A location a sanitised export left out
    keeps the live one (coordinates are identity)."""
    from multibus.catalog.attributes import normalize_doc
    raw_in = yaml.safe_load(incoming_raw) or {}
    incoming = normalize_doc(raw_in)
    merged = normalize_doc((yaml.safe_load(live_raw) or {}) if live_raw else {})
    if isinstance(raw_in, dict) and isinstance(raw_in.get('settings'), dict):
        merged['settings'].update(incoming['settings'])
    merged['site'].update(incoming['site'])
    for lv in ('installation', 'device'):
        for tid, cats in incoming[lv].items():
            merged[lv].setdefault(tid, {}).update(cats)
    return yaml.safe_dump(merged, default_flow_style=False, allow_unicode=True,
                          sort_keys=False).encode('utf-8')


def strip_attribute_locations(raw: bytes) -> bytes:
    """attributes.yaml for a sanitised export: no coordinates. Raises
    ValueError on a file that does not parse (the caller leaves it out)."""
    try:
        doc = yaml.safe_load(raw) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"attributes.yaml does not parse: {e}")
    if isinstance(doc, dict):
        (doc.get('site') or {}).pop('location', None)
        for node in (doc.get('installation') or {}).values():
            if isinstance(node, dict):
                node.pop('location', None)
    return yaml.safe_dump(doc, default_flow_style=False, allow_unicode=True,
                          sort_keys=False).encode('utf-8')


def write_bundle_files(zf: zipfile.ZipFile, *, cfg_dir: Path, user_tpl_dir: Path,
                       registers_path_for, replace_config: bool, before_swap=None) -> Dict:
    """Write a bundle's files into the config dir (shared by backup import and
    snapshot restore). ``before_swap`` runs once every file is staged and none
    is in place. Paths are mapped through ``registers_path_for`` so the
    PRIMARY device's registers land in its real legacy-root file, not a dead
    copy under devices/. ``replace_config`` False deep-merges config.yaml over
    the live one (sanitized backups must not wipe secrets); True writes it
    verbatim (full-fidelity snapshots ARE the desired state)."""
    import yaml as _yaml

    names = zf.namelist()
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            raise ValueError(f"unsafe path in archive: {n}")
        _source_selection(n)             # a bad id refuses the bundle before any write

    # Two-phase, all-or-nothing (REFAC-TXN-1): phase 1 writes every file to a
    # ``.tmp`` sibling and records the live file's prior bytes; phase 2 (_commit)
    # swaps them all in. If any swap fails, every swap already done is rolled back
    # to its prior content (or removed if the file was new), so a mid-apply failure
    # never leaves a half-written bundle on disk.
    _staged = []   # (tmp: Path, final: Path, prior: bytes | None)
    _made = []     # every tmp opened, also one that was not finished
    journal = Path(cfg_dir) / RESTORE_JOURNAL

    def _atomic(path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        binary = isinstance(data, (bytes, bytearray))
        # its own suffix: a save's ``.tmp`` of the same file is never truncated (A5-08)
        tmp = path.with_suffix(path.suffix + ".bundle-tmp")
        _made.append(tmp)
        # 0600: restored files land in the private config dir and some
        # (config.yaml, passkeys.json) carry secrets — a restore must not
        # downgrade them to world-readable.
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb" if binary else "w") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _staged.append((tmp, path, path.read_bytes() if path.exists() else None))

    def _commit() -> None:
        done = []   # (final, prior) swapped so far — for rollback
        try:
            # a power cut between two swaps: the next start completes them
            _write_bytes_0600(journal, json.dumps([[str(t.absolute()), str(f.absolute())]
                                                   for t, f, _p in _staged]).encode("utf-8"))
            for tmp, final, prior in _staged:
                os.replace(tmp, final)
                done.append((final, prior))
            journal.unlink(missing_ok=True)
        except BaseException as err:
            for final, prior in reversed(done):          # undo the swaps that landed
                try:
                    if prior is None:
                        final.unlink(missing_ok=True)
                    else:
                        final.write_bytes(prior)
                except OSError:
                    err.bundle_partly_applied = True     # read by _apply_guarded
            for tmp, _f, _p in _staged:                  # drop any leftover .tmp
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            journal.unlink(missing_ok=True)
            raise

    summary = {"config": False, "device_registers": 0, "templates": 0,
               "virtual_meters": False, "extras": 0}
    try:
        _stage_all(zf, names, cfg_dir=cfg_dir, user_tpl_dir=user_tpl_dir, registers_path_for=registers_path_for,
                   replace_config=replace_config, summary=summary, _atomic=_atomic, _yaml=_yaml)
        if before_swap is not None:
            before_swap()
    except BaseException:
        # a full disk, a bad file: nothing was swapped in, nothing stays behind (secrets are in there)
        for tmp in _made:
            tmp.unlink(missing_ok=True)
        raise
    if replace_config:
        # what acts and is not in this restore point is left as it is, and said: removing it would
        # take a protection away without a word (AUD-CFG-7)
        summary["kept"] = [n for n in ACTING_FILES if n not in names and (cfg_dir / n).exists()]
        if summary["kept"]:
            logger.warning("restore: %s not in this restore point — the one here stays in use", ', '.join(summary["kept"]))
    _commit()   # swap every staged file in, all-or-nothing (REFAC-TXN-1)
    return summary


def _stage_all(zf, names, *, cfg_dir, user_tpl_dir, registers_path_for, replace_config, summary, _atomic, _yaml) -> None:
    """Write every file of a bundle beside its final place."""
    cfg_path = cfg_dir / "config.yaml"
    if not replace_config:
        # an import adds rules and sequences and arms none (ADR-0077); read here, under the guard
        from multibus.lifecycle.bundle_stores import CONTROL_NAMES, ControlPlan
        plan = ControlPlan(zf, cfg_dir)
        for n, text in plan.files.items():
            _atomic(cfg_dir / n, text)
        summary.update(plan.said())
        names = [n for n in names if n not in CONTROL_NAMES]
    for n in names:
        if n == "config.yaml":
            incoming = _yaml.safe_load(zf.read(n)) or {}
            if replace_config:
                merged = incoming
            else:
                live = (_yaml.safe_load(cfg_path.read_text()) or {}) if cfg_path.exists() else {}
                # `_deep_merge` mutates `base` (=`live`) in place and returns it, so
                # after the merge `merged is live` and the live top-level URLs have
                # already been overwritten by the redacted incoming ones. Keep a
                # pre-merge copy for `_reinject_stripped_secrets` below, or it would
                # compare the masked url to itself and never restore it (REFAC-URL-1).
                live_before = copy.deepcopy(live)

                def _deep_merge(base, over):
                    for k, v in over.items():
                        if k == "devices" and isinstance(v, list):
                            base[k] = _merge_devices(base.get(k) or [], v)
                        elif k == "endpoints" and isinstance(v, list):
                            base[k] = _merge_endpoints(base.get(k) or [], v)
                        elif k == "energy_overview":
                            base[k] = v              # one whole: half of two setups is neither
                        elif isinstance(v, dict) and isinstance(base.get(k), dict):
                            if not same_address(v, base[k]):
                                # another broker / host: the live secret stays here (R3)
                                for _f in SECRET_FIELDS:
                                    if _f not in v:
                                        base[k].pop(_f, None)
                            _deep_merge(base[k], v)
                        else:
                            base[k] = v
                    return base
                merged = _deep_merge(live, incoming)
                # every other list of {id} (bridges, modules, …) is replaced by the
                # incoming one: refill what a sanitized export stripped, by id and
                # only for the same address (ADR-0056 — bridge tokens were lost)
                _reinject_secret_tree(merged, live_before)
                # a sanitized export strips per-device connection.password /
                # headers and the alerts.webhook_url token — re-inject the live
                # values so a merge-import keeps them, as the docstring promises
                # (from the PRE-merge copy — see live_before above)
                _reinject_stripped_secrets(merged, live_before)
            _atomic(cfg_path, _yaml.dump(merged, default_flow_style=False,
                                         allow_unicode=True, sort_keys=False))
            summary["config"] = True
        elif _source_selection(n):
            dev_id, src_id = _source_selection(n)
            _atomic(cfg_dir / "devices" / dev_id / "sources" / src_id / "selected_registers.json",
                    zf.read(n))
            summary["source_registers"] = summary.get("source_registers", 0) + 1
        elif n.startswith("devices/") and n.endswith("selected_registers.json"):
            dev_id = Path(n).parts[1]
            _atomic(registers_path_for(dev_id), zf.read(n))
            summary["device_registers"] += 1
        elif n.startswith("devices/") and n.endswith("/device.json"):
            # deleted-device tombstone — restore beside the config tree so a
            # later "restore device" still finds its kept settings
            dev_id = Path(n).parts[1]
            _atomic(cfg_dir / "devices" / dev_id / "device.json", zf.read(n))
            summary.setdefault("tombstones", 0)
            summary["tombstones"] += 1
        elif n.startswith("device_templates/") and not n.endswith("/"):
            _atomic(user_tpl_dir / Path(n).name, zf.read(n))
            summary["templates"] += 1
        elif n == "virtual_meters.yaml":
            _atomic(cfg_dir / "virtual_meters.yaml", zf.read(n))
            summary["virtual_meters"] = True
        elif n.startswith("templates/") and n.endswith((".yaml", ".yml")):
            (cfg_dir / "templates").mkdir(parents=True, exist_ok=True)
            _atomic(cfg_dir / "templates" / Path(n).name, zf.read(n))
            summary["extras"] += 1
        elif n in BUNDLE_EXTRAS:
            # passkeys.json IS an auth-identity store: importing it installs
            # whatever WebAuthn credentials the bundle carries. Only honor it on
            # a FULL replace (replace_config=True — an operator restoring a
            # trusted own-system snapshot). A merge-import (replace_config=False,
            # e.g. the sanitized /api/config/import path) must NOT silently swap
            # the auth registry from a possibly-foreign backup.
            if n == "passkeys.json" and not replace_config:
                summary.setdefault("skipped", []).append("passkeys.json (merge-import)")
                continue
            if n == "passkeys.json":
                from multibus.passkeys import restored_registry
                live_p = cfg_dir / n
                _atomic(live_p, restored_registry(live_p.read_bytes() if live_p.exists() else None, zf.read(n)))
                summary["extras"] += 1
                continue
            if n == "canonical_fields_user.json":
                # like attributes: the backup's fields join the ones here
                from multibus.catalog.canonical_fields import merge_user_fields
                live_p = cfg_dir / n
                _atomic(live_p, merge_user_fields(live_p.read_bytes() if live_p.exists() else None, zf.read(n),
                                                  incoming_wins=replace_config))
                summary["extras"] += 1
                continue
            if n == "attributes.yaml":
                # under the store's own lock: never interleaved with a change
                from multibus.core.config_store import lock_for
                live_p = cfg_dir / n
                with lock_for(live_p):
                    data = zf.read(n) if replace_config else merge_attributes_doc(
                        live_p.read_bytes() if live_p.exists() else None, zf.read(n))
                    _atomic(live_p, data)
                summary["extras"] += 1
                continue
            if n == "mqtt_discovery.json" and not replace_config:
                from multibus.lifecycle.bundle_stores import merge_mqtt_finder
                live_p = cfg_dir / n
                _atomic(live_p, merge_mqtt_finder(live_p.read_bytes() if live_p.exists() else None, zf.read(n)))
                summary["extras"] += 1
                continue
            _atomic(cfg_dir / n, zf.read(n))
            summary["extras"] += 1


def finish_interrupted_restore(cfg_dir: Path) -> bool:
    """At start: a restore that power cut between two files is completed: every file was already
    written and flushed beside its place, and the journal says which (AUD-CFG-8)."""
    cfg_dir = Path(cfg_dir)
    journal = cfg_dir / RESTORE_JOURNAL
    try:
        pairs = [(Path(tmp), Path(final)) for tmp, final in json.loads(journal.read_text(encoding="utf-8"))]
    except FileNotFoundError:
        _drop_staged(cfg_dir)
        return False
    except (OSError, ValueError, TypeError) as e:
        logger.error("a restore was interrupted before it began (%s); nothing of it was applied", e)
        _drop_staged(cfg_dir, journal)
        return False
    try:
        for tmp, final in pairs:
            if tmp.exists():
                os.replace(tmp, final)
        journal.unlink(missing_ok=True)
    except OSError as e:
        # a disk that takes no writes now: the gateway still starts, and the next start tries again
        logger.critical("a restore interrupted by a stop could not be completed (%s): files of two "
                        "configurations may be mixed", e)
        return False
    logger.warning("a restore interrupted by a stop was completed (%d files)", len(pairs))
    return True


def _drop_staged(cfg_dir: Path, *also: Path) -> None:
    """What a restore cut while it was still staging left behind: copies of files with secrets."""
    try:
        for p in (*cfg_dir.rglob("*.bundle-tmp"), *also):
            p.unlink(missing_ok=True)
    except OSError as e:
        logger.warning("a leftover of an interrupted restore could not be removed: %s", e)


def _write_bytes_0600(path: Path, data: bytes) -> None:
    """Atomically write a snapshot ZIP at 0600 — it embeds config.yaml with
    secrets (0600 elsewhere), so it must not sit world-readable in
    config/snapshots/."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class BundleInvalid(ValueError):
    """A bundle failed validation — carries the per-error list the routes map to
    a 422 ``{"errors": [...]}`` body. Raised before any file is written."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


class BundleAppliedReloadFailed(Exception):
    """The bundle's files were WRITTEN to disk but the reload of the new config
    failed (e.g. a restored register file has a bad value). This is NOT "nothing
    happened": the config is half-applied, so the routes map it to a **500** (not
    the 422 a validation failure gets) and name the pre-op snapshot to roll back
    to. Fixes the §6 L1 drift where a reload failure after write returned 422
    (FINDINGS REFAC-S6-1). Not a ``ValueError`` on purpose, so the routes' `except
    ValueError → 422` does not swallow it."""

    def __init__(self, pre_label: str, cause: BaseException):
        self.pre_label = pre_label
        self.cause = cause
        super().__init__(f"bundle written but reload failed ({type(cause).__name__}: {cause}); "
                         f"the pre-op snapshot '{pre_label}' holds the previous state")


class PreopSnapshotFailed(Exception):
    """The pre-op (undo) snapshot could not be taken, so the apply was ABORTED
    before any file was written — the config is unchanged (C3, fail-closed). The
    routes map it to a 500 telling the operator to fix the snapshot store and
    retry; a half-applied bundle with no way back is never acceptable. Not a
    ``ValueError`` so the routes' `except ValueError → 422` does not swallow it."""

    def __init__(self, pre_label: str, cause: BaseException):
        self.pre_label = pre_label
        self.cause = cause
        super().__init__(f"could not take the pre-op snapshot '{pre_label}' "
                         f"({storage.said(cause)}); nothing was applied")


def _attr(o, k, default=None):
    """Read a key from a dataclass-ish object OR a plain dict (bundle configs are
    parsed to either depending on the call site)."""
    return o.get(k, default) if isinstance(o, dict) else getattr(o, k, default)


def write_lock_disclosure(devices, rules=None, *, is_restore):
    """F20 (ADR-0041 L2): what a bundle would UNLOCK/ARM — so a restore/import
    never silently re-enables hardware writes. Counts, over the bundle's own
    (pre-force-lock) state:

    - ``devices`` / ``components`` / ``units``: write paths with ``write_locked``
      false — top-level devices, their components (``component_of``), and endpoint/
      installation units (``endpoint_id``). Virtual meters are read-only, not here.
    - ``bindings``: enabled command bindings on those UNLOCKED write paths (a binding
      on a locked device cannot fire, so counting it would over-warn).
    - ``rules``: armed+enabled rules — **restore only** (an import brings its rules in
      shadow, ADR-0077, so it can never re-arm; R is then 0).

    ``nothing`` is true when every count is zero — a reassuring "nothing is unlocked".
    Pure: takes already-parsed devices (DeviceConfig or dicts) and rule objects."""
    dev = comp = unit = bindings = 0
    for d in devices or []:
        if bool(_attr(d, 'write_locked', False)):
            continue
        if _attr(d, 'component_of', ''):
            comp += 1
        elif _attr(d, 'endpoint_id', ''):
            unit += 1
        else:
            dev += 1
        for c in (_attr(d, 'commands', []) or []):
            if _attr(c, 'enabled', False):
                bindings += 1
    armed = 0
    if is_restore:
        for r in (rules or []):
            if _attr(r, 'mode', '') == 'armed' and _attr(r, 'enabled', True):
                armed += 1
    total = dev + comp + unit + bindings + armed
    return {'devices': dev, 'components': comp, 'units': unit,
            'bindings': bindings, 'rules': armed, 'total': total, 'nothing': total == 0}


def may_mark_good(config, clients) -> bool:
    """Whether what is on disk now has proven itself: the file itself was read (a gateway running on
    its ``.good`` copy would store the BROKEN file as the last known good), and a device answered."""
    if getattr(config, '_load_failed', False):
        return False
    clients = [c for c in clients if c is not None]
    return not clients or any(getattr(getattr(c, 'connection', None), 'successful_reads', 0) > 0 for c in clients)


def bundle_write_disclosure(bundle_bytes: bytes, *, is_restore: bool, live_dir=None):
    """F20 (ADR-0041 L2): the write-lock disclosure for a bundle WITHOUT applying it
    — for the dry-run and the confirm dialog. Loads a throwaway Config from the
    bundle's files (so endpoint units and components are expanded exactly as a real
    load would) and, for a restore, reads the armed rules from the bundle's
    ``rules.yaml`` (an import arms none → R is 0). Returns the same shape as
    ``write_lock_disclosure``. ``live_dir``: where the running rules are — a restore point without
    a ``rules.yaml`` leaves them in use, so they are counted. The caller handles a malformed bundle
    (it would also fail validation on apply)."""
    import tempfile
    from multibus.core.config import Config
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        with zipfile.ZipFile(io.BytesIO(bundle_bytes)) as z:
            for n in z.namelist():
                parts = Path(n).parts
                if n.startswith('/') or '..' in parts:
                    continue   # never write outside the temp dir
                z.extract(n, tdp)
        cfgp = tdp / 'config.yaml'
        if not cfgp.exists():
            return write_lock_disclosure([], None, is_restore=is_restore)
        cfg = Config(str(cfgp))
        rules = None
        if is_restore:
            rp = tdp / 'rules.yaml'
            if not rp.exists() and live_dir is not None:
                rp = Path(live_dir) / 'rules.yaml'
            if rp.exists():
                try:
                    rules = (yaml.safe_load(rp.read_text()) or {}).get('rules') or []
                except Exception:  # noqa: BLE001
                    rules = []
        return write_lock_disclosure(cfg.devices, rules, is_restore=is_restore)


def apply_bundle(zf: zipfile.ZipFile, *, cfg_dir: Path, user_tpl_dir: Path,
                 registers_path_for, replace_config: bool, allow_nonlan: bool,
                 snapshot_store, pre_label: str, user: str, reload_from_disk,
                 apply: bool, restore_identity: bool, logger=None,
                 lock_writes: bool = True, lock_writes_fn=None, guard=None):
    """The one bundle-apply path backup import and snapshot restore share
    (ADR-0041 §6): validate → snapshot the pre-op state → write the files back →
    reload. ``replace_config`` is the import(merge, False) / restore(verbatim,
    True) switch. Returns ``(summary, identity_rotated)``. Raises
    ``BundleInvalid`` (→422) before any write; ``write_bundle_files`` may raise a
    plain ``ValueError`` (unsafe path) which the route also maps to 422.

    F20 safe-by-default (ADR-0041 L2): when ``lock_writes`` (default true) and a
    ``lock_writes_fn`` is given (the api layer's "this gateway can lock" flag), a
    ``.lock-writes-pending`` marker is written next to config.yaml **before the bundle
    is written**. ``Config.load()`` applies the lock to its staging copy and to the file
    before it publishes anything, then removes the marker (R2D-F20-1). So the bundle's
    unlocked state is never the live config — not between the load and a later hook, not
    when the lock step fails (the reload is refused, the running config stays), and not
    after a crash (the marker is still there at the next boot). ``lock_writes=False`` is
    the operator's explicit choice and clears a marker left by an earlier attempt.

    The HTTP-only parts (the ZIP size/bomb input guards, the authz gates and the
    identity-rotation cookie reissue) stay in the route layer (ADR-0038).

    ``guard`` (A5-08, ADR-0057): a callable giving a context manager held from the
    pre-op snapshot to the end of the reload — the api layer's device-mutation lock and
    ``Config.applying()``: no other thread writes a config file meanwhile (it gets a 409
    at once), so a save can neither land between the bundle write and its reload nor
    put the pre-apply state back."""
    live = None
    if not replace_config:                       # an import merges into the running file
        try:
            cfg_file = Path(cfg_dir) / "config.yaml"
            live = (yaml.safe_load(cfg_file.read_text()) or {}) if cfg_file.exists() else None
        except Exception:  # noqa: BLE001 — an unreadable live file: judge the bundle alone
            live = None
        live = live if isinstance(live, dict) else None
    # a verbatim restore is the gateway's own snapshot: what it held is not a reason to refuse
    # the way back (review L3); an import of a bundle stays strict
    errs = validate_bundle(zf, allow_nonlan=allow_nonlan, live=live,
                           namespace="warn" if replace_config else "refuse")
    if errs:
        raise BundleInvalid(errs)
    with (guard() if guard is not None else contextlib.nullcontext()):
        return _apply_guarded(zf, cfg_dir=cfg_dir, user_tpl_dir=user_tpl_dir,
                              registers_path_for=registers_path_for, replace_config=replace_config,
                              snapshot_store=snapshot_store, pre_label=pre_label, user=user,
                              reload_from_disk=reload_from_disk, apply=apply,
                              restore_identity=restore_identity, logger=logger,
                              lock_writes=lock_writes, lock_writes_fn=lock_writes_fn)


def _apply_guarded(zf, *, cfg_dir, user_tpl_dir, registers_path_for, replace_config, snapshot_store,
                   pre_label, user, reload_from_disk, apply, restore_identity, logger,
                   lock_writes, lock_writes_fn):
    """``apply_bundle`` past validation: pre-op snapshot → write → reload."""
    # the pre-op (undo) snapshot is taken BEFORE any write. If it cannot be taken
    # we FAIL CLOSED (C3): nothing is written, so the config is unchanged and the
    # operator is told to fix the snapshot store — a half-applied bundle with no
    # way back is never acceptable.
    try:
        snapshot_store.create(pre_label, user=user)
    except Exception as e:  # noqa: BLE001
        if logger is not None:
            logger.exception("%s snapshot failed — aborting the apply (nothing written)", pre_label)
        raise PreopSnapshotFailed(pre_label, e) from e
    # write_bundle_files checks every path BEFORE writing, so an unsafe-path
    # ValueError here means nothing was written → the route's 422 is correct.
    marker = Path(cfg_dir) / ".lock-writes-pending"
    had_marker = marker.exists()          # left by an earlier attempt whose bundle is on disk
    lock = lock_writes and lock_writes_fn is not None

    def _mark() -> None:
        # flushed to disk BEFORE the first file lands, and not earlier: a stop or a full disk
        # while the files are only staged must not lock an installation nothing was applied to
        _write_bytes_0600(marker, f"{pre_label}\n".encode("utf-8"))
    try:
        summary = write_bundle_files(zf, cfg_dir=cfg_dir, user_tpl_dir=user_tpl_dir,
                                     registers_path_for=registers_path_for,
                                     replace_config=replace_config, before_swap=_mark if lock else None)
    except Exception as e:
        # nothing of THIS bundle was written (a refusal, or a full disk while staging), so its own
        # marker goes — but one an earlier attempt left stays: that attempt's unlocked bundle is
        # still the file on disk. One that could not be undone keeps the lock too.
        if not had_marker and not getattr(e, 'bundle_partly_applied', False):
            marker.unlink(missing_ok=True)
        raise
    if not lock:                          # the operator's own choice, once the bundle is the file
        marker.unlink(missing_ok=True)
    # past this point the files ARE on disk; a reload failure is a half-applied
    # config, not a rejection — surface it as a 500 that names the pre-op snapshot
    # (H1 / REFAC-S6-1), never as the 422 a validation failure gets.
    # F20: the reload's Config.load() finds the marker and locks BEFORE it publishes.
    try:
        identity_rotated = reload_from_disk(apply, restore_identity=restore_identity)
    except Exception as e:  # noqa: BLE001
        raise BundleAppliedReloadFailed(pre_label, e) from e
    return summary, identity_rotated


class SnapshotStore:
    """Bounded, indexed snapshot directory under <config>/snapshots/."""

    def __init__(self, cfg_dir: Path, user_tpl_dir: Path, *,
                 device_ids=None, registers_path_for=None, keep: int = 50):
        self.cfg_dir = Path(cfg_dir)
        self.user_tpl_dir = Path(user_tpl_dir)
        self.dir = self.cfg_dir / "snapshots"
        self.keep = keep
        # late-bound callables so the store never holds a stale device list
        self._device_ids = device_ids or (lambda: [])
        self._registers_path_for = registers_path_for or (
            lambda dev_id: self.cfg_dir / "devices" / dev_id / "selected_registers.json")
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._pending: Optional[Dict] = None
        self._seq = 0        # uniquifies ids created within the same second
        self._recovered: Dict = {}   # entries read back from archives, by file signature

    # ── bundle ───────────────────────────────────────────────────────────────

    def build_bundle_bytes(self) -> bytes:
        """Verbatim ZIP of the live config bundle (secrets INCLUDED — this is a
        local restore point, not an export for sharing)."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            cfg = self.cfg_dir / "config.yaml"
            if cfg.exists():
                z.writestr("config.yaml", cfg.read_text())
            write_selections(z, self.cfg_dir, self._device_ids(), self._registers_path_for,
                             deleted=True)
            # tombstones: a DELETED device's kept settings live at
            # devices/<id>/device.json (no longer in the active _device_ids
            # list). Without these the restore loses delete→restore recovery.
            _devs_dir = self.cfg_dir / "devices"
            if _devs_dir.is_dir():
                for _tomb in sorted(_devs_dir.glob("*/device.json")):
                    z.writestr(f"devices/{_tomb.parent.name}/device.json",
                               _tomb.read_text())
            if self.user_tpl_dir.is_dir():
                for f in sorted(self.user_tpl_dir.iterdir()):
                    if f.suffix.lower() in (".json", ".yaml", ".yml"):
                        z.writestr(f"device_templates/{f.name}", f.read_text())
            for name in ("virtual_meters.yaml", *BUNDLE_EXTRAS):
                p = self.cfg_dir / name
                if p.exists():
                    z.writestr(name, p.read_text())
            tpl_dir = self.cfg_dir / "templates"   # virtual-meter templates
            if tpl_dir.is_dir():
                for f in sorted(tpl_dir.iterdir()):
                    if f.suffix.lower() in (".yaml", ".yml"):
                        z.writestr(f"templates/{f.name}", f.read_text())
            z.writestr("manifest.json", json.dumps(
                {"backup_version": 1, "snapshot": True,
                 "include_secrets": True, "include_identity": True,
                 "devices": list(self._device_ids())}, indent=1))
        return buf.getvalue()

    # ── index ────────────────────────────────────────────────────────────────

    @staticmethod
    def _entry_ok(e) -> bool:
        return (isinstance(e, dict) and isinstance(e.get("id"), str)
                and isinstance(e.get("ts"), (int, float)))

    def _load_index(self):
        """(entries, damaged). Damaged: a file is there and is not the index we
        write; what it still says is kept."""
        try:
            data = json.loads((self.dir / _INDEX).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return [], False
        except Exception:  # noqa: BLE001 — cut short, not JSON, unreadable
            return [], True
        rows = data if isinstance(data, list) else []
        good = [e for e in rows if self._entry_ok(e)]
        return good, not isinstance(data, list) or len(good) != len(rows)

    def _read_index(self) -> List[Dict]:
        """The index — completed from the archives themselves when it is damaged
        or gone: a restore point must not disappear with a list (CX-CFG-04)."""
        entries, damaged = self._load_index()
        if damaged or not (self.dir / _INDEX).exists():
            known = {e["id"] for e in entries}
            entries += [e for e in map(self._entry_from_archive, sorted(self.dir.glob("*.zip")))
                        if e and e["id"] not in known]
        return entries

    def _entry_from_archive(self, p: Path) -> Optional[Dict]:
        """An index entry read back from an archive; None for a file that is not
        one of ours or does not open. Who took it and why is lost."""
        if not _SNAP_ID.fullmatch(p.stem):
            return None
        try:
            st = p.stat()
        except OSError:                              # pruned or deleted meanwhile
            return None
        sig = (p.name, st.st_mtime_ns, st.st_size)
        hit = self._recovered.get(sig)
        if hit is None:
            try:
                data = p.read_bytes()
                digest = self._digest(data)          # reads every member: a torn one fails here
                ts = time.mktime(time.strptime(p.stem[:15], "%Y%m%d-%H%M%S"))
            except Exception as e:  # noqa: BLE001
                logger.warning("snapshot %s does not open, left out of the list: %s", p.name, e)
                return None
            hit = self._recovered[sig] = {
                "id": p.stem, "ts": ts, "trigger": "recovered", "user": "", "note": "",
                "size": len(data), "digest": digest, "recovered": True}
        return dict(hit)

    def _write_index(self, entries: List[Dict]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        if self._load_index()[1]:                    # keep the damaged one to look at
            os.replace(self.dir / _INDEX, self.dir / (_INDEX + ".damaged"))
            logger.error("the snapshot index was damaged: rebuilt from the archives, "
                         "the old file is kept as %s.damaged", _INDEX)
        tmp = self.dir / (_INDEX + ".tmp")
        with open(tmp, "w") as f:
            f.write(json.dumps(entries, indent=1, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())               # durable before the rename
        os.replace(tmp, self.dir / _INDEX)

    def list(self) -> List[Dict]:
        """Snapshots, newest first, plus the LKG entry when one exists."""
        # (ts, id) — ids carry a per-boot sequence, so same-instant snapshots
        # (a burst in tests, a fast operator) still order deterministically
        out = sorted(self._read_index(), key=lambda e: (e["ts"], e["id"]), reverse=True)
        lkg = self.lkg_meta()
        if lkg:
            out.insert(0, {**lkg, "lkg": True})
        return out

    def get_path(self, sid: str) -> Optional[Path]:
        if sid == "lkg":
            p = self.dir / _LKG_ZIP
            return p if p.exists() else None
        if not sid.replace("-", "").replace("_", "").isalnum():
            return None
        p = self.dir / f"{sid}.zip"
        return p if p.exists() and any(e["id"] == sid for e in self._read_index()) else None

    def texts_of(self, name: str):
        """One file as every restore point holds it, the oldest first:
        ``(ts, user, trigger, text)``. A point without it is passed over."""
        for e in sorted(self._read_index(), key=lambda e: (e["ts"], e["id"])):
            try:
                with zipfile.ZipFile(self.dir / f"{e['id']}.zip") as z:
                    yield e["ts"], str(e.get("user") or ""), str(e.get("trigger") or ""), z.read(name).decode("utf-8")
            except (OSError, KeyError, ValueError, zipfile.BadZipFile):
                continue

    # ── create / prune / delete ──────────────────────────────────────────────

    @staticmethod
    def _digest(data: bytes) -> str:
        """The bundle's content, not its ZIP bytes (entries carry timestamps)."""
        h = hashlib.sha256()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in sorted(z.namelist()):
                h.update(n.encode() + b"\0" + z.read(n) + b"\0")
        return h.hexdigest()

    def create(self, trigger: str, *, user: str = "", note: str = "",
               skip_if_unchanged: bool = False) -> Optional[Dict]:
        """Write a snapshot. ``skip_if_unchanged`` (the automatic path, ADR-0056):
        when the bundle holds exactly what the newest snapshot holds, write
        nothing and return None — a no-op save must not push a real restore
        point out of the ``keep`` kept."""
        with self._lock:
            data = self.build_bundle_bytes()
            digest = self._digest(data)
            if skip_if_unchanged:
                idx = self._read_index()
                newest = max(idx, key=lambda e: (e["ts"], e["id"])) if idx else None
                if newest and newest.get("digest") == digest:
                    logger.debug("config snapshot skipped (%s): nothing changed since %s",
                                 trigger, newest["id"])
                    return None
            ts = time.time()
            self.dir.mkdir(parents=True, exist_ok=True)
            # the sequence starts again at every boot and the clock can go back:
            # an id already used is another restore point (CX-CFG-01)
            taken = {e["id"] for e in self._read_index()}
            while True:
                self._seq += 1
                sid = time.strftime("%Y%m%d-%H%M%S", time.localtime(ts)) + f"-{self._seq:04d}"
                if sid not in taken and not (self.dir / f"{sid}.zip").exists():
                    break
            _write_bytes_0600(self.dir / f"{sid}.zip", data)
            meta = {"id": sid, "ts": round(ts, 3), "trigger": trigger[:120],
                    "user": user[:40], "note": note[:200], "size": len(data), "digest": digest}
            entries = [e for e in self._read_index() if e["id"] != sid]
            entries.append(meta)
            entries.sort(key=lambda e: (e["ts"], e["id"]))
            # prune beyond keep — oldest first, files then index; never the one
            # just taken (with the clock set back it is the "oldest", and it may
            # be the way back from the restore about to run)
            while len(entries) > max(self.keep, 1):
                old = entries.pop(1 if entries[0]["id"] == sid else 0)
                try:
                    (self.dir / f"{old['id']}.zip").unlink(missing_ok=True)
                except OSError:
                    pass
            self._write_index(entries)
            logger.info(f"config snapshot {sid} ({trigger}, {len(data)} bytes)")
            return meta

    def delete(self, sid: str) -> bool:
        with self._lock:
            entries = self._read_index()
            keep = [e for e in entries if e["id"] != sid]
            if len(keep) == len(entries):
                return False
            try:
                (self.dir / f"{sid}.zip").unlink(missing_ok=True)
            except OSError:
                pass
            self._write_index(keep)
            return True

    # ── debounced auto-trigger ───────────────────────────────────────────────

    def schedule(self, trigger: str, user: str = "", delay_s: float = 2.0) -> None:
        """Coalesce a burst of config mutations into ONE snapshot capturing the
        state after the burst. Never raises (a snapshot failure must not break
        the request that triggered it)."""
        try:
            with self._lock:
                self._pending = {"trigger": trigger, "user": user}
                if self._timer is not None:
                    self._timer.cancel()
                self._timer = threading.Timer(delay_s, self._fire)
                self._timer.daemon = True
                self._timer.start()
        except Exception:  # noqa: BLE001
            logger.exception("snapshot scheduling failed")

    def _fire(self) -> None:
        try:
            with self._lock:
                pending, self._pending, self._timer = self._pending, None, None
            if pending:
                self.create(pending["trigger"], user=pending["user"], skip_if_unchanged=True)
        except Exception:  # noqa: BLE001
            logger.exception("auto-snapshot failed")

    # ── last known good ──────────────────────────────────────────────────────

    def mark_lkg(self) -> Dict:
        """Stamp the CURRENT bundle as last-known-good (call only after the app
        has proven healthy). Overwrites the previous LKG."""
        with self._lock:
            data = self.build_bundle_bytes()
            self.dir.mkdir(parents=True, exist_ok=True)
            _write_bytes_0600(self.dir / _LKG_ZIP, data)
            meta = {"id": "lkg", "ts": round(time.time(), 3), "size": len(data),
                    "trigger": "healthy-boot", "user": "", "note": "last known good"}
            # atomic + durable like the zip beside it — a torn meta sidecar
            # would make a good LKG zip un-restorable
            _write_bytes_0600(self.dir / _LKG_META,
                              json.dumps(meta, indent=1).encode("utf-8"))
            logger.info("last-known-good config snapshot updated")
            return meta

    def lkg_meta(self) -> Optional[Dict]:
        try:
            if (self.dir / _LKG_ZIP).exists():
                return json.loads((self.dir / _LKG_META).read_text())
        except Exception:  # noqa: BLE001
            pass
        return None


def boot_seatbelt(config_path: str, load_config) -> object:
    """Load the config; on a parse/validation failure restore the LKG bundle
    and retry ONCE. Called from main.py before anything else spins up, so an
    unattended box survives a bad manual edit or a torn write."""
    import yaml as _yaml
    _restorable = (_yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError)
    cfg_path, cfg = Path(config_path), None
    finish_interrupted_restore(cfg_path.parent)
    try:
        cfg = load_config()
        # the loader reports a broken file and goes on (on its .good copy, else on defaults: no
        # login, no devices). Defaults are what the last known good is for (AUD-CFG-3).
        err = getattr(cfg, '_load_error', None)
        if (getattr(cfg, '_load_failed', False) is True and err is not None
                and not getattr(cfg, '_healed_from_snapshot', False)
                and isinstance(err, _restorable) and not isinstance(err, OSError)
                and (cfg_path.parent / "snapshots" / _LKG_ZIP).exists()):
            raise err
        return cfg
    except Exception as boot_err:  # noqa: BLE001
        # Only a config that cannot be PARSED or VALIDATED is the LKG's
        # business. A bug, an import error, a read-only volume or a full
        # disk must not roll credentials, passkeys and months of settings
        # back to the snapshot (F-26, 3.83.0) — re-raise those.
        if not isinstance(boot_err, _restorable) or isinstance(boot_err, (OSError, ImportError)):
            logger.critical("config failed to load with %s — NOT a broken file, the LKG "
                            "seatbelt does not apply: %s", type(boot_err).__name__, boot_err)
            raise
        lkg = cfg_path.parent / "snapshots" / _LKG_ZIP
        if not lkg.exists():
            raise
        logger.critical(f"config failed to load ({boot_err}) — restoring last known good")
        # what is there now, as it is, for whoever repairs it by hand
        for name in ("config.yaml", *ACTING_FILES):
            live = cfg_path.parent / name
            try:
                if live.exists():
                    _write_bytes_0600(live.with_suffix(".yaml.before-lkg"), live.read_bytes())
            except OSError as e:
                logger.error("%s could not be set aside: %s", name, e)
        try:
            with zipfile.ZipFile(lkg) as zf:
                # devices/<id>/ paths inside the bundle mirror the on-disk layout
                # except the primary; without a parsed config we use the same rule
                # config.device_registers_path applies (primary = legacy root).
                from multibus.core.config import PRIMARY_DEVICE_ID
                write_bundle_files(
                    zf, cfg_dir=cfg_path.parent,
                    user_tpl_dir=cfg_path.parent / "device_templates",
                    registers_path_for=lambda dev_id: (
                        cfg_path.parent / "selected_registers.json"
                        if dev_id == PRIMARY_DEVICE_ID
                        else cfg_path.parent / "devices" / dev_id / "selected_registers.json"),
                    replace_config=True)
        except Exception:  # noqa: BLE001
            logger.exception("LKG restore failed")
            if cfg is not None:           # the loader came up without the file, saves blocked: not a restart loop
                return cfg
            raise boot_err
        cfg = load_config()
        logger.critical("config restored from last known good — review recent changes")
        return cfg


# ── semantic diff between config bundles ────────────────────────────────────
# "What changed since this snapshot" — key-level YAML/JSON comparison (never
# line-based, so reordering is not noise), secrets masked at EMIT time (the
# comparison runs on raw values, so a rotated password still shows as changed
# — just not what it changed to).

_DIFF_LIMIT = 400            # per file — enough for honesty, bounded for sanity


def _mask(path: str, value):
    """Mask the value when its key smells secret; DEEP-redact dict/list values
    (an added subtree like a whole mqtt section may carry secrets inside)."""
    from multibus.core.audit import _is_url_key, redact_obj
    from multibus.core.redact import _is_secret_key, redact_url
    leaf = path.rsplit(".", 1)[-1].split("[")[0]
    # a webhook body holds credentials under any name (AUD-SEC-2)
    if _is_secret_key(leaf) or 'webhook_body' in path.split('.'):
        return "***"
    if isinstance(value, dict) and value.get('webhook_body'):
        value = {**value, 'webhook_body': "***"}
    # coordinates are identity: the diff is viewer-readable
    from multibus.catalog.attribute_catalog import COORD_FIELDS, mask_coordinates
    if leaf in ('latitude_deg', 'longitude_deg') and isinstance(value, (int, float)):
        return round(float(value), 2)
    if leaf in COORD_FIELDS:
        return "***"
    if isinstance(value, dict):
        value = mask_coordinates(value)
    if isinstance(value, (dict, list)):
        return redact_obj(value)
    # a SCALAR at a url leaf can embed userinfo/query secrets — the diff is
    # viewer-readable, so mask it like redact_obj does for url-keyed strings
    if isinstance(value, str) and _is_url_key(leaf):
        return redact_url(value)
    return value


def _short(v):
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= 120 else s[:117] + "…"


def _diff_values(a, b, path: str, out: List[Dict]) -> None:
    if len(out) >= _DIFF_LIMIT:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys()):
            p = f"{path}.{k}" if path else str(k)
            if k not in b:
                out.append({"path": p, "kind": "removed", "old": _short(_mask(p, a[k]))})
            elif k not in a:
                out.append({"path": p, "kind": "added", "new": _short(_mask(p, b[k]))})
            else:
                _diff_values(a[k], b[k], p, out)
        return
    if isinstance(a, list) and isinstance(b, list):
        # lists of keyed dicts (registers by address, meters by id/name) diff
        # per element; anything else compares as a whole
        key = next((k for k in ("address", "id", "name", "template")
                    if a + b and all(isinstance(x, dict) and k in x for x in a + b)), None)
        if key:
            am = {str(x[key]): x for x in a}
            bm = {str(x[key]): x for x in b}
            for k in sorted(am.keys() | bm.keys()):
                p = f"{path}[{key}={k}]"
                if k not in bm:
                    out.append({"path": p, "kind": "removed", "old": _short(_mask(p, am[k]))})
                elif k not in am:
                    out.append({"path": p, "kind": "added", "new": _short(_mask(p, bm[k]))})
                else:
                    _diff_values(am[k], bm[k], p, out)
        elif a != b:
            out.append({"path": path, "kind": "changed",
                        "old": f"[{len(a)} items]", "new": f"[{len(b)} items]"})
        return
    if a != b:
        out.append({"path": path, "kind": "changed",
                    "old": _short(_mask(path, a)), "new": _short(_mask(path, b))})


def _parse_bundle(data: bytes) -> Dict[str, object]:
    """ZIP bundle → {filename: parsed YAML/JSON} (manifest excluded)."""
    import yaml as _yaml
    out: Dict[str, object] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for n in zf.namelist():
            if n == "manifest.json" or n.endswith("/"):
                continue
            raw = zf.read(n)
            try:
                if n.endswith((".yaml", ".yml")):
                    out[n] = _yaml.safe_load(raw) or {}
                elif n.endswith(".json"):
                    out[n] = json.loads(raw or b"{}")
                else:
                    out[n] = raw.decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 — an unparsable member still diffs as text
                out[n] = raw.decode("utf-8", "replace")
    return out


def diff_bundles(old_zip: bytes, new_zip: bytes) -> Dict:
    """Per-file semantic diff, old → new. For 'snapshot vs live', old is the
    snapshot: the result reads as "what changed since" (a rollback undoes it)."""
    a, b = _parse_bundle(old_zip), _parse_bundle(new_zip)
    files = []
    for name in sorted(a.keys() | b.keys()):
        if name not in b:
            files.append({"name": name, "status": "removed", "changes": []})
            continue
        if name not in a:
            files.append({"name": name, "status": "added", "changes": []})
            continue
        changes: List[Dict] = []
        _diff_values(a[name], b[name], "", changes)
        files.append({"name": name,
                      "status": "changed" if changes else "unchanged",
                      "truncated": len(changes) >= _DIFF_LIMIT,
                      "changes": changes})
    totals = {"files_changed": sum(1 for f in files if f["status"] != "unchanged"),
              "changes": sum(len(f["changes"]) for f in files)}
    return {"files": files, "totals": totals}
