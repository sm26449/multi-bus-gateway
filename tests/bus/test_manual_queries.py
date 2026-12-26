# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Manual queries read the table and the type that were asked for, within what the device answers
(CX-BUS-01/02/03, QUERY-BATCH-MS-1)."""
import struct
from types import SimpleNamespace

import pytest

from multibus.codec.register_parser import RegisterParser, known_data_type
from multibus.core.protocols import known_register_type
from multibus.devices.multi_source import MultiSourceClient
from multibus.transports.modbus.modbus_client import ModbusClient


class Wire:
    """One device: its words and bits by address, at most ``cap`` words an answer."""

    def __init__(self, words=None, bits=None, cap=125, **config):
        self.words, self.bits, self.cap, self.asked = words or {}, bits or {}, cap, []
        self.config = SimpleNamespace(max_gap=10, illegal_registers=[], **config)

    def read_registers(self, address, count, register_type='holding', stop_event=None):
        self.asked.append((register_type, address, count))
        if count > self.cap:
            return None
        return [self.words.get(address + i, 0) for i in range(count)]

    def read_bits(self, address, count, register_type='coil', stop_event=None):
        self.asked.append((register_type, address, count))
        return [self.bits.get((register_type, address + i), False) for i in range(count)]

    def last_read_error(self):
        return 'exception_3'


def client(wire, max_read=0):
    mc = ModbusClient.__new__(ModbusClient)
    mc.connection, mc.parser, mc.max_read, mc.setup = wire, RegisterParser('big'), max_read, None
    mc.registers, mc.pollers = [], []
    return mc


@pytest.fixture
def ask(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config

    def make(mc):
        cfg = write_config(tmp_path)
        mc.publish_callback, mc.connected, mc.disconnect = None, True, lambda: None
        app, _ = create_api(cfg, mc, None, None, devices=[(d, mc) for d in cfg.devices])
        return TestClient(app)
    return make


@pytest.mark.parametrize('table', ['coil', 'discrete'])
def test_a_bit_is_read_from_its_own_table(ask, table):
    wire = Wire(words={10: 37}, bits={(table, 10): True, (table, 12): False})
    c = ask(client(wire))
    row = {'address': 10, 'data_type': 'uint16', 'register_type': table}
    got = c.post('/api/query/register', json=row).json()
    assert got['value'] is True and got['register_type'] == table
    got = c.post('/api/query/batch', json={'registers': [row, {**row, 'address': 12}]}).json()
    assert got['values'] == {'10': True, '12': False}
    assert all(t == table for t, _a, _n in wire.asked)


@pytest.mark.parametrize('spelling', ['double', 'float64', 'Float 64', 'real64'])
def test_a_double_is_four_words_however_it_is_spelled(ask, spelling):
    wire = Wire(words=dict(enumerate(struct.unpack('>4H', struct.pack('>d', 1.0)))))
    c = ask(client(wire))
    assert c.post('/api/query/register', json={'address': 0, 'data_type': spelling}).json()['value'] == 1.0
    assert c.post('/api/query/batch', json={'registers': [{'address': 0, 'data_type': spelling}]}).json()['values'] == {'0': 1.0}
    assert {n for _t, _a, n in wire.asked} == {4}


@pytest.mark.parametrize('wrong', [{'data_type': 'flaot'}, {'register_type': 'holdings?'}, {'data_type': 'string:0'}])
def test_an_unknown_name_is_refused_before_the_bus(ask, wrong):
    wire = Wire()
    c = ask(client(wire))
    assert c.post('/api/query/register', json={'address': 1, **wrong}).status_code == 422
    assert c.post('/api/query/batch', json={'registers': [{'address': 1, **wrong}]}).status_code == 422
    assert wire.asked == []


def test_a_batch_keeps_to_what_the_meter_answers(ask):
    words = {3517 + 4 * i + 3: i + 1 for i in range(3)}
    wire = Wire(words=words, cap=11)
    rows = [{'address': a, 'data_type': 'int64'} for a in (3517, 3521, 3525)]
    got = ask(client(wire, max_read=11)).post('/api/query/batch', json={'registers': rows}).json()
    assert got['values'] == {'3517': 1, '3521': 2, '3525': 3} and 'failed' not in got
    assert max(n for _t, _a, n in wire.asked) <= 11


def test_a_batch_says_what_was_not_read(ask):
    wire = Wire(words={1: 5}, cap=1)
    wire.config.illegal_registers = [40]
    rows = [{'address': 1, 'data_type': 'uint16'}, {'address': 20, 'data_type': 'uint32'}, {'address': 40, 'data_type': 'uint16'}]
    got = ask(client(wire)).post('/api/query/batch', json={'registers': rows}).json()
    assert got['values'] == {'1': 5}
    assert got['failed'] == {'20': 'exception_3', '40': 'on the illegal-register skip-list'}


def test_a_unit_read_two_ways_answers_a_batch():
    wire = Wire(words={1: 5})
    tap = SimpleNamespace(publish_callback=None)
    poll = client(wire)
    unit = MultiSourceClient('m', [(SimpleNamespace(id='tap', stale_after_s=0), tap),
                                   (SimpleNamespace(id='poll', stale_after_s=0), poll)])
    assert unit.read_registers_batch([{'address': 1, 'data_type': 'uint16'}], {}) == {1: 5}
    only = MultiSourceClient('m', [(SimpleNamespace(id='tap', stale_after_s=0), tap)])
    assert only.read_registers_batch([{'address': 1}]) == {}


def test_the_names_that_are_known():
    assert [known_register_type(x) for x in (None, 'HR', 'fc4', '1', 'discrete input')] == [
        'holding', 'holding', 'input', 'coil', 'discrete']
    assert [known_data_type(x) for x in (None, 'FLOAT', 'u32', 'string:7', 'float64')] == [
        'float', 'float', 'uint32', 'string:7', 'float64']
