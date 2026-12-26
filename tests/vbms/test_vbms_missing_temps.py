# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A temperature a pack does not give is never sent as 0 °C: such a pack is not counted on."""
import pytest

from tests.vbms.test_vbms_return import _pack, _settle, _three


@pytest.mark.parametrize('field', ['temp_max', 'temp_min'])
def test_a_bank_with_no_temperature_sends_nothing(field):
    m, inst, store, clock = _three()
    for dev in ('a', 'b', 'c'):
        _pack(store, dev)
        del store[(dev, field)]
    assert _settle(m, inst, clock, 120) is None


def test_a_pack_without_a_temperature_is_not_counted_and_the_others_are():
    m, inst, store, clock = _three()
    for dev in ('a', 'b', 'c'):
        _pack(store, dev)
    del store[('c', 'temp_min')]
    v = _settle(m, inst, clock, 120)
    assert v['min_cell_temp'] == 22 and v['charge_current_limit'] == 100      # 2 of 3 packs


def test_a_real_zero_is_a_temperature():
    m, inst, store, clock = _three()
    for dev in ('a', 'b', 'c'):
        _pack(store, dev, temp_max=0, temp_min=0)
    assert _settle(m, inst, clock, 120)['min_cell_temp'] == 0
