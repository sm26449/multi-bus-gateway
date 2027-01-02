# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A restore names the devices that go on with the settings from before (outside audit 2027-01, F20).

A kept device keeps its client until the gateway restarts (ADR-0042); the answer used to say only
that a restart "may be needed", and "for new devices", which are the ones started at once."""
import pytest

from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _app
from tests.config.test_reload_reconcile import _bundle, _doc
from tests.devices.test_devices_api import needs_tc


@pytest.fixture
def plant(tmp_path):
    cfg, app, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2), 'pv-u2': _Inverter(sf=-2)})
    cfg.save_yaml_config()
    return cfg, app, client


def _import(client, doc, query=''):
    r = client.post('/api/config/import' + query, content=_bundle(doc))
    assert r.status_code == 200, r.text
    return r.json()


def _move(doc):
    doc['endpoints'][0]['groups'][0]['sources'][1]['host'] = '192.0.2.77'


def _ids(rows):
    return sorted(x['id'] for x in rows)


@needs_tc
def test_an_import_that_changes_nothing_names_nobody(plant):
    cfg, _app_, client = plant
    out = _import(client, _doc(cfg))
    assert out['restart_devices'] == [] and out['primary_changed'] is False
    assert client.get('/api/status').json()['restart_devices'] == []


@needs_tc
def test_a_moved_connection_is_named_until_the_old_one_is_back(plant):
    cfg, _app_, client = plant
    before, moved = _doc(cfg), _doc(cfg)
    _move(moved)
    out = _import(client, moved)
    assert _ids(out['restart_devices']) == ['pv-u1', 'pv-u2']
    assert all(x['name'] for x in out['restart_devices'])
    assert _ids(client.get('/api/status').json()['restart_devices']) == ['pv-u1', 'pv-u2']
    # a second import of the same: they still run on what they were started with
    assert _ids(_import(client, moved)['restart_devices']) == ['pv-u1', 'pv-u2']
    # …and the settings they were started with are theirs again
    assert _import(client, before)['restart_devices'] == []


@needs_tc
def test_changed_measurements_are_named_too(plant):
    cfg, _app_, client = plant
    import io
    import json
    import zipfile
    buf = io.BytesIO(_bundle(_doc(cfg)))
    with zipfile.ZipFile(buf, 'a') as z:
        z.writestr('devices/pv-u1/sources/sunspec/selected_registers.json', json.dumps({'registers': [
            {'address': 40083, 'name': 'only_this', 'label': 'Only this', 'unit': 'W', 'data_type': 'int16', 'poll_group': 'normal'}]}))
    r = client.post('/api/config/import', content=buf.getvalue())
    assert r.status_code == 200, r.text
    assert _ids(r.json()['restart_devices']) == ['pv-u1'], r.json()


@needs_tc
def test_a_new_device_is_started_and_not_named(plant):
    cfg, _app_, client = plant
    doc = _doc(cfg)
    doc['endpoints'][0]['groups'][0]['units'] = [1, 2, 3]
    assert 'pv-u3' not in _ids(_import(client, doc)['restart_devices'])


@needs_tc
def test_a_restore_point_answers_the_same(plant):
    cfg, _app_, client = plant
    moved = _doc(cfg)
    _move(moved)
    _import(client, moved)
    sid = next(s['id'] for s in client.get('/api/config/snapshots').json()['snapshots'] if 'import' in str(s))
    r = client.post(f'/api/config/snapshots/{sid}/restore')
    assert r.status_code == 200, r.text
    assert r.json()['restart_devices'] == [] and r.json()['primary_changed'] is False
