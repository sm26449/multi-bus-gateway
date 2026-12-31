# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A value and its scale factor may come in two reads of the same sweep (SF-FIRST-1)."""
import pytest

from multibus.config import SelectedRegister
from multibus.modbus_client import RegisterPoller
from multibus.register_parser import RegisterParser

WORDS = {40232: 7500, 40250: (-2) & 0xFFFF}


class _Conn:
    config = None

    def __init__(self, lost=()):
        self.lost, self.starts = set(lost), []

    def read_registers(self, address, count, register_type='holding', stop_event=None):
        self.starts.append(address)
        return None if address in self.lost else [WORDS.get(address + i, 0) for i in range(count)]


def _poller(conn):
    rows = [SelectedRegister(address=a, name=n, label=n, unit='', data_type=t, poll_group='controls', register_type='holding', scale_from=sf)
            for a, n, t, sf in ((40232, 'power_limit_pct', 'uint16', 'wmaxlimpct_sf'), (40250, 'wmaxlimpct_sf', 'int16', ''))]
    p = RegisterPoller('controls', 3600, rows, conn, RegisterParser('big'), lambda *a: None)
    p._read_groups = [{'start': r.address, 'end': r.address, 'count': 1, 'register_type': 'holding', 'registers': [r]} for r in rows]
    return p


def test_the_first_sweep_has_the_value_though_its_factor_is_read_after_it():
    conn = _Conn()
    got = {d['register'].name: d['value'] for d in _poller(conn)._poll_registers().values()}
    assert conn.starts == [40232, 40250]
    assert got['power_limit_pct'] == pytest.approx(75.0)         # before: missing, for an hour


def test_without_its_factor_the_value_stays_missing():
    got = {d['register'].name for d in _poller(_Conn(lost=[40250]))._poll_registers().values()}
    assert got == set()                                          # never 7500 %


def test_a_factor_that_changed_counts_in_the_same_sweep():
    p = _poller(_Conn())
    p._sf_last_good['wmaxlimpct_sf'] = 0                         # what it was an hour ago
    got = {d['register'].name: d['value'] for d in p._poll_registers().values()}
    assert got['power_limit_pct'] == pytest.approx(75.0)
