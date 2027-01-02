# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Load config.yaml and the register files, apply env overrides, and build to_dict / config_status.
The writer (save_yaml_config) lives in io_save.py (ADR-0047 P1)."""
import logging
import os

import yaml
from typing import Any, Dict, List

from multibus import __version__
from multibus.core.config.util import (
    _version_tuple, _copy_private,
)
from multibus.core.config.models import (
    _on_off, _shape_sections,
    _REMOVED_397_ENV,
)

logger = logging.getLogger("multibus.core.config")

def _env_bool(text: str) -> bool:
    v = _on_off(text, None)
    if v is None:
        raise ValueError('not true or false')
    return v


# every setting that is on or off, wherever it stands. A person writes "false" in quotes, and
# bool("false") is True: it switched writing on (AUD-CFG-2)
_ON_OFF_KEYS = frozenset({
    'enabled', 'retain', 'allow_writes', 'primary_write_locked', 'write_locked', 'allow_nonlan_http_devices',
    'allow_anonymous', 'allow_write_entities', 'tls_enabled', 'tls_insecure', 'buffer_persist', 'drop_all_zero',
    'serialize_endpoint', 'share_transport', 'ha_discovery', 'verify_tls', 'tls', 'send_optional'})
_FREE_TEXT = frozenset({'headers', 'attributes', 'default_colors', 'field_map'})      # keys there are the user's
# what protects: unreadable, it is on (a mistyped login switch does not open the gateway)
_PROTECTS = frozenset({'primary_write_locked', 'write_locked', 'verify_tls', 'tls', 'tls_enabled'})
_PROTECTS_AT = frozenset({'ui.auth.enabled', 'ui.tls.enabled'})


def _read_words(node: Any, where: str = '') -> None:
    """Quoted on/off words become what they say, in place. One that says neither is named and left
    out (its default holds), except a protection: that one is on. A protection left empty is not
    said: its default."""
    if isinstance(node, list):
        for i, v in enumerate(node):
            _read_words(v, f'{where}[{i}]')
        return
    if not isinstance(node, dict):
        return
    for k in list(node):
        v, at = node[k], f'{where}.{k}' if where else str(k)
        protects = k in _PROTECTS or at in _PROTECTS_AT
        if protects and (v is None or (isinstance(v, str) and not v.strip())):
            del node[k]
        elif k in _ON_OFF_KEYS and isinstance(v, str):
            said = _on_off(v, None) if v.strip() else False
            if said is None:
                logger.error("config.yaml: %s is neither true nor false (%r): %s is used", at, v[:40],
                             'true' if protects else 'its default')
                if protects:
                    node[k] = True
                else:
                    del node[k]
            else:
                node[k] = said
        elif k not in _FREE_TEXT:
            _read_words(v, at)


# environment variable, what it sets, how it is read
_ENV_VALUES = (
    ('MODBUS_HOST', 'modbus.host', str), ('MODBUS_PORT', 'modbus.port', int),
    ('MODBUS_UNIT_ID', 'modbus.unit_id', int), ('MODBUS_STALE_AFTER_S', 'modbus.stale_after_s', int),
    ('MQTT_ENABLED', 'mqtt.enabled', _env_bool), ('MQTT_BROKER', 'mqtt.broker', str),
    ('MQTT_PORT', 'mqtt.port', int), ('MQTT_USERNAME', 'mqtt.username', str),
    ('MQTT_PASSWORD', 'mqtt.password', str), ('MQTT_PREFIX', 'mqtt.topic_prefix', str),
    ('MQTT_PUBLISH_MODE', 'mqtt.publish_mode', str),
    ('INFLUXDB_ENABLED', 'influxdb.enabled', _env_bool), ('INFLUXDB_URL', 'influxdb.url', str),
    ('INFLUXDB_TOKEN', 'influxdb.token', str), ('INFLUXDB_ORG', 'influxdb.org', str),
    ('INFLUXDB_BUCKET', 'influxdb.bucket', str), ('INFLUXDB_PUBLISH_MODE', 'influxdb.publish_mode', str),
    ('UI_PORT', 'ui.port', int), ('UI_HOST', 'ui.host', str),
)
_ENV_SECRETS = {'mqtt.password', 'influxdb.token'}


class IoMixin:
    def _load_yaml_config(self):
        """Load main YAML configuration."""
        self._primary_file, self._primary_legacy = None, False
        self._heartbeat_missing = False
        self._preview_missing = []
        self._file_mqtt = {}
        self._degraded_sections: List[str] = []
        self.identity_scope, self.gateway_id = 'legacy', ''
        self._topic_pattern_explicit = self._bucket_pattern_explicit = ''
        self._gateway_id_unsaved = False
        self._set_device_types([])
        if not self.config_path.exists():
            logger.warning(f"Config file not found: {self.config_path}, using defaults")
            # a first boot names its devices after this gateway (ADR-0026 §3);
            # the id is kept by the save that follows
            from multibus.core.identity import new_gateway_id
            self.identity_scope, self.gateway_id = 'gateway', new_gateway_id()
            return

        try:
            with open(self.config_path, 'r') as f:
                data = yaml.safe_load(f) or {}

            # Plausibility gate (external audit): YAML that PARSES can still be
            # a truncated/clobbered file — empty, a bare scalar, or cut before
            # the sections every MBG save writes unconditionally. Loading it
            # "successfully" is worse than a parse error, because the snapshot
            # below would then overwrite the last-known-GOOD copy with the
            # husk. Raise → the existing except path .bad-copies the file and
            # self-heals from .good. ('devices' is deliberately NOT required —
            # a save without extra devices legally omits the key.)
            if not isinstance(data, dict) or not ('modbus' in data or 'mqtt' in data):
                raise ValueError(
                    "config.yaml parsed but looks truncated/implausible "
                    f"(top-level keys: {sorted(data) if isinstance(data, dict) else type(data).__name__})")
            # The same file cut lower, after those sections: still plausible, and its devices gone. A
            # file this version saved says at its start that it has an end mark (RECON-TRUNC-1); one of
            # an older version, or written by hand, says nothing and is read as before.
            if data.get('has_end_mark') is True and data.get('end_of_file') is not True:
                raise ValueError("config.yaml is cut short: its last line, `end_of_file: true`, is not there "
                                 "(written by hand on purpose? then take `has_end_mark` out too)")
            # a section in the wrong shape costs that section, not the file
            self._degraded_sections = _shape_sections(data)
            _read_words(data)

            # Version stamp (audit MEDIUM-2): a file written by a NEWER gateway
            # may hold settings this version does not know — loading works
            # (unknown keys are simply not read), but a SAVE from here would
            # silently drop them. Warn loudly + surface in /api/status; the
            # operator decides (upgrade back, or accept the key loss).
            self.config_written_by = str(data.get('config_version') or '')
            self.config_written_by_newer = bool(
                self.config_written_by
                and _version_tuple(self.config_written_by) > _version_tuple(__version__))
            if self.config_written_by_newer:
                logger.warning(
                    "config.yaml was written by gateway %s but %s is running — "
                    "settings introduced after %s are preserved on load but "
                    "will be DROPPED by the next save from this version",
                    self.config_written_by, __version__, __version__)

            self._file_keys = {s: set(data[s]) for s in ('modbus', 'mqtt', 'influxdb', 'ui')
                               if isinstance(data.get(s), dict)}
            self._load_identity(data)

            # The legacy primary (ADR-0024): the file's word, else an older
            # install has it exactly when its file holds a `modbus:` section
            if 'primary_device' in data:
                self._primary_file = _on_off(data.get('primary_device'), 'modbus' in data)
            else:
                self._primary_legacy = 'modbus' in data

            self._parse_modbus(data)
            self._parse_mqtt(data)
            self._parse_influxdb(data)
            self._parse_ui(data)
            self._parse_security(data)
            self._parse_removed_397(data)
            self._parse_opcua(data)
            self._parse_ntp(data)
            self._parse_updates(data)
            self._parse_polling(data)
            self._parse_output_sinks(data)
            self._parse_raw_entities(data)

            # The Device Builder moved out of the gateway (multi-bus-gateway-esphome): an
            # `esphome:` block left from an older version is
            # ignored (and dropped by the next save), never an error.
            if data.get('esphome'):
                logger.info("config: the `esphome:` block is ignored — ESP firmware "
                            "is a separate project, multi-bus-gateway-esphome")

            _ix = data.get('influxdb')
            self._heartbeat_missing = 'heartbeat_interval' not in (_ix if isinstance(_ix, dict) else {})
            self._load_preview_budget(data.get('preview'))
            logger.info(f"Loaded config from {self.config_path}")
            self._load_failed = False
            # The last-known-good snapshot is refreshed from this document AFTER the load is
            # published (_refresh_good, called by load()) — reading writes nothing. Not while
            # healing: that would only copy the snapshot onto itself.
            if not getattr(self, '_healing', False):
                self._good_doc = data

        except Exception as e:
            # A corrupt config.yaml must NOT silently become "defaults": the
            # primary would poll the wrong host and a later save would overwrite
            # the user's real file with defaults (permanent config loss). Keep a
            # copy of the broken file and block saves until it's fixed.
            self._load_failed, self._load_error = True, e
            # unreadable: nothing says the primary is not there — keep what an
            # older gateway did (device #1 with its old names); saves are
            # blocked until the file is repaired, so this is never persisted
            self._primary_file, self._primary_legacy = None, True
            self._file_mqtt = {}
            try:
                bad = self.config_path.with_suffix('.yaml.bad')
                _copy_private(self.config_path, bad)
                logger.error(f"Error loading config: {e} — broken file copied to {bad}; "
                             "config saves are DISABLED until it is repaired")
            except Exception:  # noqa: BLE001
                logger.error(f"Error loading config: {e} — config saves are DISABLED")
            # SELF-HEAL: run on the last known-good snapshot rather than defaults,
            # so the primary keeps polling the right host through a bad edit. The
            # broken file is preserved and saves stay disabled until it's fixed.
            good = self.config_path.with_suffix('.yaml.good')
            if good.exists() and not getattr(self, '_healing', False):
                logger.error(f"SELF-HEAL: loading last known-good snapshot {good}")
                self._healing, healed = True, False
                _orig = self.config_path
                try:
                    self.config_path = good
                    # the rejected file may have assigned sections before it failed (security,
                    # ui, transport …): start from cold defaults again, or a `.good` that is
                    # silent on a section inherits it from the file that was REFUSED
                    # (R2D-HEAL-1: allow_writes: true survived the heal)
                    self._init_config_state()
                    self._load_failed = False
                    self._load_yaml_config()          # re-parse the snapshot; it says so when it cannot
                    healed = not self._load_failed
                except Exception as e2:  # noqa: BLE001
                    logger.error(f"snapshot load also failed: {e2}")
                finally:
                    self.config_path = _orig
                    self._healing = False
                self._load_failed, self._load_error = True, e      # the real file's, not the copy's: saves blocked
                self._healed_from_snapshot = healed
                if not healed:
                    logger.error("the snapshot cannot be read either: running on defaults")

    def _refresh_good(self) -> None:
        """Keep a last-known-good snapshot of the file a load just read, so a future corrupt
        edit can be self-healed instead of falling back to bare defaults. Runs after the load
        was published; a file that failed to load never gets here (``_good_doc`` is unset)."""
        data, self._good_doc = getattr(self, '_good_doc', None), None
        if data is None:
            return
        try:
            good = self.config_path.with_suffix('.yaml.good')
            if self._degraded_sections:
                # a section was read as its defaults: this file is
                # not a good copy — the real section lives on in .good
                logger.warning(
                    "config.yaml: %s read as defaults — NOT refreshing the "
                    "last-known-good snapshot %s", ', '.join(self._degraded_sections), good)
            elif self._good_would_regress(data, good):
                # Truncated-but-plausible file (external audit): a cut
                # at a section boundary can still parse AND carry
                # modbus/mqtt while having lost the devices tail.
                # Promoting it would destroy the only recovery copy.
                # Intentional shrinks refresh .good via save_config.
                logger.warning(
                    "config.yaml lost devices relative to %s — NOT "
                    "refreshing the last-known-good snapshot (an "
                    "intentional device removal updates it on save)",
                    good)
            else:
                _copy_private(self.config_path, good)
        except Exception:  # noqa: BLE001
            pass

    def _load_identity(self, data: Dict) -> None:
        """`identity_scope` and `gateway.id` as the file says them. A file
        without the scope is an existing install: legacy. A value that is
        not one is reported and not used."""
        from multibus.core.identity import (BUILTIN_BUCKET_PATTERNS, BUILTIN_TOPIC_PATTERNS, SCOPES, gateway_id_error,
                               new_gateway_id)
        scope = data.get('identity_scope')
        if scope is None:
            scope = 'legacy'
        elif scope not in SCOPES:
            logger.warning("config.yaml: identity_scope %r is not one of %s — legacy is used",
                           scope, ', '.join(SCOPES))
            scope = 'legacy'
        gw = data.get('gateway')
        gid = gw.get('id') if isinstance(gw, dict) else None
        if gid is not None and gateway_id_error(gid):
            logger.warning("config.yaml: gateway.id %r is not a gateway id (%s) — ignored",
                           gid, gateway_id_error(gid))
            gid = None
        gid = gid or ''
        if scope == 'gateway' and not gid:
            gid = new_gateway_id()
            self._gateway_id_unsaved = True        # load() keeps it in the file at once
            logger.warning("config.yaml: identity_scope is gateway but no gateway.id — %s is generated", gid)
        self.identity_scope, self.gateway_id = scope, gid
        tp = (data.get('mqtt') or {}).get('default_topic_pattern') if isinstance(data.get('mqtt'), dict) else None
        bp = ((data.get('influxdb') or {}).get('default_bucket_pattern')
              if isinstance(data.get('influxdb'), dict) else None)
        # a scope's default written out (every save before the scope existed
        # did) is the default, not a choice
        self._topic_pattern_explicit = tp if tp and tp not in BUILTIN_TOPIC_PATTERNS else ''
        self._bucket_pattern_explicit = bp if bp and bp not in BUILTIN_BUCKET_PATTERNS else ''

    def _apply_env_overrides(self):
        """Apply environment variable overrides."""
        # the kill switches removed in 3.97: an environment still setting
        # them is said, and changes nothing
        _gone = [k for k in _REMOVED_397_ENV if os.getenv(k)]
        if _gone:
            logger.info("env %s ignored — removed in 3.97 (always on)", ', '.join(_gone))

        # A value the FILE holds stays the file's: the save writes it back, not the
        # environment's (CFG-ENV-1). One the file does not have is seeded by the environment.
        for var, path, read in _ENV_VALUES:
            text = os.getenv(var)
            if not text:
                continue
            section, name = path.split('.')
            target = getattr(self, section)
            try:
                value = read(text)
            except ValueError:
                # a typo there is not a broken file: it must reach neither the seatbelt nor the start
                logger.error("environment: %s is not usable (%s expected) and is ignored; the file's value is used",
                             var, {int: 'a number', _env_bool: 'true or false'}.get(read, 'another value'))
                continue
            if path in _ENV_SECRETS:              # never in the file, whether it had one or not
                self._env_secret_shadow[path] = getattr(target, name)
            elif name in self._file_keys.get(section, ()):
                self._env_shadow[path] = (value, getattr(target, name))
            setattr(target, name, value)
