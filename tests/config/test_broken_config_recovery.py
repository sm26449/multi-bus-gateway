# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A start with a broken file, a mistyped variable or a quoted switch, through the REAL Config
(AUD-CFG-1, 2, 3, 5, 10)."""
import dataclasses
import logging
import zipfile
from types import SimpleNamespace

import pytest
import yaml

from multibus.core.config import Config
from multibus.core.config.connection import ModbusConfig
from multibus.lifecycle.snapshots import SnapshotStore, boot_seatbelt, may_mark_good
from tests.devices.test_devices import write_config

BROKEN = 'modbus: [broken ::::'
RULES = 'rules: []\n'


def boot(tmp_path):
    p = str(tmp_path / 'config.yaml')
    return boot_seatbelt(p, lambda: Config(p))


def store(tmp_path):
    return SnapshotStore(tmp_path, tmp_path / 'device_templates')


@pytest.fixture
def proven(tmp_path):
    """An installation with a last known good."""
    write_config(tmp_path, extra_yaml='ui:\n  auth: {enabled: true, username: admin, password: x}\n')
    (tmp_path / 'rules.yaml').write_text(RULES)
    store(tmp_path).mark_lkg()
    return tmp_path


# ── the broken file ──────────────────────────────────────────────────────────

@pytest.mark.parametrize('text', [BROKEN, '', 'just text', 'modbus: {timeout: 3, max_connections: many}\nmqtt: {}\n'])
@pytest.mark.parametrize('copy', ['missing', 'broken'])
def test_a_broken_file_without_its_copy_starts_on_the_last_known_good(proven, text, copy):
    good = proven / 'config.yaml.good'
    good.unlink() if copy == 'missing' else good.write_text(BROKEN)
    (proven / 'config.yaml').write_text(text)
    (proven / 'rules.yaml').write_text('rules: [] # newer\n')
    cfg = boot(proven)
    assert cfg.modbus.host == '192.168.1.207' and cfg.ui.auth_enabled is True and not cfg._load_failed
    assert (proven / 'config.yaml.before-lkg').read_text() == text
    assert 'newer' in (proven / 'rules.yaml.before-lkg').read_text()
    assert (proven / 'config.yaml.before-lkg').stat().st_mode & 0o777 == 0o600


def test_a_copy_that_cannot_be_opened_does_not_hide_that_the_file_is_broken(proven):
    (proven / 'config.yaml.good').unlink()
    (proven / 'config.yaml.good').mkdir()                # open() fails with an OSError, whoever runs this
    (proven / 'config.yaml').write_text(BROKEN)
    assert boot(proven).modbus.host == '192.168.1.207'


def test_a_broken_file_with_its_copy_runs_on_the_copy_and_is_not_replaced(proven):
    (proven / 'config.yaml').write_text(BROKEN)
    cfg = boot(proven)
    assert cfg._healed_from_snapshot and cfg.modbus.host == '192.168.1.207'
    assert (proven / 'config.yaml').read_text() == BROKEN


@pytest.mark.parametrize('lkg', ['not a zip', 'a broken file inside'])
def test_a_last_known_good_that_is_not_good_is_no_restart_loop(proven, lkg):
    z = proven / 'snapshots' / 'lkg.zip'
    if lkg == 'not a zip':
        z.write_text('torn')
    else:
        with zipfile.ZipFile(z, 'w') as f:
            f.writestr('config.yaml', BROKEN)
    (proven / 'config.yaml.good').unlink()
    (proven / 'config.yaml').write_text(BROKEN)
    cfg = boot(proven)                                   # defaults, and saves blocked: as without an LKG
    assert cfg._load_failed and (proven / 'config.yaml').read_text() == BROKEN


def test_a_broken_file_is_never_marked_as_known_good(proven):
    answered = [SimpleNamespace(connection=SimpleNamespace(successful_reads=3))]
    assert may_mark_good(boot(proven), answered) and may_mark_good(boot(proven), [])
    assert not may_mark_good(boot(proven), [SimpleNamespace(connection=SimpleNamespace(successful_reads=0)), None])
    (proven / 'config.yaml').write_text(BROKEN)
    healed = boot(proven)
    assert healed._healed_from_snapshot and not may_mark_good(healed, answered)


def test_a_bug_in_the_loader_does_not_roll_the_file_back(proven, monkeypatch):
    before = (proven / 'config.yaml').read_text()
    (proven / 'config.yaml.good').unlink()
    monkeypatch.setattr(Config, '_parse_ui', lambda self, data: (_ for _ in ()).throw(RuntimeError('a bug')))
    assert boot(proven)._load_failed and (proven / 'config.yaml').read_text() == before


# ── the environment ──────────────────────────────────────────────────────────

@pytest.mark.parametrize('var,text', [('MQTT_PORT', '1883x'), ('MODBUS_UNIT_ID', 'one'), ('MQTT_ENABLED', 'ture')])
def test_a_mistyped_variable_is_named_and_changes_nothing(proven, monkeypatch, caplog, var, text):
    cfg = Config(str(proven / 'config.yaml'))
    cfg.mqtt.port, cfg.modbus.unit_id = 2883, 7
    cfg.save_yaml_config()                               # newer than the last known good
    before = {n: (proven / n).read_bytes() for n in ('config.yaml', 'rules.yaml')}
    monkeypatch.setenv(var, text)
    with caplog.at_level(logging.ERROR):
        cfg = boot(proven)
    assert (cfg.mqtt.port, cfg.modbus.unit_id, cfg.mqtt.enabled) == (2883, 7, True) and not cfg._load_failed
    assert {n: (proven / n).read_bytes() for n in before} == before
    assert var in caplog.text


@pytest.mark.parametrize('text,on', [('1', True), ('yes', True), ('ON', True), ('True', True),
                                     ('0', False), ('no', False), ('off', False), ('false', False)])
def test_a_switch_in_the_environment_takes_the_usual_words(tmp_path, monkeypatch, text, on):
    write_config(tmp_path)
    monkeypatch.setenv('MQTT_ENABLED', text)
    monkeypatch.setenv('INFLUXDB_ENABLED', text)
    cfg = Config(str(tmp_path / 'config.yaml'))
    assert cfg.mqtt.enabled is on and cfg.influxdb.enabled is on


# ── quoted switches ──────────────────────────────────────────────────────────

def quoted(tmp_path, doc):
    (tmp_path / 'config.yaml').write_text(yaml.safe_dump({'modbus': {'host': '192.0.2.1'}, **doc}))
    cfg = Config(str(tmp_path / 'config.yaml'))
    assert not cfg._load_failed
    return cfg


def test_false_in_quotes_is_false(tmp_path):
    cfg = quoted(tmp_path, {
        'security': {'allow_writes': 'false', 'primary_write_locked': 'no', 'allow_nonlan_http_devices': '0'},
        'opcua': {'enabled': 'off', 'allow_anonymous': 'False'}, 'mqtt': {'enabled': 'no', 'retain': 'off'},
        'ui': {'auth': {'enabled': 'false'}}})
    assert cfg.security.allow_writes is False and cfg.security.primary_write_locked is False
    assert cfg.security.allow_nonlan_http_devices is False
    assert (cfg.opcua.enabled, cfg.opcua.allow_anonymous, cfg.mqtt.enabled, cfg.mqtt.retain) == (False,) * 4
    assert cfg.ui.auth_enabled is False
    cfg.save_yaml_config()
    assert yaml.safe_load((tmp_path / 'config.yaml').read_text())['security']['allow_writes'] is False


def test_true_in_quotes_is_true(tmp_path):
    cfg = quoted(tmp_path, {'security': {'allow_writes': 'yes'}, 'ui': {'auth': {'enabled': 'on'}}})
    assert cfg.security.allow_writes is True and cfg.ui.auth_enabled is True


def test_a_word_that_says_neither_never_opens_anything(tmp_path, caplog):
    cfg = quoted(tmp_path, {
        'security': {'allow_writes': 'maybe', 'primary_write_locked': 'maybe'}, 'opcua': {'allow_anonymous': 'maybe'},
        'ui': {'auth': {'enabled': 'ture', 'username': 'a', 'password': 'b'}}, 'mqtt': {'tls_enabled': 'ture'}})
    assert cfg.security.allow_writes is False and cfg.security.primary_write_locked is True
    assert cfg.opcua.allow_anonymous is False
    assert cfg.ui.auth_enabled is True and cfg.mqtt.tls_enabled is True
    assert 'security.allow_writes' in caplog.text and 'ui.auth.enabled' in caplog.text


@pytest.mark.parametrize('empty', [None, '', ' '])
def test_a_lock_left_empty_is_its_default(tmp_path, empty):
    assert quoted(tmp_path, {'security': {'primary_write_locked': empty}}).security.primary_write_locked is True


def test_a_devices_lock_and_switches_are_read_the_same_way(tmp_path):
    dev = {'id': 'm1', 'template': 'cg_em24', 'enabled': 'no', 'write_locked': 'false',
           'connection': {'protocol': 'tcp', 'host': '192.0.2.7'}, 'mqtt': {'ha_discovery': 'off'}}
    d = quoted(tmp_path, {'devices': [dev]}).get_device('m1')
    assert (d.enabled, d.write_locked, d.ha_discovery_enabled) == (False, False, False)


def test_text_stays_text(tmp_path):
    """Names, topics, colours, headers and payloads that look like a switch are what was written."""
    dev = {'id': 'no', 'name': 'on', 'template': 'cg_em24', 'enabled': False,
           'connection': {'protocol': 'tcp', 'host': '192.0.2.7'},
           'mqtt': {'topic_prefix': 'yes'}, 'rest_push': {'url': 'http://192.0.2.9/', 'headers': {'enabled': 'false', 'tls': 'x'}},
           'attributes': {'retain': 'no'}}
    src = {'id': 'm', 'name': 'off', 'protocol': 'mqtt', 'enabled': False,
           'mqtt_in': {'broker': '192.0.2.8', 'topic': 'on', 'payload_online': 'true', 'payload_offline': 'false',
                       'password': 'yes'}}
    cfg = quoted(tmp_path, {'devices': [dev, src], 'mqtt': {'username': 'no', 'password': 'true', 'topic_prefix': 'on'},
                            'ui': {'default_colors': {'enabled': 'no'}}})
    assert (cfg.mqtt.username, cfg.mqtt.password, cfg.mqtt.topic_prefix) == ('no', 'true', 'on')
    assert cfg.ui.default_colors == {'enabled': 'no'}
    d, s = cfg.get_device('no'), cfg.get_device('m')
    assert (d.name, d.mqtt_topic_prefix, s.name) == ('on', 'yes', 'off')
    raw = {r['id']: r for r in cfg._raw_devices}
    assert raw['no']['rest_push']['headers'] == {'enabled': 'false', 'tls': 'x'}
    assert raw['no']['attributes'] == {'retain': 'no'} and raw['m']['mqtt_in'] == src['mqtt_in']


# ── the primary's connection ─────────────────────────────────────────────────

PACING = {'serialize_endpoint': False, 'share_transport': False, 'max_connections': 3, 'endpoint_wait_s': 4.5,
          'endpoint_min_gap_s': 0.7, 'connect_settle_s': 2.0}


def test_a_save_keeps_every_setting_of_the_primary(tmp_path):
    other = {'host': '192.0.2.1', 'port': 1502, 'unit_id': 9, 'timeout': 7, 'retry_attempts': 5, 'retry_delay': 0.3,
             'stale_after_s': 44, 'max_gap': 2, 'startup_jitter_s': 1.5, 'illegal_registers': [5, 6],
             'drop_all_zero': True}
    cfg = quoted(tmp_path, {'modbus': {**other, **PACING}})
    before = dataclasses.asdict(cfg.modbus)
    assert {k: before[k] for k in PACING} == PACING
    cfg.save_yaml_config()
    assert dataclasses.asdict(Config(str(tmp_path / 'config.yaml')).modbus) == before


def test_no_setting_read_from_the_file_is_missing_from_the_save(tmp_path):
    """A field added to the reader and forgotten in the writer is lost at the first save."""
    import inspect
    import re
    from multibus.core.config.io_sections import ConfigSectionsMixin
    read = set(re.findall(r"m\.get\('(\w+)'", inspect.getsource(ConfigSectionsMixin._parse_modbus)))
    assert read <= {f.name for f in dataclasses.fields(ModbusConfig)}
    cfg = quoted(tmp_path, {'modbus': {'host': '192.0.2.1', **PACING}})
    cfg.save_yaml_config()
    assert read <= set(yaml.safe_load((tmp_path / 'config.yaml').read_text())['modbus'])


def test_pacing_at_its_defaults_is_not_written(tmp_path):
    cfg = quoted(tmp_path, {})
    cfg.save_yaml_config()
    assert not set(PACING) & set(yaml.safe_load((tmp_path / 'config.yaml').read_text())['modbus'])
