# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a new user copies from the docs works, and every file says whose it is (CX-PUB-01…06, CX-SEC-05)."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = (ROOT / 'docs/install.md').read_text(encoding='utf-8')


def _section(letter):
    return re.search(rf'^## {letter}\. .*?(?=^## )', INSTALL, re.M | re.S).group(0)


def test_no_install_command_asks_for_an_old_image():
    blocks = '\n'.join(re.findall(r'```bash\n(.*?)```', INSTALL, re.S))
    assert not re.search(r'MBG_VERSION=\d|multi-bus-gateway(?:-serial-bridge)?:\d', blocks)


@pytest.mark.parametrize('letter', ['A', 'B'])
def test_the_secrets_are_set_before_compose_asks_for_them(letter):
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    assert re.search(r'\$\{\w+:\?', compose)                                   # it refuses without them
    part = _section(letter)
    first = min(part.index(x) for x in ('docker compose pull', 'docker compose build') if x in part)
    assert part.index('cp .env.example .env') < part.index('for v in MQTT_PASSWORD') < first


def test_the_service_user_is_not_asked_to_write_what_root_owns():
    assert 'sudo -u mbg python' not in INSTALL and 'sudo -u mbg venv' not in INSTALL


def test_a_document_a_shipped_file_names_is_there():
    gone = []
    for p in [*(ROOT / 'config').rglob('*.yaml'), *(ROOT / 'multibus/device_templates').glob('*.json')]:
        gone += [(p.name, d) for d in re.findall(r'docs/[\w./-]+\.md', p.read_text(encoding='utf-8'))
                 if not (ROOT / d).exists()]
    assert not gone


def test_every_file_of_ours_carries_the_notice():
    skip = ('node_modules', 'vendor', 'fixtures', '__pycache__', 'golden', '.venv')
    bare = []
    for top in ('main.py', 'multibus', 'ui', 'tests', 'tools'):
        base = ROOT / top
        for p in ([base] if base.is_file() else base.rglob('*')):
            if p.suffix not in ('.py', '.js', '.mjs', '.sh', '.css') or any(s in p.parts for s in skip):
                continue
            if not p.is_symlink() and p.stat().st_size and not re.search(r'AGPL|GNU Affero', p.read_text(encoding='utf-8')):
                bare.append(str(p.relative_to(ROOT)))
    assert not bare, bare


def test_release_notes_are_of_exactly_that_version():
    tool = ROOT / 'tools/release/export_public.py'
    if not tool.exists():
        pytest.skip('the export tool is not part of this tree')
    spec = importlib.util.spec_from_file_location('export_public_for_notes', tool)
    x = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = x                  # its dataclasses look themselves up
    spec.loader.exec_module(x)
    log = '# C\n\n## 3.101.0-rc1 — a\n\nfirst\n\n## 3.101.0 — b\n\nfinal\n\n## [3.100.1]\n\nold\n'
    assert x.release_notes('3.101.0', log) == 'final' and x.release_notes('3.101.0-rc1', log) == 'first'
    assert x.release_notes('3.100.1', log) == 'old'
    assert x.release_notes('3.101', log) == x.release_notes('3.100', log) == ''
    assert x.source_version('a = 1\n__version__ = "3.101.0"\n') == '3.101.0'
