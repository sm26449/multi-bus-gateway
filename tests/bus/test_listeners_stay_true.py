# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What listens on someone else's bus: it never drives a line, it notices a bridge that died, and
only what a slave answered or took becomes a value (AUD-ACQ-1, 2, 5, 9, 10)."""
import errno
import socket

import pytest

from multibus.transports.listening import notice_a_dead_peer, open_quiet_serial
from multibus.transports.modbus import rtu_tap
from multibus.vendors import seplos_v2
from tests.bus.test_rtu_tap import adu, make_pair, reg, req_read, resp_read


def heard(port, unit, *registers):
    got = {}
    r, c = make_pair(port, unit=unit, registers=registers)
    c.publish_callback = lambda g, data: got.update({e['register'].name: e['value'] for e in data.values()})
    return r, c, got


def write6(unit, addr, value):
    return adu(bytes([unit, 6, addr >> 8, addr & 0xFF, value >> 8, value & 0xFF]))


# ── the port and the socket ──────────────────────────────────────────────────

def test_both_lines_are_low_before_the_port_opens(monkeypatch):
    serial = pytest.importorskip('serial')
    seen = []

    class Port:
        rts = dtr = True

        def __init__(self, port=None, **kw):
            assert port is None, 'a port given to the constructor opens at once, both lines up'

        def open(self):
            seen.append((self.port, self.rts, self.dtr))
    monkeypatch.setattr(serial, 'Serial', Port)
    open_quiet_serial('/dev/null-q', baudrate=9600, parity='N', stopbits=1, bytesize=8, timeout=0.05)
    assert seen == [('/dev/null-q', False, False)]


def test_a_real_pseudo_terminal_still_opens():
    """A port without modem lines (a PTY, some on-board UARTs) refuses RTS: it is opened all the same."""
    pytest.importorskip('serial')
    import os
    import pty
    master, slave = pty.openpty()
    try:
        s = open_quiet_serial(os.ttyname(slave), baudrate=9600, parity='N', stopbits=1, bytesize=8, timeout=1)
        os.write(master, b'abc')
        assert s.read(3) == b'abc'
        s.close()
    finally:
        os.close(master)
        os.close(slave)


def test_the_kernel_is_asked_to_notice_a_dead_bridge():
    a = socket.socket()
    try:
        notice_a_dead_peer(a)
        assert a.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)
        if hasattr(socket, 'TCP_KEEPIDLE'):
            assert a.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE) == 30
    finally:
        a.close()
    notice_a_dead_peer(object())                       # not a socket: no harm


class _Gone:
    """The kernel gave the connection up: recv raises the class a quiet bus raises too."""

    def __init__(self, *errors):
        self.errors = list(errors)

    def recv(self, n):
        raise self.errors.pop(0)


@pytest.mark.parametrize('make', [
    lambda s: _with(rtu_tap._TcpSource('192.0.2.1', 7001), s),
    lambda s: _with(seplos_v2._TcpPort.__new__(seplos_v2._TcpPort), s)])
def test_a_connection_the_kernel_gave_up_is_not_a_quiet_bus(make):
    src = make(_Gone(socket.timeout('timed out'), OSError(errno.ETIMEDOUT, 'Connection timed out')))
    assert src.read(64) == b''                         # quiet
    with pytest.raises(OSError):
        src.read(64)                                   # gone: the reader connects again


def _with(src, sock):
    src._sock = sock
    return src


# ── what is a value ──────────────────────────────────────────────────────────

@pytest.mark.parametrize('sf,want', [(0xFFFF, 23.1), (0xFFFE, 2.31), (1, 2310)])
def test_a_scale_factor_is_read_with_its_sign(sf, want):
    r, c, got = heard('/l1', 1, reg(100, 'V', scale_from='V_SF'), reg(101, 'V_SF', 'int16'))
    r._on_frame(req_read(1, 3, 100, 2), now=1.0)
    r._on_frame(resp_read(1, 3, [231, sf]), now=1.05)
    assert got['V'] == pytest.approx(want)


def test_a_scale_factor_the_device_does_not_have_keeps_the_last_one():
    r, c, got = heard('/l2', 1, reg(100, 'V', scale_from='V_SF'), reg(101, 'V_SF', 'int16', nan=-32768))
    for t, sf in ((1.0, 0xFFFF), (2.0, 0x8000)):
        r._on_frame(req_read(1, 3, 100, 2), now=t)
        r._on_frame(resp_read(1, 3, [231, sf]), now=t + 0.05)
    assert got['V'] == pytest.approx(23.1)


@pytest.mark.parametrize('fc,table', [(1, 'coil'), (2, 'discrete')])
@pytest.mark.parametrize('count', [16, 17, 24, 25])
def test_bits_that_come_back_in_three_bytes_are_an_answer(fc, table, count):
    r, c, got = heard('/l3', 4, reg(count - 1, 'last', 'bool', register_type=table))
    nbytes = (count + 7) // 8
    bits = 1 << (count - 1)
    r._on_frame(adu(bytes([4, fc, 0, 0, 0, count])), now=1.0)
    r._on_frame(adu(bytes([4, fc, nbytes]) + bits.to_bytes(nbytes, 'little')), now=1.05)
    assert got == {'last': 1} and r.orphans == 0


def test_a_question_asked_twice_is_not_its_own_answer():
    """Address 0x0300: the third byte of the question is 3, like the byte count of an answer."""
    r, c, got = heard('/l4', 4, reg(0x300, 'first', 'bool', register_type='coil'))
    ask = adu(bytes([4, 1, 3, 0, 0, 20]))
    r._on_frame(ask, now=1.0)
    r._on_frame(ask, now=1.2)                          # nobody answered: the master asks again
    assert got == {}
    r._on_frame(adu(bytes([4, 1, 3, 1, 0, 0])), now=1.25)
    assert got == {'first': 1}


def test_a_refused_write_is_not_the_devices_value():
    r, c, got = heard('/l5', 2, reg(50, 'setpoint'))
    r._on_frame(write6(2, 50, 300), now=1.0)
    r._on_frame(adu(bytes([2, 0x86, 2])), now=1.02)
    assert got == {} and c.data_health()['status'] == 'stale'
    r._on_frame(write6(2, 50, 300), now=1.2)           # the master tries again at once: a question, not an echo
    assert got == {}
    r._on_frame(adu(bytes([2, 0x86, 2])), now=1.22)
    assert got == {} and r.writes_seen == 2


def test_a_refused_write_repeated_to_a_silent_device_is_not_confirmed():
    """AUD5-R10: after a refusal the same write twice within a second is a retry as likely as an echo — FC6
    repeats the question word for word — so neither is the device's value. A reading, or a later write, says it."""
    r, c, got = heard('/l5b', 2, reg(50, 'setpoint'))
    r._on_frame(write6(2, 50, 300), now=1.0)
    r._on_frame(adu(bytes([2, 0x86, 2])), now=1.02)
    for t in (1.2, 1.7, 2.2, 2.7):                     # nobody answers any of them
        r._on_frame(write6(2, 50, 300), now=t)
        assert got == {}, t
    r._on_frame(req_read(2, 3, 50, 1), now=2.9)
    r._on_frame(adu(bytes([2, 3, 2, 0, 7])), now=2.95)
    assert got == {'setpoint': 7}                      # what it holds is what it answers
    r._on_frame(write6(2, 50, 300), now=9.0)
    r._on_frame(write6(2, 50, 300), now=9.02)          # long after the refusal an echo is an echo
    assert got == {'setpoint': 300}


