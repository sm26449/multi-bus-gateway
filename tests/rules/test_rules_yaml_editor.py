# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The rule editor's YAML view (ADR-0051): one strict loader for rule YAML a
person types (editor and import), a lossless dump, two state-free helpers, no
new write path, `mode`/`enabled` never carried by an editor, and a save that
changes only keys the runtime does not read is still stored."""
import copy
import json

import pytest

from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules import OV
from tests.rules.test_rules_api import _rule_app


# ── the loader and the dump (no gateway) ─────────────────────────────────────

HP = {
    'id': 'warm-pulse', 'label': 'Heat pump · ask 45 °C under 29.5 °C return',
    'target': {'device': 'pv-u1', 'command': 'power_limit'}, 'kind': 'condition', 'layer': 'optimize',
    'when': 'pv-u1.voltage_l1_n < 29.5',
    'release': 'pv-u1.voltage_l1_n > 32 or pv-u1.voltage_l2_n > 48',
    'then': {'params': {'value': 45}}, 'else': None,
    'timing': {'every_s': 10, 'debounce': 3, 'min_interval_s': 300, 'reassert_s': 1800,
               'min_on_s': 1200, 'max_on_s': 3600, 'min_off_s': 900, 'max_starts_per_h': 2},
    'stale_after_s': 120, 'on_stale': 'hold', 'on_disable': 'hold',
}
TRIM = {
    'id': 'cap', 'target': {'device': 'pv-u1', 'command': 'power_limit', 'param': 'value'}, 'kind': 'trim',
    'signal': '100000 + pv-u1.voltage_l1_n', 'signal_unit': 'W under the cap',
    'signal_valid': {'min': -100000, 'max': 100000, 'max_step': 40000},
    'above': 3000, 'below': 0, 'step': 10, 'gain': 0.002, 'min': 20, 'max': 100, 'off_value': 0,
    'timing': {'every_s': 2, 'debounce': 3, 'min_interval_s': 30, 'reassert_s': 120},
}
SCHED = {
    'id': 'noon', 'target': {'device': 'pv-u1', 'command': 'power_limit'}, 'kind': 'schedule',
    'schedule': [{'days': 'Mon-Fri', 'at': '06:00', 'value': 70, 'note': 'kept as it is'},
                 {'days': [6, 7], 'at': '22:00', 'value': None}],
    'description': 'a key the runtime does not read',
}
STEPS_TUNED = dict(copy.deepcopy(OV), normal=None, resume_on_boot=True, step_down_margin=0.5,
                   timing=dict(OV['timing'], boot_wait_s=60, urgent_retries=2, step_down_hold_s=90))


@pytest.mark.parametrize('rule', [OV, HP, TRIM, SCHED, STEPS_TUNED], ids=['steps', 'condition', 'trim', 'schedule', 'tuned'])
def test_a_dumped_rule_loads_back_as_it_was_without_mode_and_enabled(rule):
    from multibus.control.rules_yaml import dump_rule, load_text
    text = dump_rule(dict(rule, mode='armed', enabled=False))
    assert 'mode:' not in text and 'enabled:' not in text
    assert load_text(text) == {k: v for k, v in rule.items() if k not in ('mode', 'enabled')}
    assert '°C' in dump_rule(HP)                       # unicode stays readable, not \xb0


def test_what_a_person_types_is_read_as_typed():
    from multibus.control.rules_yaml import load_text
    r = load_text("id: x\nschedule:\n  - {days: all, at: 22:00, value: 1}\n  - {days: all, at: 06:30, value: 2}\n"
                  "label: on\nnote: yes\nflag: true\nother: False\non_stale: '80'\n")
    assert [e['at'] for e in r['schedule']] == ['22:00', '06:30']          # never 1320
    assert r['label'] == 'on' and r['note'] == 'yes'                      # YAML 1.1 booleans are words here
    assert r['flag'] is True and r['other'] is False
    assert r['on_stale'] == 80                                            # a fail-closed value is a number


@pytest.mark.parametrize('text,needle', [
    ('', 'empty'),
    ('   \n', 'empty'),
    ('id: x\n  bad: [', 'line'),
    ('3', 'a rule'),
    ('- {id: a}\n- {id: b}\n', 'one rule'),
    ('rules: [{id: a}, {id: b}]', 'one rule'),
    ('id: x\nbase: &b {value: 1}\nthen: *b\n', 'anchors'),
    ('id: x\nlabel: ' + 'a' * 110_000 + '\n', 'too large'),
])
def test_the_loader_refuses_with_a_reason(text, needle):
    from multibus.control.rules_yaml import RuleYamlError, load_text
    with pytest.raises(RuleYamlError) as e:
        load_text(text)
    assert needle in str(e.value)


def test_one_rule_is_accepted_in_the_shapes_an_export_gives():
    from multibus.control.rules_yaml import load_text
    assert load_text("id: a\nkind: steps\n") == {'id': 'a', 'kind': 'steps'}
    assert load_text("- {id: a}\n") == {'id': 'a'}
    assert load_text("# exported\nrules:\n- {id: a}\n") == {'id': 'a'}


def test_a_syntax_error_says_where():
    from multibus.control.rules_yaml import RuleYamlError, load_text
    with pytest.raises(RuleYamlError) as e:
        load_text("id: x\nwhen: a < 1\n  then: [\n")
    assert e.value.line == 3 and e.value.column >= 1


# ── the two helpers over the API ─────────────────────────────────────────────

def _audit_paths(tmp_path):
    out = []
    for line in (tmp_path / "audit.jsonl").read_text().splitlines():
        if line.strip():
            out.append(json.loads(line).get('action', ''))
    return out


@needs_tc
def test_load_keeps_the_id_and_never_changes_mode_or_enabled(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    body = {k: v for k, v in OV.items() if k not in ('mode', 'enabled')}
    import yaml
    text = yaml.safe_dump(dict(body, mode='armed', enabled=True), sort_keys=False)
    # equal to what the rule has: dropped, the rule comes back without them
    r = client.post("/api/rules/yaml/load", json={'yaml': text, 'id': 'ov-inv1'})
    assert r.status_code == 200, r.text
    assert 'mode' not in r.json()['rule'] and 'enabled' not in r.json()['rule']
    # different: refused, said on the field
    for over in ({'mode': 'shadow'}, {'enabled': False}):
        r = client.post("/api/rules/yaml/load", json={'yaml': yaml.safe_dump(dict(body, **over)), 'id': 'ov-inv1'})
        assert r.status_code == 422 and "rule's page" in r.text, r.text
    # a rule cannot be renamed here
    r = client.post("/api/rules/yaml/load", json={'yaml': yaml.safe_dump(dict(body, id='ov-inv2')), 'id': 'ov-inv1'})
    assert r.status_code == 422 and 'id' in r.json()['detail'].get('fields', {}), r.text
    # a missing id is the rule's own
    r = client.post("/api/rules/yaml/load", json={'yaml': yaml.safe_dump({k: v for k, v in body.items() if k != 'id'}), 'id': 'ov-inv1'})
    assert r.status_code == 200 and r.json()['rule']['id'] == 'ov-inv1'
    # a new rule (no id given): only shadow/enabled may be written in it
    r = client.post("/api/rules/yaml/load", json={'yaml': yaml.safe_dump(dict(body, id='new-one', mode='armed'))})
    assert r.status_code == 422 and "rule's page" in r.text
    r = client.post("/api/rules/yaml/load", json={'yaml': yaml.safe_dump(dict(body, id='new-one', mode='shadow'))})
    assert r.status_code == 200 and 'mode' not in r.json()['rule']
    # the loader's refusals arrive with the line
    r = client.post("/api/rules/yaml/load", json={'yaml': "id: x\nwhen: [\n"})
    assert r.status_code == 422 and r.json()['detail']['line'] >= 1


@needs_tc
def test_dump_and_load_change_nothing_and_are_not_audited(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    before = (tmp_path / "rules.yaml").read_text()
    n = len(_audit_paths(tmp_path))
    d = client.post("/api/rules/yaml/dump", json={'rule': dict(OV, mode='armed')})
    assert d.status_code == 200 and 'mode:' not in d.json()['yaml'] and 'id: ov-inv1' in d.json()['yaml']
    assert client.post("/api/rules/yaml/dump", json={'rule': [1]}).status_code == 422
    assert client.post("/api/rules/yaml/load", json={'yaml': d.json()['yaml'], 'id': 'ov-inv1'}).status_code == 200
    assert (tmp_path / "rules.yaml").read_text() == before
    assert len(_audit_paths(tmp_path)) == n


@needs_tc
def test_the_helpers_need_a_login(tmp_path):
    from starlette.testclient import TestClient
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    anon = TestClient(app, raise_server_exceptions=False)
    assert anon.post("/api/rules/yaml/load", json={'yaml': 'id: a'}).status_code == 401
    assert anon.post("/api/rules/yaml/dump", json={'rule': {'id': 'a'}}).status_code == 401


@needs_tc
def test_import_reads_times_as_typed_and_refuses_aliases(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    text = ("rules:\n- id: late\n  target: {device: pv-u1, command: power_limit}\n  kind: schedule\n"
            "  params: {revert_s: 0}\n  schedule:\n  - {days: all, at: 06:00, value: 70}\n"
            "  - {days: all, at: 22:00, value: 100}\n")
    d = client.post("/api/rules/import", json={'yaml': text}).json()
    assert d['rules'][0]['status'] == 'new', d                      # 22:00 is a time, not 1320
    r = client.post("/api/rules/import", json={'yaml': "rules:\n- &a {id: a}\n- *a\n"})
    assert r.status_code == 422 and 'anchors' in r.text


# ── the save stores what changed, even what the runtime does not read ────────

@needs_tc
def test_a_change_to_a_key_the_runtime_does_not_read_is_stored_without_a_state_reset(tmp_path):
    import yaml
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    st = rt.states[('ov-inv1', 'pv-u1')]
    body = {k: v for k, v in OV.items() if k not in ('mode', 'enabled')}
    # the dry run (the editor's Check) says it would update
    w = client.put("/api/rules/ov-inv1?dry_run=true", json=dict(body, description='why this rule'))
    assert w.status_code == 200 and w.json()['would'] == 'update', w.text
    r = client.put("/api/rules/ov-inv1", json=dict(body, description='why this rule'))
    assert r.status_code == 200, r.text
    stored = {x['id']: x for x in yaml.safe_load((tmp_path / "rules.yaml").read_text())['rules']}
    assert stored['ov-inv1']['description'] == 'why this rule'
    assert rt.raw['ov-inv1']['description'] == 'why this rule'
    assert rt.states[('ov-inv1', 'pv-u1')] is st                       # the live step is kept
    assert rt.rules['ov-inv1'].mode == 'armed'
    assert 'rule updated' in _audit_paths(tmp_path)
    # the same body again: nothing to store, nothing audited
    n = _audit_paths(tmp_path).count('rule updated')
    w = client.put("/api/rules/ov-inv1?dry_run=true", json=dict(body, description='why this rule'))
    assert w.json()['would'] == 'unchanged'
    assert client.put("/api/rules/ov-inv1", json=dict(body, description='why this rule')).status_code == 200
    assert _audit_paths(tmp_path).count('rule updated') == n


@needs_tc
def test_check_is_the_save_itself_an_armed_rules_command_cannot_move(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    body = {k: v for k, v in OV.items() if k not in ('mode', 'enabled')}
    w = client.put("/api/rules/ov-inv1?dry_run=true", json=dict(body, kind='trim', signal='pv-u1.voltage_l1_n',
                                                               above=1, below=0, step=1, min=0, max=100))
    assert w.status_code == 422 and 'armed' in w.text, w.text
    assert rt.rules['ov-inv1'].kind == 'steps'


@needs_tc
def test_a_new_rule_without_mode_or_enabled_is_written_shadow_and_enabled(tmp_path):
    import yaml
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    body = {k: v for k, v in OV.items() if k not in ('mode', 'enabled')}
    r = client.post("/api/rules", json=dict(body, id='ov-new'))
    assert r.status_code == 200, r.text
    stored = {x['id']: x for x in yaml.safe_load((tmp_path / "rules.yaml").read_text())['rules']}
    assert stored['ov-new']['mode'] == 'shadow' and stored['ov-new']['enabled'] is True


# ── second review (ADR-0051): export, audit, types ───────────────────────────

def test_only_what_json_holds_reaches_a_rule():
    from multibus.control.rules_yaml import RuleYamlError, load_text
    for text, needle in (("id: a\nsince: 2026-11-16\n", 'date'), ("id: a\ns: !!set {x, y}\n", 'set'),
                         ("id: a\nb: !!binary aGk=\n", 'bytes')):
        with pytest.raises(RuleYamlError) as e:
            load_text(text)
        assert needle in str(e.value) and 'quotes' in str(e.value)


@needs_tc
def test_an_export_imports_back_as_it_was(tmp_path):
    import yaml
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    body = {k: v for k, v in OV.items() if k not in ('mode', 'enabled')}
    assert client.put("/api/rules/ov-inv1", json=dict(body, label='1e-05', description='+.5')).status_code == 200
    text = client.get("/api/rules/export?ids=ov-inv1").text
    from multibus.control.rules_yaml import load_many
    back = load_many(text)[0]
    assert back['label'] == '1e-05' and back['description'] == '+.5'          # text stays text
    assert back == yaml.safe_load(text)['rules'][0]                           # either loader reads the same


@needs_tc
def test_a_rule_called_yaml_is_still_audited(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    assert client.post("/api/rules", json=dict(OV, id='yaml')).status_code == 200
    assert client.post("/api/rules/yaml/enable", json={'enabled': False}).status_code == 200
    assert any(a == 'POST /api/rules/yaml/enable' for a in _audit_paths(tmp_path)), _audit_paths(tmp_path)[-5:]
    assert not any(a.startswith('POST /api/rules/yaml/load') for a in _audit_paths(tmp_path))
