# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The comments of the code are in English. Words in quotes are examples and may be in any language."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RO = re.compile('[ăâîșțşţĂÂÎȘȚŞŢ]')
QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'|`[^`]*`')
# what these lines explain is the Romanian word itself
ABOUT_RO = {'ui/js/app-find.js', 'ui/js/app-help.js'}


def _comments():
    for folder, ext, mark in (('multibus', 'py', '#'), ('tests', 'py', '#'), ('ui/js', 'js', '//'), ('tools/e2e', 'mjs', '//')):
        for p in sorted((ROOT / folder).rglob(f'*.{ext}')):
            name = p.relative_to(ROOT).as_posix()
            if name in ABOUT_RO:
                continue
            for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
                _code, found, said = QUOTED.sub('', line).partition(mark)
                if found and RO.search(said):
                    yield f'{name}:{n}: {line.strip()[:120]}'


def test_the_comments_are_in_english():
    assert not list(_comments())
