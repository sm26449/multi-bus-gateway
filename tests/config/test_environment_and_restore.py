# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the environment sets is not written over the file (CFG-ENV-1); a restore brings back the
installation's own fields and no revoked passkey (SNAP-CANON-1, SNAP-PASSKEY-1)."""
import json

import pytest
import yaml

from multibus.catalog import canonical_fields as cf
from multibus.core.config import Config
from multibus.passkeys import PasskeyStore
from tests.config.test_snapshot_completeness import _restore, _store
from tests.devices.test_devices import write_config


def _doc(cfg):
    return yaml.safe_load(cfg.config_path.read_text())


def test_a_save_leaves_the_files_own_values(tmp_path, monkeypatch):
    cfg = write_config(tmp_path)
    cfg.save_yaml_config()
    before = _doc(cfg)
    for k, v in {'MQTT_BROKER': 'env-broker', 'MQTT_PORT': '2883', 'INFLUXDB_URL': 'http://env:8086',
                 'MODBUS_HOST': '10.9.9.9', 'MQTT_ENABLED': 'false', 'MQTT_PREFIX': 'env/x',
                 'MQTT_PASSWORD': 'env-secret'}.items():
        monkeypatch.setenv(k, v)
    run = Config(str(cfg.config_path))
    assert (run.mqtt.broker, run.mqtt.port, run.modbus.host, run.mqtt.enabled) == ('env-broker', 2883, '10.9.9.9', False)
    run.ui.timezone = 'Europe/Paris'
    run.save_yaml_config()
    after = _doc(cfg)
    assert after['ui'].pop('timezone') == 'Europe/Paris' and before['ui'].pop('timezone') != 'Europe/Paris'
    assert after == before
    run.update_mqtt(broker='chosen')                       # an operator's own change is stored
    run.save_yaml_config()
    assert _doc(cfg)['mqtt']['broker'] == 'chosen' and _doc(cfg)['mqtt']['port'] == before['mqtt']['port']
    for k in ('MQTT_BROKER', 'MQTT_PORT', 'INFLUXDB_URL', 'MODBUS_HOST', 'MQTT_ENABLED', 'MQTT_PREFIX', 'MQTT_PASSWORD'):
        monkeypatch.delenv(k)
    again = Config(str(cfg.config_path))
    assert again.modbus.host == before['modbus']['host'] and again.mqtt.topic_prefix == before['mqtt']['topic_prefix']


def test_the_environment_seeds_a_file_without_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv('MQTT_BROKER', 'first-boot')
    monkeypatch.setenv('INFLUXDB_TOKEN', 'env-secret')
    cfg = Config(str(tmp_path / 'config.yaml'))
    cfg.save_yaml_config()
    text = cfg.config_path.read_text()
    assert _doc(cfg)['mqtt']['broker'] == 'first-boot' and 'env-secret' not in text


@pytest.fixture
def own_fields():
    before = dict(cf.USER_FIELDS)
    yield
    cf.set_user_fields(before)


def _field(cat='climate', topic='climate/attic'):
    return {'category': cat, 'unit': '°C', 'topic': topic, 'description': 'Attic', 'counter': False}


def test_the_installations_own_fields_travel_with_a_snapshot(tmp_path, own_fields):
    cfg = tmp_path / 'c'
    st = _store(cfg)
    path = cfg / 'canonical_fields_user.json'
    cf.change_user_fields(path, {'attic_temperature': _field()})
    data = st.build_bundle_bytes()
    _restore(data, tmp_path / 'n')
    cf.set_user_fields({})
    assert cf.load_user_fields(tmp_path / 'n/canonical_fields_user.json') == []
    assert cf.is_canonical('attic_temperature')


def test_a_merge_keeps_where_a_field_is_written_here():
    here = json.dumps({'fields': {'a': _field(topic='climate/here')}}).encode()
    there = json.dumps({'fields': {'a': _field(topic='climate/there'), 'b': _field(topic='climate/b')}}).encode()
    got = json.loads(cf.merge_user_fields(here, there))['fields']
    assert got['a']['topic'] == 'climate/here' and set(got) == {'a', 'b'}
    assert set(json.loads(cf.merge_user_fields(b'broken', there))['fields']) == {'a', 'b'}
    # a full restore: the backup's word, and what was added since stays (templates here use it)
    here = json.dumps({'fields': {'a': _field(topic='climate/here'), 'new': _field(topic='climate/new')}}).encode()
    got = json.loads(cf.merge_user_fields(here, there, incoming_wins=True))['fields']
    assert got['a']['topic'] == 'climate/there' and set(got) == {'a', 'b', 'new'}


def test_a_field_that_could_not_be_stored_is_not_taken(tmp_path, own_fields, monkeypatch):
    monkeypatch.setattr(cf, 'save_user_fields', lambda p: (_ for _ in ()).throw(OSError(28, 'full')))
    with pytest.raises(OSError):
        cf.change_user_fields(tmp_path / 'x.json', {'attic_temperature': _field()})
    assert not cf.is_canonical('attic_temperature')


def _key(store, n, user='admin'):
    return store.add(cred_id=n.encode(), public_key=b'k', sign_count=0, user=user, role='admin', rp_id='h')['id']


def test_a_restore_never_brings_back_a_revoked_passkey(tmp_path):
    cfg = tmp_path / 'c'
    st = _store(cfg)
    live = PasskeyStore(str(cfg / 'passkeys.json'))
    kept, lost = _key(live, 'kept'), _key(live, 'lost')
    data = st.build_bundle_bytes()                          # both are in it
    assert live.delete(lost)
    import io
    import zipfile

    from multibus.lifecycle import snapshots as sn

    def restore():
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            sn.write_bundle_files(z, cfg_dir=cfg, user_tpl_dir=cfg / 'device_templates', replace_config=True,
                                  registers_path_for=lambda d: cfg / 'devices' / d / 'selected_registers.json')
        live.reload()
        return {c['id'] for c in live.list()}
    assert restore() == {kept} and restore() == {kept}      # also the second time
    assert _key(live, 'lost') == lost                       # enrolled again: on purpose
    assert restore() == {kept, lost}


def test_a_pruned_account_is_not_a_revocation(tmp_path):
    live = PasskeyStore(str(tmp_path / 'passkeys.json'))
    kid = _key(live, 'x', user='old')
    live.delete(kid, revoke=False)
    assert 'revoked' not in json.loads((tmp_path / 'passkeys.json').read_text())
