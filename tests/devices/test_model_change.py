# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Another model on a device: its measurements are read at once (live audit B, H1)."""
import json
import pathlib
from types import SimpleNamespace

import pytest

from multibus.catalog import device_template as dt
from multibus.devices.device_seed import seed_row, seeded_rows
from multibus.devices.model_change import change_model, commands_of_model
from tests.devices.test_device_patch import _app, _patch, _raw, _tag, needs_tc


def _tpl(tid):
    return dt.load_template(str(dt.BUILTIN_DIR / f"{tid}.json"), builtin=True)


OLD, NEW = _tpl('eastron_sdm630'), _tpl('eastron_sdm120')


def _file(**row_over):
    rows = [seed_row(r) for r in seeded_rows(OLD)]
    for r in rows:
        if r['name'] in row_over:
            r.update(row_over[r['name']])
    return {'registers': rows, 'poll_groups': {n: dict(g) for n, g in OLD.poll_groups.items()}}


def _common():
    have = {r.name for r in NEW.registers}
    return next(r['name'] for r in _file()['registers'] if r['name'] in have)


def test_the_new_map_decides_how_a_value_is_read_and_the_operator_keeps_the_rest():
    name = _common()
    want = seed_row(next(r for r in NEW.registers if r.name == name))
    data = _file(**{name: {'address': 9999, 'register_type': 'holding', 'data_type': 'int16', 'scale': 0.5,
                           'label': 'Mine', 'thresholds': {'high': 5},
                           'mqtt': {'enabled': False, 'topic': 'my/topic'}}})
    after, said = change_model(data, OLD, NEW)
    row = next(r for r in after['registers'] if r['name'] == name)
    for k in ('address', 'register_type', 'data_type', 'scale', 'unit'):
        assert row[k] == want[k], k
    assert row['label'] == 'Mine' and row['thresholds'] == {'high': 5}
    assert row['mqtt'] == {'enabled': False, 'topic': 'my/topic'}
    names = [r['name'] for r in after['registers']]
    assert len(names) == len(set(names)) == said['kept'] + said['new']
    assert set(names) <= {r.name for r in NEW.registers}
    assert {r.name for r in seeded_rows(NEW)} <= set(names)
    assert said['gone'] == len(said['gone_values']) > 0


def test_a_label_nobody_changed_is_the_new_maps():
    name = _common()
    new = SimpleNamespace(registers=[SimpleNamespace(**{**vars(r), 'label': 'New label'}) if r.name == name else r
                                     for r in NEW.registers], calculated=[], poll_groups={})
    after, _ = change_model(_file(), OLD, new)
    assert next(r for r in after['registers'] if r['name'] == name)['label'] == 'New label'


def test_an_interval_the_operator_tuned_stays_and_another_is_the_new_models():
    old = SimpleNamespace(registers=OLD.registers, calculated=[], poll_groups={'normal': {'interval': 5}, 'slow': {'interval': 60}})
    new = SimpleNamespace(registers=NEW.registers, calculated=[], poll_groups={'normal': {'interval': 7}, 'slow': {'interval': 90}})
    data = {**_file(), 'poll_groups': {'normal': {'interval': 2}, 'slow': {'interval': 60}}}
    after, _ = change_model(data, old, new)
    assert after['poll_groups']['normal']['interval'] == 2 and after['poll_groups']['slow']['interval'] == 90


def test_the_old_models_formulas_go_and_the_operators_stay():
    f = lambda n, e: SimpleNamespace(name=n, expr=e, to_dict=lambda: {'name': n, 'expr': e})   # noqa: E731
    old = SimpleNamespace(registers=[], calculated=[f('shipped', 'a'), f('tuned', 'b')], poll_groups={})
    new = SimpleNamespace(registers=[], calculated=[f('fresh', 'z')], poll_groups={})
    data = {'registers': [], 'calculated': [{'name': 'shipped', 'expr': 'a'}, {'name': 'tuned', 'expr': 'b*2'},
                                            {'name': 'mine', 'expr': 'c'}]}
    after, said = change_model(data, old, new)
    assert [c['name'] for c in after['calculated']] == ['tuned', 'mine', 'fresh']
    assert said['calculated'] == {'kept': 2, 'new': 1, 'gone': 1} and said['lost'] == ['shipped']


def test_a_command_the_new_model_does_not_have_does_not_stay_on():
    new = old = SimpleNamespace(commands={'both': {}})
    binds, off, on = commands_of_model([{'name': 'both'}, {'name': 'old_only', 'safe': {'value': 0}},
                                        {'name': 'own', 'writes': [{'address': 1}]}, {'name': 'was_off', 'enabled': False}], new, old)
    assert off == ['old_only', 'own'] and on == ['both']
    assert binds[1] == {'name': 'old_only', 'safe': {'value': 0}, 'enabled': False}
    assert commands_of_model([{'name': 'x'}], None)[1] == ['x']


