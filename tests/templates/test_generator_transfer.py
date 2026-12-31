# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""generator_transfer_esp and the board's own words (multi-bus-gateway-esphome, examples/generator-transfer).

The numbers and the payloads are a contract between two repositories; the other half is that repository's
tests/test_generator_transfer.py."""
import json
from pathlib import Path

import multibus
from multibus.catalog.device_template import parse_template, validate_template

RAW = json.loads((Path(multibus.__file__).parent / 'device_templates' / 'generator_transfer_esp.json').read_text())
T = RAW['device_template']
ROWS = {r['name']: r for r in T['registers']}
# what the board publishes on <topic>/state, as it is written there
SAID = {"state": 9, "fault": 0, "grid_ok": 0, "grid_side": 0, "gen_side": 1, "gen_ok": 1, "gen_alarm": 0, "auto": 1,
        "inputs": 1, "run": 1, "horn": 0, "blocked": 0, "test": 0, "starts": 3, "warning": 0}


def test_it_is_valid_and_reads_all_the_board_says():
    assert validate_template(RAW) == []
    assert {r['json_path'] for r in T['registers']} == set(SAID)
    assert {r['topic'] for r in T['registers']} == {'~/state'}
    assert T['protocol']['availability'] == {'topic': '~/status', 'online': 'online', 'offline': 'offline'}


def test_the_numbers_mean_what_the_board_means():
    assert [ROWS['transfer_state']['enum'][str(n)] for n in range(14)] == [
        'starting up', 'off', 'on grid', 'grid lost', 'starting generator', 'waiting to start again', 'warming up',
        'opening grid side', 'closing generator side', 'on generator', 'opening generator side', 'cooling down', 'test run', 'fault']
    assert [ROWS['fault']['enum'][str(n)] for n in range(12)] == [
        'none', 'generator did not start', 'generator reports a fault', 'generator stopped under load', 'grid contactor did not open',
        'generator contactor did not close', 'generator contactor did not open', 'both contactors read closed',
        'generator contactor not proven open', 'inputs not readable', 'grid contactor did not close', 'relays not reachable']


def payloads(command, value):
    return [ROWS[w['register']]['write_payload'].replace('${value}', str(value)) for w in T['commands'][command]['writes']]


def test_the_commands_say_what_the_board_listens_to():
    assert payloads('test', 1) == ['test 1'] and payloads('test', 0) == ['test 0']
    assert payloads('block', 1) == ['block 1'] and payloads('block', 0) == ['block 0']
    assert payloads('reset', 0) == ['reset'] and payloads('silence', 0) == ['silence']
    assert {r['write_topic'] for r in T['registers'] if r.get('write_topic')} == {'~/cmd'}


def test_no_command_moves_a_contactor_and_each_is_read_back():
    assert set(T['commands']) == {'test', 'block', 'reset', 'silence'}
    for name, c in T['commands'].items():
        assert c['verify'], name
        assert c.get('confirm') or name == 'silence'
    assert {g['read'] for g in T['commands']['test']['guard']} == {'fault', 'transfer_state'}
    assert 'commands' in parse_template(RAW).to_dict()['device_template']
