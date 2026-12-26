# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One serial line has one transport, whatever happened to its device node (AUD-ACQ-7)."""
import pytest

from multibus.transports.modbus import modbus_client as mc
from multibus.transports.serial import bus_claims


@pytest.fixture
def nodes(monkeypatch):
    """path -> the node it leads to now; a path not here is not plugged in."""
    now = {}
    monkeypatch.setattr(bus_claims, 'canonical_serial', lambda p: now.get(p, p))
    monkeypatch.setattr(mc, '_TRANSPORTS', {})
    monkeypatch.setattr(mc, '_LINE_NAMES', {}, raising=False)
    return now


def conn(path, unit=1):
    return mc.ModbusConnection(mc.ModbusConfig(protocol='rtu', serial_port=path, unit_id=unit))


def test_a_device_made_after_the_adapter_came_joins_the_line(nodes):
    a = conn('/dev/usb-a')
    nodes['/dev/usb-a'] = 'chr:188:0'
    nodes['/dev/ttyUSB0'] = 'chr:188:0'
    assert conn('/dev/usb-a', 2)._tp is a._tp
    assert conn('/dev/ttyUSB0', 3)._tp is a._tp         # by another name too


def test_a_device_made_while_the_adapter_is_out_joins_the_line(nodes):
    nodes['/dev/usb-a'] = 'chr:188:0'
    a = conn('/dev/usb-a')
    del nodes['/dev/usb-a']
    assert conn('/dev/usb-a', 2)._tp is a._tp


def test_a_number_given_to_another_adapter_is_another_line(nodes):
    nodes['/dev/usb-a'] = 'chr:188:0'
    a = conn('/dev/usb-a')
    nodes.update({'/dev/usb-a': 'chr:188:1', '/dev/usb-b': 'chr:188:0'})       # plugged in again, the other way round
    b = conn('/dev/usb-b')
    assert b._tp is not a._tp
    assert conn('/dev/usb-a', 2)._tp is a._tp and conn('/dev/usb-b', 2)._tp is b._tp


def test_a_line_nobody_uses_any_more_is_named_afresh(nodes):
    a = conn('/dev/usb-a')
    a.disconnect()
    nodes['/dev/usb-a'] = nodes['/dev/other'] = 'chr:188:0'
    b = conn('/dev/usb-a')
    assert b._tp is conn('/dev/other', 2)._tp and b._tp.users == 2
