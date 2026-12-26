#!/usr/bin/env python3
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One version of a built-in device map means one set of numbers (CX-TPL-07).

Whatever changes what a map reads or how it is turned into a value (addresses, decoding, units,
what is selected, calculated fields, commands) needs a new ``version``; a label or a description
does not. ``tests/fixtures/template_versions.json`` holds, per map, the version and a digest of
that part; ``tests/templates/test_template_versions.py`` compares.

    python tools/template_versions.py           # say what differs
    python tools/template_versions.py --write   # record it — refused where only the meaning changed
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'tests' / 'fixtures' / 'template_versions.json'
WORDS = {'label', 'description', 'icon', 'category'}          # read by people, not by the decoder


def _meaning(row):
    return {k: v for k, v in row.items() if k not in WORDS}


def digest(t: dict) -> str:
    part = {'protocol': t.get('protocol'), 'poll_groups': t.get('poll_groups'), 'commands': t.get('commands'),
            'setup': t.get('setup'), 'components': t.get('components'),
            'registers': [_meaning(r) for r in t.get('registers') or []],
            'calculated': [_meaning(c) for c in t.get('calculated') or []]}
    return hashlib.sha256(json.dumps(part, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def current() -> dict:
    out = {}
    for p in sorted((ROOT / 'multibus' / 'device_templates').glob('*.json')):
        t = json.loads(p.read_text(encoding='utf-8'))['device_template']
        out[t['id']] = {'version': str(t.get('version')), 'digest': digest(t)}
    return out


def problems(now: dict, locked: dict) -> dict:
    """{map id: (what is wrong, whether --write settles it)}"""
    out = {}
    for tid, n in now.items():
        was = locked.get(tid)
        if was is None:
            out[tid] = ('new, not recorded yet', True)
        elif was['digest'] != n['digest'] and was['version'] == n['version']:
            out[tid] = (f"reads or converts differently under the same version {n['version']}: raise `version`", False)
        elif was != n:
            out[tid] = (f"version {was['version']} → {n['version']}, not recorded yet", True)
    out.update({tid: ('gone, still recorded', True) for tid in locked if tid not in now})
    return out


if __name__ == '__main__':
    now, locked = current(), json.loads(LOCK.read_text()) if LOCK.exists() else {}
    bad = problems(now, locked)
    for tid, (why, _ok) in bad.items():
        print(f'{tid}: {why}')
    if '--write' in sys.argv[1:] and all(ok for _w, ok in bad.values()):
        LOCK.write_text(json.dumps(now, indent=1, sort_keys=True) + '\n')
        print(f'recorded {len(now)} maps')
        bad = {}
    sys.exit(1 if bad else 0)
