# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What is published about the built-in maps is what the gateway runs (CX-TPL-05/06/07)."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from multibus.catalog.device_template import validate_template

ROOT = Path(__file__).resolve().parents[2]


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_map_that_converts_differently_has_a_new_version():
    tv = _tool('template_versions')
    bad = tv.problems(tv.current(), json.loads(tv.LOCK.read_text()))
    assert not bad, 'python tools/template_versions.py --write, after raising the version where asked: ' + repr(bad)


def test_the_lock_tells_a_unit_from_a_label():
    tv = _tool('template_versions')
    t = json.loads((ROOT / 'multibus/device_templates/abb_b21.json').read_text())['device_template']
    was = {'b': {'version': '1', 'digest': tv.digest(t)}}
    named, scaled = copy.deepcopy(t), copy.deepcopy(t)
    named['registers'][0].update(label='other', description='other')
    scaled['registers'][0]['scale'] = 12345
    assert tv.digest(named) == tv.digest(t)
    now = {'b': {'version': '1', 'digest': tv.digest(scaled)}}
    assert tv.problems(now, was)['b'][1] is False                       # --write refuses it
    now['b']['version'] = '2'
    assert tv.problems(now, was)['b'][1] is True


def test_the_published_catalog_is_the_one_the_maps_generate(tmp_path, monkeypatch):
    gen = _tool('gen_device_catalog')
    out = tmp_path / 'catalog.out'
    monkeypatch.setattr(gen, 'OUT', str(out))
    gen.main()
    assert out.read_text() == (ROOT / 'docs/device-catalog.md').read_text(), 'run python tools/gen_device_catalog.py'


@pytest.mark.parametrize('key,hint', [('sentinels', "'nan'"), ('datatype', "'data_type'"), ('zzz', '')])
def test_a_key_nothing_reads_is_said(key, hint):
    row = {'address': 1, 'name': 'a', 'data_type': 'uint16', key: [65535], '_remark': 'kept quiet'}
    t = {'device_template': {'id': 'x1', 'name': 'X', 'registers': [row]}}
    errs = [e for e in validate_template(t) if 'unknown key' in e]
    assert len(errs) == 1 and repr(key) in errs[0] and hint in errs[0]
    assert validate_template(t, extras=False) == []                     # a file on disk still loads