def test_a_command_whose_number_means_something_else_does_not_stay_on():
    tpl = lambda **p: SimpleNamespace(commands={'power_limit': {'params': {'value': p}}})   # noqa: E731
    pct, watts = tpl(unit='%', min=0, max=100), tpl(unit='W', min=0, max=5000)
    assert commands_of_model([{'name': 'power_limit'}], watts, pct)[1:] == (['power_limit'], [])
    assert commands_of_model([{'name': 'power_limit'}], tpl(unit='%', min=0, max=100, label='x'), pct)[1:] == ([], ['power_limit'])


def test_limits_in_the_old_unit_do_not_judge_the_new_one():
    name = _common()
    new = SimpleNamespace(registers=[SimpleNamespace(**{**vars(r), 'unit': 'kX'}) if r.name == name else r
                                     for r in NEW.registers], calculated=[], poll_groups={})
    data = _file(**{name: {'valid_max': 300, 'thresholds': {'high': 253}, 'ui_show_on_dashboard': True}})
    r = next(x for x in change_model(data, OLD, new)[0]['registers'] if x['name'] == name)
    assert 'thresholds' not in r and 'valid_max' not in r and r['ui_show_on_dashboard'] is True


# ── over the API ────────────────────────────────────────────────────────────

def _stored(cfg, did='inv1'):
    p = pathlib.Path(cfg.device_registers_path(did))
    return json.loads(p.read_text()) if p.exists() else None


def _seeded(cfg):
    data = _file()
    p = pathlib.Path(cfg.device_registers_path('inv1'))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    return data


@needs_tc
@pytest.mark.parametrize('how', ['patch', 'put'])
def test_after_save_the_device_reads_the_new_model(tmp_path, how):
    cfg, client = _app(tmp_path)
    before = _seeded(cfg)
    dry = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, query='?dry_run=true').json()
    m = dry['model']
    assert m['kept'] > 0 and m['gone'] == len(m['gone_values']) > 0 and m['used_by'] == []
    assert _stored(cfg) == before, 'a dry run stores nothing'
    if how == 'patch':
        res = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, tag=_tag(client, 'inv1'))
    else:
        res = client.put('/api/devices/inv1', json={'template': 'eastron_sdm120'})
    assert res.status_code == 200, res.text
    assert res.json()['model'] == m
    want = {r.name: seed_row(r) for r in NEW.registers}
    rows = _stored(cfg)['registers']
    assert len(rows) == m['kept'] + m['new']
    assert all((r['address'], r['register_type']) == (want[r['name']]['address'], want[r['name']]['register_type'])
               for r in rows)
    ch = client.get('/api/devices/inv1/template-changes').json()
    assert not ch['pending'] and ch['reading'] == []


@needs_tc
def test_what_uses_a_value_that_goes_is_named(tmp_path):
    cfg, client = _app(tmp_path)
    data = _seeded(cfg)
    m = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, query='?dry_run=true').json()['model']
    gone, stays = m['gone_values'][0]['name'], next(r['name'] for r in data['registers']
                                                    if r['name'] not in {g['name'] for g in m['gone_values']})
    data['calculated'] = [{'name': 'mine', 'expr': f'{gone} * 2'}, {'name': 'fine', 'expr': stays}]
    data['energy_fields'] = [{'name': gone, 'label': 'x'}]
    pathlib.Path(cfg.device_registers_path('inv1')).write_text(json.dumps(data))
    other = pathlib.Path(cfg.device_registers_path('em2'))
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text(json.dumps({'registers': [], 'calculated': [{'name': 'c', 'expr': f'inv1.{gone} + inv1.{stays}'}]}))
    cfg.energy_overview = {'grid': {'device': 'inv1', 'power': gone, 'positive_is': 'import'}}
    used = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, query='?dry_run=true').json()['model']['used_by']
    assert {(u['type'], u['id'], u['of']) for u in used} == {
        ('calculated', 'inv1', gone), ('calculated', 'em2', gone), ('energy_fields', 'inv1', gone),
        ('energy_overview', 'grid', gone)}


@needs_tc
def test_an_entry_that_cannot_be_stored_leaves_the_selection_as_it_was(tmp_path, monkeypatch):
    cfg, client = _app(tmp_path)
    before = _seeded(cfg)

    def broken(raw):
        raise ValueError('no')
    monkeypatch.setattr(cfg, 'upsert_raw_device', broken)
    res = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, tag=_tag(client, 'inv1'))
    assert res.status_code == 422
    assert _stored(cfg) == before and _raw(cfg, 'inv1')['template'] == 'eastron_sdm630'


@needs_tc
def test_the_old_models_command_is_off_in_the_same_write(tmp_path):
    cfg, client = _app(tmp_path)
    raw = {**_raw(cfg, 'inv1'), 'commands': [{'name': 'old_one', 'enabled': True}]}
    cfg.upsert_raw_device(raw)
    dry = _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, query='?dry_run=true').json()
    assert dry['model']['commands_off'] == ['old_one']
    assert not any(c['field'] == 'commands' for c in dry['changes'])
    assert _patch(client, 'inv1', {'model': {'template': 'eastron_sdm120'}}, tag=_tag(client, 'inv1')).status_code == 200
    assert _raw(cfg, 'inv1')['commands'] == [{'name': 'old_one', 'enabled': False}]
