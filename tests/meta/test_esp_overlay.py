# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""docker-compose.esp.yml: the ESP nodes page next to the gateway (ADR-0102)."""
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BASE = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
TEXT = (ROOT / 'docker-compose.esp.yml').read_text(encoding='utf-8')
ESP = yaml.safe_load(TEXT)['services']
NEEDED = sorted(set(re.findall(r'\$\{(\w+):\?', TEXT)))


def test_the_gateway_alone_asks_for_nothing_of_the_nodes_page():
    assert NEEDED == ['ESP_COMPILER_TOKEN', 'ESP_MQTT_PASSWORD', 'ESP_NODE_MQTT_HOST', 'ESP_NODE_MQTT_PASSWORD', 'ESP_PROXY_SECRET']
    assert not re.search(r'\$\{?ESP_', BASE)


def test_what_it_needs_is_in_the_example_and_in_the_steps():
    example = (ROOT / '.env.example').read_text(encoding='utf-8')
    steps = (ROOT / 'docs/install.md').read_text(encoding='utf-8').split('\n## J. ')[1].split('\n## ')[0]
    for name in NEEDED:
        assert f'# {name}=' in example and name in steps, name


def test_the_page_is_not_published_and_the_compiler_is_reached_by_it_alone():
    assert [p.rsplit(':', 1)[1] for p in ESP['mbg-esphome']['ports']] == ['8091']
    assert 'ports' not in ESP['esphome-compiler'] and ESP['esphome-compiler']['networks'] == ['esp-compiler']
    assert [n for n, s in ESP.items() if 'esp-compiler' in s.get('networks', [])] == ['mbg-esphome', 'esphome-compiler']
    assert ESP['esp-proxy']['depends_on'] == {'esp-login-check': {'condition': 'service_completed_successfully'}}


def test_the_proxy_replaces_the_login_headers():
    http = yaml.safe_load((ROOT / 'esp/traefik/nodes.yml').read_text(encoding='utf-8'))['http']
    assert http['middlewares']['mbg-login']['forwardAuth']['authResponseHeaders'] == ['X-Mbg-User', 'X-Mbg-Role']
    assert http['routers']['mbg-nodes']['middlewares'] == ['mbg-login', 'mbg-proxy-secret']
    assert 'middlewares' not in http['routers']['mbg-gateway']


def _accounts(tmp_path, passwd='mbg:x\nha:y\n',  # leak-check: ok (made up)
              conf='allow_anonymous false\n', **env):
    """Run the broker's script with stand-ins for mosquitto_passwd, chown and the image's own start."""
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    for name, body in {'mosquitto_passwd': 'sed -i "/^$3:/d" "$2"; echo "$3:hash-of-$4" >> "$2"', 'chown': ':'}.items():
        (bin_ / name).write_text(f'#!/bin/sh\n{body}\n')
        (bin_ / name).chmod(0o755)
    data = tmp_path / 'data'
    data.mkdir()
    if passwd is not None:
        (data / 'passwd').write_text(passwd)
    (tmp_path / 'mosquitto.conf').write_text(conf)
    start = tmp_path / 'start.sh'
    start.write_text('#!/bin/sh\necho "started: $*"\n')
    start.chmod(0o755)
    script = tmp_path / 's.sh'
    script.write_text((ROOT / 'esp/broker-accounts.sh').read_text().replace('/docker-entrypoint.sh', str(start)))
    r = subprocess.run(['sh', str(script), 'sh', '-c', 'broker'], capture_output=True, text=True, env={
        'PATH': f'{bin_}:{os.environ["PATH"]}', 'MQTT_DATA': str(data), 'MQTT_CONF': str(tmp_path / 'mosquitto.conf'),
        'MQTT_USERNAME': 'mbg', 'ESP_MQTT_USERNAME': 'mbg-esphome', 'ESP_MQTT_PASSWORD': 'p1',
        'ESP_NODE_MQTT_USERNAME': 'mbg-node', 'ESP_NODE_MQTT_PASSWORD': 'p2', **env})
    return r, data


def _rights(text):
    return {b.split('\n')[0]: b.strip().split('\n')[1:] for b in text.split('user ')[1:]}


def test_a_board_reaches_its_own_topics_and_every_other_account_keeps_all(tmp_path):
    r, data = _accounts(tmp_path)
    assert r.returncode == 0 and r.stdout == 'started: sh -c broker\n', r.stderr
    got = _rights((data / 'esp-acl').read_text())
    assert set(got) == {'mbg', 'ha', 'mbg-esphome', 'mbg-node'}
    assert got['mbg'] == got['ha'] == ['topic readwrite #', 'topic read $SYS/#']
    assert got['mbg-esphome'] == ['topic readwrite mbg/nodes/#']
    assert all(re.fullmatch(r'topic (read|write) mbg/nodes/\+/\S+', t) for t in got['mbg-node'])
    assert not [t for t in got['mbg-node'] if t.startswith('topic write') and re.search('cmd|command', t)]
    assert sorted(x.split(':')[0] for x in (data / 'passwd').read_text().split()) == ['ha', 'mbg', 'mbg-esphome', 'mbg-node']
    assert stat.S_IMODE((data / 'esp-acl').stat().st_mode) == 0o600


def test_the_first_start_and_a_shared_account(tmp_path):
    (tmp_path / 'a').mkdir(), (tmp_path / 'b').mkdir()
    r, data = _accounts(tmp_path / 'a', passwd=None)
    assert r.returncode == 0 and 'mbg' in _rights((data / 'esp-acl').read_text())
    r, data = _accounts(tmp_path / 'b', ESP_NODE_MQTT_USERNAME='mbg')
    assert r.returncode == 1 and 'three different accounts' in r.stderr and not (data / 'esp-acl').exists()


@pytest.mark.parametrize('name', ('docs/MANUAL.md', 'docs/MANUAL.ro.md'))
def test_the_manual_says_how_to_start_it(name):
    assert 'docker-compose.esp.yml' in (ROOT / name).read_text(encoding='utf-8')
