# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0092: a map nobody tried on a device says so, reads gently, and commands nothing."""
import json
from pathlib import Path

import pytest

from multibus.catalog.canonical_fields import canonical_unit_for
from multibus.catalog.device_kind import KINDS
from multibus.catalog.device_template import extra_errors, parse_template, template_transport, validate_template
from multibus.list_filters import FilterError, filter_templates

DIR = Path(__file__).resolve().parents[2] / 'multibus' / 'device_templates'
ALL = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in sorted(DIR.glob('*.json'))}
PREVIEW = {k: v['device_template'] for k, v in ALL.items() if v['device_template'].get('maturity') == 'preview'}
# made before ADR-0092, from the maker's document: their commands are tried by hand first, their note says so
WITH_COMMANDS = {'abb_terra_ac', 'generator_transfer_esp', 'go_e_charger', 'waveshare_relay_8ch', 'waveshare_relay_8ch_di'}


def test_there_are_some():
    assert len(PREVIEW) >= 50


@pytest.mark.parametrize('tid', PREVIEW)
def test_a_preview_is_whole_and_says_what_it_is(tid):
    t = PREVIEW[tid]
    assert t['id'] == tid and validate_template(ALL[tid]) == [] and extra_errors(ALL[tid]) == []
    first = (t.get('notes') or [{}])[0]
    assert first.get('level') == 'warning' and ('not yet' in first['text'].lower() or 'untested' in first['text'].lower())
    assert t.get('kind') in KINDS and t.get('vendor') and t.get('source_document')
    assert str(t['version']).startswith('0.')
    assert parse_template(ALL[tid]).summary()['maturity'] == 'preview'
    assert parse_template(ALL[tid]).to_dict()['device_template']['maturity'] == 'preview'


@pytest.mark.parametrize('tid', sorted(set(PREVIEW) - WITH_COMMANDS))
def test_a_preview_writes_nothing(tid):
    t = PREVIEW[tid]
    assert not any(t.get(k) for k in ('commands', 'setup', 'rules', 'channels'))
    for r in t['registers']:
        assert str(r.get('access', 'RD')).upper() in ('RD', 'R', 'RO') and 'write_min' not in r and 'write_max' not in r, r['name']


@pytest.mark.parametrize('tid', [k for k in PREVIEW if 'http' in str((PREVIEW[k].get('source_document')))])
def test_it_names_where_the_registers_come_from(tid):
    assert 'http' in PREVIEW[tid]['source_document']


# what a unit of the dictionary may also be read in: the same quantity
SAME = {'Wh': {'Wh', 'kWh', 'MWh'}, 'W': {'W', 'kW'}, 'VA': {'VA', 'kVA'}, 'var': {'var', 'kvar'}, 'varh': {'varh', 'kvarh', 'Mvarh'}, 'VAh': {'VAh', 'kVAh', 'MVAh'}}


@pytest.mark.parametrize('tid', PREVIEW)
def test_a_canonical_name_has_its_quantity(tid):
    for r in PREVIEW[tid]['registers']:
        unit = canonical_unit_for(r['name'])
        if not unit or r.get('enum'):
            continue
        base = next((v for v in SAME.values() if unit in v), {unit})
        assert r.get('unit', '') in base, f"{r['name']}: {r.get('unit')!r}, the dictionary says {unit!r}"


@pytest.mark.parametrize('tid', PREVIEW)
def test_no_two_rows_share_a_register_by_accident(tid):
    """A 32-bit row and one inside it: one of the two addresses is wrong, unless a row says it is the same word."""
    t = PREVIEW[tid]
    if template_transport(parse_template(ALL[tid])) != 'modbus':
        return
    size = lambda r: (4 if '64' in r['data_type'] or r['data_type'] == 'double' else 2 if '32' in r['data_type'] or r['data_type'] == 'float'  # noqa: E731
                      else int(r['data_type'].split(':')[1]) if r['data_type'].startswith('string:') else 1)
    rows = sorted(((r.get('register_type', 'holding'), r['address'], r['address'] + size(r), r['name']) for r in t['registers']))
    for a, b in zip(rows, rows[1:]):
        assert a[0] != b[0] or a[2] <= b[1], f'{a[3]} at {a[1]} runs into {b[3]} at {b[1]}'


def test_the_list_can_be_asked_for_the_tried_ones():
    rows = [({'id': 'a', 'maturity': 'preview'}, 'meter'), ({'id': 'b'}, 'meter')]
    assert [s['id'] for s in filter_templates(rows, maturity='preview')] == ['a']
    assert [s['id'] for s in filter_templates(rows, maturity='tried')] == ['b']
    with pytest.raises(FilterError):
        filter_templates(rows, maturity='maybe')


def test_an_unknown_word_is_refused_on_save():
    d = json.loads(json.dumps(ALL['eastron_sdm230']))
    d['device_template']['maturity'] = 'beta'
    assert any('maturity' in e for e in extra_errors(d))
