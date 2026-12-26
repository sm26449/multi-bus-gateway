# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Add Device, nothing answered: what to look at is said, in both languages, from the gateway's own code."""
import json
import re
from pathlib import Path

import pytest

from multibus.commissioning import preview as P
from multibus.core import why

UI = Path(__file__).resolve().parents[2] / 'ui'


def _texts(lang):
    return json.loads((UI / 'languages' / f'{lang}.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('lang', ['en', 'ro'])
def test_every_check_and_every_reason_has_its_words(lang):
    model = (UI / 'js/adddev-model.js').read_text(encoding='utf-8')
    body = model[model.index('const WIRES'):model.index('const checkPassed')]
    page = (UI / 'js/app-preview.js').read_text(encoding='utf-8')
    said = set(re.findall(r"pv\.chk\.(\w+)", page)) - {'title'}
    codes = set(why.TEXTS) | {'listen', 'serial', 'bridge', 'tcp', 'http', 'mqtt', 'can'}
    named = set(re.findall(r"'(\w+)'", body)) - codes
    # 'busy' is a reason and a check
    assert named | {'busy'} == said
    texts = _texts(lang)
    assert all(texts.get(f'pv.chk.{n}') for n in said)
    assert all(texts.get(f'why.{c}') for c in why.TEXTS)


class _Src:
    connection = None
    http = {'url': 'http://192.0.2.9/x'}


def _plan(kind='modbus', serial=False, mode='poll', **conn):
    return P.Plan(kind=kind, mode=mode, transport='own', key='', where='w', template=None, rows=[], intervals={},
                  conn=conn, dev=None, src=_Src(), seconds=5, max_requests=5, listen_s=5, line={'serial': serial})


@pytest.mark.parametrize('plan, kind', [
    (_plan(protocol='tcp', host='192.0.2.1'), 'tcp'), (_plan(protocol='rtu', serial_port='/dev/ttyUSB0', serial=True), 'serial'),
    (_plan(protocol='rtu-tcp', host='192.0.2.1', serial=True), 'bridge'), (_plan(kind='can', protocol='can'), 'can'),
    (_plan(kind='tap', protocol='rtu_tap', serial_port='/dev/ttyUSB0', serial=True), 'serial'),
    (_plan(kind='http', protocol='http'), 'http'), (_plan(kind='mqtt', protocol='mqtt'), 'mqtt')])
def test_what_the_connection_is_made_of(plan, kind):
    assert P.line_kind(plan) == kind
    assert P.Job(plan).view()['line_kind'] == kind and P.Job(plan).view()['why'] is None


def test_a_listener_says_its_port_or_the_silence():
    assert P._unheard(why.reason('port_missing', where='/dev/ttyUSB0'), _plan()).code == 'port_missing'
    assert P._unheard('', _plan()).code == 'silent'