def test_another_value_after_a_refusal_is_confirmed_by_its_echo():
    r, c, got = heard('/l5c', 2, reg(50, 'setpoint'))
    r._on_frame(write6(2, 50, 300), now=1.0)
    r._on_frame(adu(bytes([2, 0x86, 3])), now=1.02)
    r._on_frame(write6(2, 50, 200), now=1.2)
    r._on_frame(write6(2, 50, 200), now=1.22)
    assert got == {'setpoint': 200}


def test_a_write_nobody_took_before_the_bus_moved_on_is_forgotten():
    r, c, got = heard('/l6', 2, reg(50, 'setpoint'), reg(60, 'a'))
    r._on_frame(write6(2, 50, 300), now=1.0)
    r._on_frame(req_read(3, 3, 0, 1), now=1.3)
    r._on_frame(write6(2, 50, 300), now=1.6)
    assert got == {}
    r._on_frame(write6(2, 50, 300), now=1.61)          # and the echo is still heard
    assert got == {'setpoint': 300}


def test_many_registers_written_are_values_once_confirmed():
    ask = bytes([2, 16, 0, 60, 0, 2, 4, 0, 7, 0, 8])
    r, c, got = heard('/l7', 2, reg(60, 'a'), reg(61, 'b'))
    r._on_frame(adu(ask), now=1.0)
    r._on_frame(adu(bytes([2, 0x90, 3])), now=1.02)    # refused
    r._on_frame(adu(ask[:6]), now=1.04)                # a confirmation of nothing asked
    assert got == {}
    r._on_frame(adu(ask), now=2.0)
    r._on_frame(adu(ask[:6]), now=2.02)
    assert got == {'a': 7, 'b': 8}


def test_a_write_and_its_echo_in_one_chunk_are_heard():
    r, c, got = heard('/l8', 2, reg(50, 'setpoint'))
    r._ingest_bytes(write6(2, 50, 300) * 2, 1.0)
    assert got == {'setpoint': 300}
