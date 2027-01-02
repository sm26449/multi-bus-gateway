# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The backup holds everything a person configures, and arms nothing (ADR-0077)."""
import ast
import io
import json
import re
import zipfile
from pathlib import Path

import pytest
import yaml

from multibus.lifecycle import bundle_stores as bs
from multibus.lifecycle import snapshots as sn
from tests.devices.test_devices_api import make_app, needs_tc

ROOT = Path(__file__).resolve().parents[2]
_FILE = re.compile(r'[A-Za-z0-9_.*-]+\.(json|jsonl|ya?ml|pem|der|key|crt)')

# named in the code and not a store of its own: the directory of the table it lies in, or
# where it is when that is not the configuration directory
INSIDE = {'ui.crt': 'certs/*', 'ui.key': 'certs/*', 'server_cert.der': 'opcua/*', 'server_key.pem': 'opcua/*',
          'index.json': 'snapshots/*', 'lkg.json': 'snapshots/*'}
ELSEWHERE = {'en.json': 'ui/languages/, shipped with the program', 'manifest.json': 'in the backup itself', 'modbus_data.json': 'docs/, shipped with the program'}


def _names_in_code():
    """Every file name written as a text in the gateway's code, with where it is."""
    out = {}
    for p in [ROOT / 'main.py', *sorted((ROOT / 'multibus').rglob('*.py'))]:
        if p.name == 'bundle_stores.py':
            continue
        for node in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
            text = None
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
            elif isinstance(node, ast.JoinedStr):            # f'pq_state_{x}.json'
                text = ''.join(v.value if isinstance(v, ast.Constant) else '*' for v in node.values)
            name = (text or '').rsplit('/', 1)[-1]
            if text and len(text) < 80 and _FILE.fullmatch(name) and re.search(r'\w', name.rsplit('.', 1)[0]):
                out.setdefault(name, str(p.relative_to(ROOT)))
    return out


def _known(name):
    if name in ELSEWHERE or bs.store_of(name):
        return True
    patterns = [s.pattern for s in bs.STORES]
    return INSIDE.get(name) in patterns or any(name == p.rsplit('/', 1)[-1] for p in patterns)


def test_every_file_the_gateway_names_is_in_the_table():
    """A new store: say in bundle_stores.STORES whether the backup holds it, and if not why."""
    unknown = {n: where for n, where in _names_in_code().items() if not _known(n)}
    assert unknown == {}


def test_what_is_left_out_says_why():
    for s in bs.STORES:
        assert s.export in ('yes', 'secrets', 'no') and s.what
    left = {x['file'] for x in bs.not_included(False)}
    assert {'passkeys.json', 'service_tokens.json'} <= left and 'rules.yaml' not in left
    assert 'passkeys.json' not in {x['file'] for x in bs.not_included(True)}


def test_the_snapshots_hold_what_the_table_says():
    held = set(sn.BUNDLE_EXTRAS) | {'virtual_meters.yaml', 'config.yaml', 'selected_registers.json'}
    table = {s.pattern for s in bs.STORES if s.snapshot and '/' not in s.pattern}
    assert held == table


# ── the export and its import ────────────────────────────────────────────────

RULE = {'id': 'night', 'label': 'Night', 'kind': 'steps', 'signal': 'battery-bank.power', 'stale_after_s': 60,
        'target': {'device': 'battery-bank', 'command': 'power_limit', 'param': 'value'},
        'steps': [{'at': 253, 'value': 60, 'label': 'High'}], 'release_below': 250, 'normal': {'value': 100},
        'enabled': True, 'mode': 'armed'}
SEQ = {'id': 'start', 'steps': [{'wait_s': 5}]}


def _app(tmp_path):
    return make_app(tmp_path)[1]


