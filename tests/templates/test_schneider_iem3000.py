# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Schneider iEM3000 map as a real iEM3150 answers it (one
behind an RS485-TCP gateway, 2026-12-08, TPL-IEM3155-1): a read of 12 registers
fails while 11 pass, and a counter the model does not keep (export on the
import-only iEM3150) answers FFC0 0000 FFC0 0000 — never a reading."""
import pytest

from multibus.config import SelectedRegister
from multibus.device_template import TemplateRegistry
from multibus.modbus_client import RegisterPoller
from multibus.register_parser import RegisterParser

NOT_AVAILABLE = [0xFFC0, 0x0000, 0xFFC0, 0x0000]      # what the iEM3150 answered for export


@pytest.fixture(scope="module")
def iem():
    t = TemplateRegistry().get("schneider_iem3000")
    return t, {r.name: r for r in t.registers}


def _selected(rows):
    return [SelectedRegister(address=r.address, name=r.name, label=r.label, unit=r.unit,
                             data_type=r.data_type, poll_group="slow", nan=getattr(r, "nan", None))
            for r in rows]


def test_a_read_never_asks_the_meter_for_more_than_eleven_registers(iem):
    t, regs = iem
    assert t.protocol["max_registers_per_read"] == 11
    phases = [regs[f"energy_active_import_l{i}"] for i in (1, 2, 3)]       # 3517–3528: 12 words
    poller = RegisterPoller("slow", 60, _selected(phases), None, RegisterParser("big"), lambda *a: None,
                            max_read=t.protocol["max_registers_per_read"])
    groups = poller._create_read_groups()
    assert all(g["count"] <= 11 for g in groups), groups
    assert sorted(r.name for g in groups for r in g["registers"]) == [p.name for p in phases]


@pytest.mark.parametrize("name", ["energy_active_import", "energy_active_export",
                                  "energy_active_import_l1", "energy_active_import_l2",
                                  "energy_active_import_l3", "energy_active_import_partial"])
def test_a_counter_the_model_does_not_keep_is_missing_not_a_number(iem, name):
    _t, regs = iem
    r = regs[name]
    assert RegisterParser("big").parse_value(NOT_AVAILABLE, r.data_type, nan=r.nan) is None
    # a real counter still reads
    assert RegisterParser("big").parse_value([0, 0, 1350, 39136], r.data_type, nan=r.nan) == 88512736


def test_the_model_list_names_the_import_only_meter(iem):
    t, regs = iem
    assert "iEM3150" in t.model
    assert "iEM3150" in regs["energy_active_export"].description          # says who has no export
