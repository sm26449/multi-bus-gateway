# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A bridge kind's words live in its file; the page says them in its language."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_kind_is_said_in_both_languages():
    en, ro = (json.loads((ROOT / 'ui' / 'languages' / f'{lg}.json').read_text(encoding='utf-8')) for lg in ('en', 'ro'))
    kinds = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT / 'multibus' / 'bridge_types').glob('*.json'))]
    want = {}
    for k in kinds:
        want[f"bridges.type.{k['id']}.desc"] = k['description']
        want.update({f"bridges.type.{k['id']}.setup{i}": s for i, s in enumerate(k['setup'], 1)})
    # English is the file's own text: a step added or reworded there must be carried here
    assert {key: en.get(key) for key in want} == want
    assert not [key for key in want if ro.get(key, want[key]) == want[key]]
    assert not [key for key in en if key.startswith('bridges.type.') and key not in want]