def _zip(**files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for n, text in files.items():
            z.writestr(n.replace('__', '/', 1).replace('_yaml', '.yaml').replace('_json', '.json'), text)
    return buf.getvalue()


def _rules(*rules):
    return yaml.safe_dump({'rules': list(rules)})


def _seqs(*seqs):
    return yaml.safe_dump({'sequences': list(seqs)})


def _plan(tmp_path, data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return bs.ControlPlan(z, tmp_path)


def test_the_rule_of_these_tests_is_a_rule():
    from multibus.control.rules import validate_rule_def
    assert validate_rule_def(RULE) == []


@needs_tc
def test_the_export_holds_the_rules_in_shadow_and_the_sequences(tmp_path):
    client = _app(tmp_path)
    (tmp_path / 'rules.yaml').write_text(_rules(RULE))
    (tmp_path / 'sequences.yaml').write_text(_seqs(SEQ))
    (tmp_path / 'mqtt_discovery.json').write_text('{"enabled": false, "ignored": ["a"], "rules": []}')
    r = client.get('/api/config/export')
    z = zipfile.ZipFile(io.BytesIO(r.content))
    got = yaml.safe_load(z.read('control/rules.yaml'))['rules']
    assert got == [{**RULE, 'mode': 'shadow'}]
    assert yaml.safe_load(z.read('control/sequences.yaml'))['sequences'] == [SEQ]
    assert json.loads(z.read('mqtt_discovery.json'))['ignored'] == ['a']
    # an older version writes these two names over the live files
    assert not {'rules.yaml', 'sequences.yaml'} & set(z.namelist())
    m = json.loads(z.read('manifest.json'))
    assert m['backup_version'] == 2 and m['armed_rules'] == ['night'] and m['unreadable'] == []
    assert 'service_tokens.json' in {x['file'] for x in m['not_included']}
    assert 'X-Backup-Left-Out' not in r.headers


@needs_tc
def test_a_file_that_cannot_be_read_is_named_not_silently_missing(tmp_path):
    client = _app(tmp_path)
    (tmp_path / 'rules.yaml').write_text('rules: [')
    r = client.get('/api/config/export')
    assert r.headers['X-Backup-Left-Out'] == 'rules.yaml'
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert 'control/rules.yaml' not in z.namelist()
    assert json.loads(z.read('manifest.json'))['unreadable'] == ['rules.yaml']


@needs_tc
def test_a_backup_comes_back_on_an_empty_gateway_with_its_rules_in_shadow(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir(), b.mkdir()
    src = _app(a)
    (a / 'rules.yaml').write_text(_rules(RULE))
    (a / 'sequences.yaml').write_text(_seqs(SEQ))
    data = src.get('/api/config/export').content
    dst = _app(b)
    dry = dst.post('/api/config/import?dry_run=true', content=data).json()
    assert dry['rules']['added'] == ['night'] and dry['rules']['were_armed'] == ['night']
    assert not (b / 'rules.yaml').exists()
    r = dst.post('/api/config/import', content=data)
    assert r.status_code == 200, r.text
    assert r.json()['sequences']['added'] == ['start']
    assert yaml.safe_load((b / 'rules.yaml').read_text())['rules'][0]['mode'] == 'shadow'
    assert yaml.safe_load((b / 'sequences.yaml').read_text())['sequences'] == [SEQ]


@needs_tc
def test_an_old_backup_leaves_the_rules_and_says_it_holds_none(tmp_path):
    client = _app(tmp_path)
    before = _rules(RULE)
    (tmp_path / 'rules.yaml').write_text(before)
    old = _zip(manifest_json='{"backup_version": 1}', config_yaml='mqtt: {enabled: false}\n')
    r = client.post('/api/config/import', content=old)
    assert r.status_code == 200, r.text
    assert r.json()['rules']['in_backup'] is False and r.json()['rules']['here'] == 1
    assert (tmp_path / 'rules.yaml').read_text() == before


@pytest.mark.parametrize('name', ['control__rules_yaml', 'rules_yaml'])
def test_an_armed_rule_is_never_replaced_and_none_arrives_armed(tmp_path, name):
    """'rules.yaml': a downloaded restore point given to the import wrote it as it was, armed."""
    (tmp_path / 'rules.yaml').write_text(_rules(RULE, {**RULE, 'id': 'mine'}, {**RULE, 'id': 'shadowed', 'mode': 'shadow'}))
    other = {**RULE, 'release_below': 240}
    p = _plan(tmp_path, _zip(**{name: _rules(other, {**other, 'id': 'shadowed'}, {**other, 'id': 'new'})}))
    assert (p.rules['kept_armed'], p.rules['replaced'], p.rules['added']) == (['night'], ['shadowed'], ['new'])
    got = {r['id']: r for r in yaml.safe_load(p.files['rules.yaml'])['rules']}
    assert got['night'] == RULE and got['mine'] == {**RULE, 'id': 'mine'}
    assert got['shadowed']['mode'] == got['new']['mode'] == 'shadow'
    assert got['shadowed']['release_below'] == 240


def test_the_same_backup_twice_changes_nothing(tmp_path):
    (tmp_path / 'rules.yaml').write_text(_rules(RULE))
    p = _plan(tmp_path, _zip(control__rules_yaml=_rules({**RULE, 'mode': 'shadow'})))
    assert p.rules['same'] == ['night'] and p.files == {}


def test_what_a_save_refuses_is_left_out_and_named(tmp_path):
    bad = {**RULE, 'id': 'bad', 'signal': 'power +'}
    p = _plan(tmp_path, _zip(control__rules_yaml=_rules(bad, RULE, RULE),
                             control__sequences_yaml=_seqs({'id': 'x', 'steps': []}, SEQ)))
    assert [x['id'] for x in p.rules['refused']] == ['bad', 'night'] and p.rules['added'] == ['night']
    assert [x['id'] for x in p.sequences['refused']] == ['x'] and p.sequences['added'] == ['start']


def test_a_sequence_that_is_here_is_not_replaced(tmp_path):
    """It has no shadow: the other steps could be run at once."""
    (tmp_path / 'sequences.yaml').write_text(_seqs(SEQ))
    p = _plan(tmp_path, _zip(control__sequences_yaml=_seqs({**SEQ, 'steps': [{'wait_s': 99}]})))
    assert (p.sequences['kept'], p.sequences['replaced'], p.files) == (['start'], [], {})


QUICK = {'id': 'charge', 'label': 'Charge now', 'order': 0,
         'target': {'device': 'gx', 'command': 'ess_setpoint', 'params': {'value': 3000}}}


@needs_tc
def test_the_quick_actions_are_in_the_backup_and_an_import_presses_none(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir(), b.mkdir()
    src = _app(a)
    (a / 'quick_actions.yaml').write_text(yaml.safe_dump({'quick_actions': [QUICK]}))
    data = src.get('/api/config/export').content
    dst = _app(b)
    r = dst.post('/api/config/import', content=data)
    assert r.status_code == 200 and r.json()['quick_actions']['added'] == ['charge'], r.text
    row = dst.get('/api/quick-actions').json()['quick_actions'][0]
    # its device is not here: it stays, says why, and nothing was sent
    assert row['state'] == 'idle' and row['last'] is None and row['problem']['code'] == 'no_device'


def test_a_quick_action_that_is_here_is_not_replaced_and_a_broken_one_is_named(tmp_path):
    (tmp_path / 'quick_actions.yaml').write_text(yaml.safe_dump({'quick_actions': [QUICK]}))
    other = {**QUICK, 'target': {**QUICK['target'], 'params': {'value': 9}}}
    p = _plan(tmp_path, _zip(**{'control__quick_actions_yaml': yaml.safe_dump({'quick_actions': [other, {'id': 'x'}]})}))
    assert (p.quick_actions['kept'], p.files) == (['charge'], {})
    assert [x['id'] for x in p.quick_actions['refused']] == ['x']


def test_the_same_quick_action_is_said_to_be_the_same(tmp_path):
    (tmp_path / 'quick_actions.yaml').write_text(yaml.safe_dump({'quick_actions': [QUICK]}))
    p = _plan(tmp_path, _zip(**{'control__quick_actions_yaml': yaml.safe_dump({'quick_actions': [QUICK]})}))
    assert (p.quick_actions['same'], p.quick_actions['kept'], p.files) == (['charge'], [], {})


def test_a_restore_point_with_a_broken_quick_action_is_refused(tmp_path):
    good, bad = (_zip(**{'quick_actions_yaml': yaml.safe_dump({'quick_actions': [x]})}) for x in (QUICK, {**QUICK, 'color': '#f00'}))
    with zipfile.ZipFile(io.BytesIO(good)) as z:
        assert sn.validate_bundle(z) == []
    with zipfile.ZipFile(io.BytesIO(bad)) as z:
        assert any('quick_actions.yaml[0]: color' in e for e in sn.validate_bundle(z))


@pytest.mark.parametrize('signal', [5, ['a'], {'a': 1}])
def test_a_rule_with_a_value_of_the_wrong_kind_is_named(tmp_path, signal):
    p = _plan(tmp_path, _zip(control__rules_yaml=_rules({**RULE, 'id': 'odd', 'signal': signal}, RULE)))
    assert [x['id'] for x in p.rules['refused']] == ['odd'] and p.rules['added'] == ['night']


@needs_tc
def test_a_damaged_finder_file_stops_an_import_not_a_restore(tmp_path):
    data = _zip(manifest_json='{}', config_yaml='mqtt: {enabled: false}\n', mqtt_discovery_json='')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert sn.validate_bundle(z) == []
    r = _app(tmp_path).post('/api/config/import', content=data)
    assert r.status_code == 422 and 'mqtt_discovery.json' in r.text
    assert not (tmp_path / 'mqtt_discovery.json').exists()


def test_a_rule_reads_devices_that_are_only_in_the_backup(tmp_path, monkeypatch):
    from multibus.core import expressions
    monkeypatch.setattr(expressions, '_device_ids', lambda: ['meter'])
    assert _plan(tmp_path, _zip(control__rules_yaml=_rules(RULE))).rules['added'] == ['night']


def test_nothing_is_added_to_a_file_that_cannot_be_read(tmp_path):
    (tmp_path / 'rules.yaml').write_text('rules: [')
    with pytest.raises(ValueError, match='rules.yaml here cannot be read'):
        _plan(tmp_path, _zip(control__rules_yaml=_rules(RULE)))
    assert _plan(tmp_path, _zip(manifest_json='{}')).files == {}


def test_the_mqtt_finder_keeps_what_is_only_here():
    got = json.loads(bs.merge_mqtt_finder(
        b'{"enabled": true, "ignored": ["a"], "rules": [{"id": "r1", "topic": "x"}, {"id": "r2"}]}',
        b'{"enabled": false, "ignored": ["b", "a"], "rules": [{"id": "r1", "topic": "y"}]}'))
    assert got == {'enabled': False, 'ignored': ['a', 'b'], 'rules': [{'id': 'r1', 'topic': 'y'}, {'id': 'r2'}]}
    assert bs.finder_errors(b'[]') and bs.finder_errors(b'{') and not bs.finder_errors(b'{}')
