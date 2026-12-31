# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The relay boards and the EV chargers, from their makers' documents: what each command puts on the
wire, and that a coil is read back as a coil (CMD-COIL-1)."""
import pytest

from multibus.catalog.device_template import TemplateRegistry
from multibus.control.commands import normalize_params, parse_command_def, run_command


class Wire:
    """A device with its four tables apart, as Modbus has them."""

    def __init__(self, **words):
        self.coils, self.words, self.frames, self.reads = {}, dict(words.get('words') or {}), [], []
        self.stuck = words.get('stuck', False)

    def read_bits(self, address, count, register_type='coil', stop_event=None):
        self.reads.append((register_type, address, count))
        return [bool(self.coils.get(address + i)) for i in range(count)]

    def read_registers(self, address, count, register_type='holding', stop_event=None):
        assert register_type in ('holding', 'input'), 'bits are not words'
        self.reads.append((register_type, address, count))
        return [self.words.get(address + i, 0) for i in range(count)]

    def write(self, address, register_type='holding', values=None, coils=None, **kw):
        self.frames.append((register_type, address, list(coils if register_type == 'coil' else values)))
        if register_type == 'coil' and not self.stuck:
            for a in range(8) if address == 0xFF else [address]:
                self.coils[a] = coils[0]
        for i, v in enumerate(values or []):
            self.words[address + i] = v
        return True, None


@pytest.fixture(scope='module')
def templates():
    return TemplateRegistry()


def run(templates, tid, name, wire, **params):
    t = templates.get(tid)
    cmd = parse_command_def(name, t.commands[name])
    return run_command(cmd, normalize_params(cmd, params), wire, {r.name: r for r in t.registers},
                       sleep=lambda s: None, max_read=t.protocol.get('max_registers_per_read', 0))


@pytest.mark.parametrize('tid', ['waveshare_relay_8ch', 'waveshare_relay_8ch_di'])
def test_a_relay_is_switched_and_read_back_as_a_coil(templates, tid):
    w = Wire(words={2: 0})                                 # holding 2 says 0 whatever the relay does
    got = run(templates, tid, 'relay_3', w, value=1)
    assert got['status'] == 'success', got
    assert w.frames == [('coil', 2, [True])] and w.reads[-1] == ('coil', 2, 1)
    assert run(templates, tid, 'relay_3', Wire(stuck=True), value=1)['status'] == 'mismatch'


def test_a_relay_and_an_input_are_one_or_zero_and_a_rule_may_count_with_them(templates):
    """BITS-NUM-1: the poll gives 1 and 0, and a save refused them as text."""
    from types import SimpleNamespace
    from multibus.devices import text_inputs
    from multibus.codec.register_parser import RegisterParser
    from multibus.core.config import SelectedRegister
    from multibus.transports.modbus.modbus_client import RegisterPoller
    w = Wire()
    w.coils[0] = True                                       # relay 1 and, in this wire, input 1
    w.config = None
    rows = [SelectedRegister(address=r.address, name=r.name, label=r.label, unit='', data_type=r.data_type, poll_group='fast', enum=r.enum, register_type=r.register_type)
            for r in templates.get('waveshare_relay_8ch_di').registers if r.register_type in ('coil', 'discrete')]
    rows.append(SelectedRegister(address=9, name='plain', label='', unit='', data_type='uint16', poll_group='fast', register_type='coil'))
    got = RegisterPoller('fast', 2, rows, w, RegisterParser('big'), lambda *a: None)._poll_registers()
    said = {v['register'].name: v['value'] for v in got.values()}
    assert (said['input_1'], said['input_2'], said['relay_1'], said['relay_2'], said['plain']) == (1, 0, 1, 0, 0)

    def config(protocol):
        dev = SimpleNamespace(connection=SimpleNamespace(protocol=protocol))
        return SimpleNamespace(get_device=lambda _id: dev, unit_registers=lambda _d, shared=False: rows, load_calculated=lambda _id: [])
    ask = 'state_is(io.input_1, "Triggered")'
    assert text_inputs.text_reads(config('tcp'), 'io.input_1 + io.relay_1') == [] and 'is a number' in text_inputs.state_problems(config('tcp'), ask)[0]
    # a listen-only tap says the words
    assert text_inputs.text_reads(config('rtu_tap'), 'io.input_1') == ['io.input_1'] and not text_inputs.state_problems(config('rtu_tap'), ask)


def test_all_off_is_one_frame_and_checks_every_relay(templates):
    w = Wire()
    w.coils = {i: True for i in range(8)}
    got = run(templates, 'waveshare_relay_8ch', 'all_off', w)
    assert got['status'] == 'success' and w.frames == [('coil', 0xFF, [False])] and w.reads[-1] == ('coil', 0, 8)


def test_the_boards_are_never_asked_for_more_than_eight(templates):
    for tid in ('waveshare_relay_8ch', 'waveshare_relay_8ch_di'):
        t = templates.get(tid)
        assert t.protocol['max_registers_per_read'] == 8
        assert not [r for r in t.registers if r.address in (0x2000, 0x4000)]      # line settings and address: not here


@pytest.mark.parametrize('amps,frames', [
    (16, [('holding', 299, [16]), ('holding', 337, [0])]),
    (0, [('holding', 299, [6]), ('holding', 337, [1])]),
    (5, [('holding', 299, [6]), ('holding', 337, [1])])])
def test_go_e_charges_at_a_current_or_pauses(templates, amps, frames):
    w = Wire()
    assert run(templates, 'go_e_charger', 'charge_at', w, value=amps)['status'] == 'success' and w.frames == frames
    assert not [r for r in templates.get('go_e_charger').registers if r.address == 300]     # the one kept in flash


@pytest.mark.parametrize('amps,words', [(16, [0, 16000]), (3, [0, 0])])
def test_terra_ac_takes_milliamperes_and_shows_them_elsewhere(templates, amps, words):
    w = Wire(words={0x4022: words[0], 0x4023: words[1]})
    got = run(templates, 'abb_terra_ac', 'charge_at', w, value=amps)
    assert got['status'] == 'success' and w.frames == [('holding', 0x4100, words)]
    assert not [r for r in w.reads if r[1] >= 0x4100]                                       # it cannot be read


def test_a_charger_at_pause_is_off(templates):
    from multibus.control.commands import turns_on
    for tid in ('go_e_charger', 'abb_terra_ac'):
        cmd = parse_command_def('charge_at', templates.get(tid).commands['charge_at'])
        assert turns_on(cmd, {'value': 6}) is True and turns_on(cmd, {'value': 0}) is False and turns_on(cmd, {'value': 5}) is False
        assert cmd.safe == {'value': 0}
