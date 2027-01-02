# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Each pack is read by the names of its own template, and counted only when what it says can be
trusted and used (ADR-0097). What matters is what goes on the bus, so frames are decoded here."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from multibus.codec.can_signal import decode_signal, parse_can_id
from multibus.vbms.vbms_bank import aggregate_bank
from multibus.vbms.vbms_manager import SENSOR_FAULTS, VbmsManager, pack_field_map
from multibus.vbms.vbms_wiring import make_selected
from tests.vbms.test_vbms_manager import _ROWS
from tests.vbms.test_vbms_return import CCL, CONFIG, DCL, FakeTx, _Clock, _load, _settle

TEMPLATES = Path(__file__).resolve().parents[2] / "multibus" / "device_templates"
SEPLOS = ["seplos_bms_v2", "seplos_bms_v2_tap", "seplos_bms_v3_rtu_tap", "seplos_bms_mqtt"]
VALUES = {"soc": 80, "soh": 99, "pack_voltage": 53.0, "battery_current": 10.0, "current": 12.0,
          "max_cell_voltage": 3.35, "min_cell_voltage": 3.33, "temp_max": 24, "temp_min": 22,
          "max_cell_temp": 25, "min_cell_temp": 21, "total_capacity": 280, "maxchgcurt": 100, "maxdiscurt": 150,
          **{f: 0 for f in SENSOR_FAULTS}}


def _rows(template):
    doc = json.loads((TEMPLATES / f"{template}.json").read_text(encoding="utf-8"))
    return {r["name"]: r for r in doc["device_template"]["registers"]}


def _bank(templates, **over):
    """A bank over real templates: every pack reads all its rows and says VALUES."""
    selected = {d: list(_rows(t)) for d, t in templates.items()}
    cfg = {**CONFIG["virtual_bms"][0], "packs": sorted(selected), "min_packs": 1,
           "bounds": {CCL: [0, 500], DCL: [0, 500]},
           "floor": {CCL: 300, DCL: 300, "charge_enable": 1, "discharge_enable": 1}, **over}
    store = {(d, n): VALUES[n] for d, names in selected.items() for n in names if n in VALUES}
    clock = _Clock()
    m = VbmsManager({"virtual_bms": [cfg]}, lambda d, f: store.get((d, f)), _load,
                    tx_factory=FakeTx, clock=clock, selected=selected.get)
    return m, m.instances["deye-vbms"], store, clock, selected


def _wire(inst, values, name):
    """A field as the inverter reads it from the frames."""
    frames = dict(inst.vbms.build_frames(values))
    row = next(r for r in _ROWS if r["name"] == name and parse_can_id(r["can_id"]) in frames)
    return decode_signal(frames[parse_can_id(row["can_id"])], row) / (row.get("scale") or 1)


@pytest.mark.parametrize("template", SEPLOS)
def test_a_seplos_pack_of_every_template_is_counted(template):
    m, inst, _s, clock, _sel = _bank({"a": template})
    assert _settle(m, inst, clock, 2) is not None
    st = m.state(inst)
    assert st["packs_live"] == 1 and st["left_out"] == {} and st["data_state"] == "ok"
    assert set(m.preview(inst)["packs"][0]["not_read"]) <= {"soh"}      # the V2 tap frame has none


@pytest.mark.parametrize("template", SEPLOS)
def test_the_names_taken_have_the_unit_the_bank_reckons_in(template):
    units = {"soc": "%", "soh": "%", "voltage": "V", "current": "A", "cell_v_max": "V", "cell_v_min": "V",
             "temp_max": "°C", "temp_min": "°C", "capacity_total": "Ah", "ccl": "A", "dcl": "A"}
    rows = _rows(template)
    for field, key in pack_field_map(None, rows).fields.items():
        assert rows[field].get("unit") == units[key], (field, key)


def test_packs_of_two_models_in_one_bank_are_each_read_by_their_own_names():
    m, inst, _s, clock, _sel = _bank({"a": "seplos_bms_v2_tap", "b": "seplos_bms_v3_rtu_tap"})
    v = _settle(m, inst, clock, 2)
    assert m.state(inst)["packs_live"] == 2
    assert _wire(inst, v, "battery_current") == pytest.approx(22.0) and v["max_cell_temp"] == 25 and v["min_cell_temp"] == 21


# ── a pack's own limits ─────────────────────────────────────────────────────────────────

def test_a_pack_that_says_no_current_gets_none_without_anybody_mapping_it():
    m, inst, store, clock, _sel = _bank({"a": "seplos_bms_v3_rtu_tap", "b": "seplos_bms_v3_rtu_tap"})
    assert _settle(m, inst, clock, 300)[CCL] == 180                     # 2 x 100 x 0.9
    store[("b", "maxchgcurt")] = 0
    v = _settle(m, inst, clock, 1)
    assert v[CCL] == 0 and _wire(inst, v, CCL) == 0 and v[DCL] > 0
    del store[("b", "maxchgcurt")]                                      # it stops saying it: still none
    assert _settle(m, inst, clock, 60)[CCL] == 0
    assert m.state(inst)["limits_missing"] == {CCL: ["b"]}


def test_a_pack_that_has_no_limit_to_give_does_not_block_the_side():
    m, inst, _s, clock, _sel = _bank({"a": "seplos_bms_v2_tap", "b": "seplos_bms_v3_rtu_tap"})
    v = _settle(m, inst, clock, 300)
    assert v[CCL] == 180 and m.state(inst)["limits_missing"] == {}      # what is known bounds both


def test_taking_the_limit_off_the_pack_does_not_raise_an_armed_bank():
    m, inst, store, clock, sel = _bank({"a": "seplos_bms_v3_rtu_tap"})
    store[("a", "maxchgcurt")] = 0
    inst.vbms.arm()
    assert _settle(m, inst, clock, 60)[CCL] == 0
    sel["a"] = [n for n in sel["a"] if n != "maxchgcurt"]
    assert _settle(m, inst, clock, 60)[CCL] == 0 and m.state(inst)["limits_missing"] == {CCL: ["a"]}
    inst.vbms.disarm()                                                  # a new start asks again
    m.state(inst)
    assert m.state(inst)["limits_missing"] == {}


# ── packs that may not be counted ───────────────────────────────────────────────────────

@pytest.mark.parametrize("fault", sorted(SENSOR_FAULTS))
@pytest.mark.parametrize("own", [None, {"soc": "soc", "pack_voltage": "voltage", "battery_current": "current",
                                       "temp_max": "temp_max", "temp_min": "temp_min"}])
def test_a_pack_whose_own_sensors_fail_is_left_out(fault, own):
    m, inst, store, clock, sel = _bank({"a": "seplos_bms_v2_tap", "b": "seplos_bms_v2_tap"},
                                       **({"field_map": own} if own else {}))
    sel["b"] = sel["b"] + [fault]
    store[("b", fault)] = 0
    _settle(m, inst, clock, 2)
    assert m.state(inst)["packs_live"] == 2
    store[("b", fault)] = 1
    v = _settle(m, inst, clock, 1)
    st = m.state(inst)
    assert st["packs_live"] == 1 and st["left_out"] == {"b": [{"why": "sensor_fault", "fields": [fault]}]}
    assert v["battery_current"] == 10.0
    store[("b", fault)] = 0
    _settle(m, inst, clock, 70)
    assert m.state(inst)["packs_live"] == 2
    del store[("b", fault)]                                             # not read is not "no failure"
    assert m.state(inst)["left_out"] == {"b": [{"why": "not_read", "fields": [fault]}]}


def test_a_missing_current_is_never_sent_as_zero():
    m, inst, store, clock, _sel = _bank({"a": "seplos_bms_v3_rtu_tap"})
    _settle(m, inst, clock, 2)
    del store[("a", "current")]
    v = _settle(m, inst, clock, 1)
    assert m.state(inst)["data_state"] == "hold" and v[CCL] == 0 == v[DCL]
    assert m.state(inst)["left_out"] == {"a": [{"why": "not_read", "fields": ["current"]}]}
    assert _settle(m, inst, clock, 10) is None                          # then nothing at all


def test_a_whole_bank_is_not_one_pack_beside_others_but_may_be_used_alone():
    can = "pylontech_can_inverter"
    m, inst, store, clock, _sel = _bank({"a": "seplos_bms_v3_rtu_tap", "bank": can})
    store[("bank", "module_count")] = 3
    store.update({("bank", CCL): 100, ("bank", DCL): 100})
    _settle(m, inst, clock, 2)
    assert m.state(inst)["left_out"] == {"bank": [{"why": "is_a_bank", "modules": 3}]}
    assert m.state(inst)["packs_live"] == 1
    del store[("bank", "module_count")]                                 # its frame is lost: still not one pack
    assert m.state(inst)["left_out"] == {"bank": [{"why": "not_read", "fields": ["modules"]}]}
    m, inst, store, clock, _sel = _bank({"bank": can})
    store[("bank", "module_count")] = "3.0"                             # from a text register
    store.update({("bank", CCL): 100, ("bank", DCL): 100, ("bank", "alarm_flags"): 0x0800})
    v = _settle(m, inst, clock, 2)
    assert m.state(inst)["packs_live"] == 1 and v["module_count"] == 3
    assert _wire(inst, v, "alarm_flags") == 0x0800                      # its alarms go on


# ── which name, and from where ──────────────────────────────────────────────────────────

def test_a_name_is_chosen_by_what_is_read_not_by_what_is_fresh():
    """Two readings on one key were VBMS-MAP-1: when the chosen one stops, the key is absent."""
    m, inst, store, clock, sel = _bank({"a": "seplos_bms_v2_tap"})
    sel["a"] = sel["a"] + ["current"]
    store[("a", "current")] = 99.0
    assert _settle(m, inst, clock, 1)["battery_current"] == 10.0
    del store[("a", "battery_current")]
    assert "current" not in m.preview(inst)["packs"][0]["values"]


def test_a_value_left_in_the_store_by_a_field_no_longer_read_is_not_used():
    m, inst, store, clock, sel = _bank({"a": "seplos_bms_v3_rtu_tap"})
    sel["a"] = [n for n in sel["a"] if n != "max_cell_temp"]
    store[("a", "temp_max")] = store[("a", "max_cell_temp")] = 24        # both fresh, neither read now
    assert m.state(inst)["temps_missing"] == {"a": ["temp_max"]}


def test_an_own_map_is_used_as_written():
    own = {"soc": "soc", "pack_voltage": "voltage", "battery_current": "current", "temp_max": "temp_max", "temp_min": "temp_min"}
    m, inst, _s, _c, _sel = _bank({"a": "seplos_bms_v3_rtu_tap"}, field_map=own)
    assert m.map_of(own, "a").fields == own
    assert m.state(inst)["temps_missing"] == {"a": ["temp_max", "temp_min"]}      # said, not guessed


def test_two_limits_on_one_side_only_the_absent_one_is_said_to_be_unread():
    own = {**pack_field_map(None, None).fields, "x": "ccl", "y": "ccl"}
    m, inst, store, _c, _sel = _bank({"a": "seplos_bms_v2_tap"}, field_map=own)
    store[("a", "x")] = 40
    assert set(m.preview(inst)["packs"][0]["not_read"]) == {"soh", "y"}


def test_the_names_come_from_the_running_driver():
    def drv(*names):
        return SimpleNamespace(registers=[SimpleNamespace(name=n) for n in names])
    clients = {"one": drv("soc", "current"), "two": SimpleNamespace(parts=[(None, drv("soc")), (None, drv("temp_max"))]),
               "off": None, "mute": SimpleNamespace()}
    sel = make_selected(SimpleNamespace(find=lambda d: (None, None, clients.get(d))))
    assert sel("one") == ["soc", "current"] and sel("two") == ["soc", "temp_max"]
    assert sel("off") == [] == sel("nobody") and sel("mute") is None


# ── the state of charge of a bank ───────────────────────────────────────────────────────

@pytest.mark.parametrize("cap", [None, 0, float("nan"), "x"])
def test_a_pack_without_a_capacity_does_not_weigh_one_amp_hour(cap):
    packs = [{"soc": 100, "voltage": 53, "capacity_total": 280}, {"soc": 0, "voltage": 50, "capacity_total": cap}]
    packs = [{k: v for k, v in p.items() if v is not None} for p in packs]
    out = aggregate_bank(packs)
    assert out["soc"] == 50 and out["total_capacity"] == 280


# ── the audit of 2027-01-01: C13, C14 ────────────────────────────────────────

@pytest.mark.parametrize('field, limit, says', [(CCL, 'maxchgcurt', 90), (DCL, 'maxdiscurt', 135)])
def test_a_pack_that_says_zero_keeps_its_veto_when_another_reading_goes(field, limit, says):
    """C13: without its current the pack was left out, and its "no current" with it."""
    m, inst, store, clock, _sel = _bank({"a": "seplos_bms_v3_rtu_tap", "b": "seplos_bms_v3_rtu_tap"})
    _settle(m, inst, clock, 300)
    store["a", limit] = 0
    assert _wire(inst, _settle(m, inst, clock, 1), field) == 0
    del store["a", "current"]
    v = _settle(m, inst, clock, 200)
    assert m.state(inst)["packs_live"] == 1 and "a" in m.state(inst)["left_out"]
    assert _wire(inst, v, field) == 0 and m.state(inst)["limits_vetoed"] == {field: ["a"]}
    assert _wire(inst, v, DCL if field == CCL else CCL) > 0               # the other side is not touched
    store["a", limit] = VALUES[limit]                                     # it allows again: up the ramp, from the one that is counted
    assert 0 <= _wire(inst, _settle(m, inst, clock, 1), field) <= 2
    assert _wire(inst, _settle(m, inst, clock, 200), field) == says and m.state(inst)["limits_vetoed"] == {}
    store["a", limit] = 0
    _settle(m, inst, clock, 1)
    for key in [k for k in store if k[0] == "a"]:                         # a pack that is silent altogether is gone, as before
        del store[key]
    assert _wire(inst, _settle(m, inst, clock, 200), field) == says


def test_of_two_limits_one_zero_is_a_no_also_without_the_other():
    m, inst, store, clock, _sel = _bank({"a": "seplos_bms_v3_rtu_tap", "b": "seplos_bms_v3_rtu_tap"})
    from multibus.vbms.vbms_manager import PackMap
    got = {"x": 0, "y": None}
    m.read_value = lambda _d, f: got[f]
    assert m._read_pack(PackMap({"x": "ccl", "y": "ccl"}), "a")["ccl"] == 0
    got["x"] = 5
    assert "ccl" not in m._read_pack(PackMap({"x": "ccl", "y": "ccl"}), "a")


@pytest.mark.parametrize('name, value, sent', [
    (CCL, 20.06, 20.0), (DCL, 20.06, 20.0), (CCL, 56.3, 56.3), ('charge_voltage_limit', 56.38, 56.3),
    ('discharge_voltage_limit', 44.02, 44.1), ('discharge_voltage_limit', 44.1, 44.1), ('charge_voltage_limit', 57.6, 57.6)])
def test_a_limit_is_rounded_to_the_safe_side_in_the_unit_of_its_frame(name, value, sent):
    """C14: 20.06 A went out as 20.1."""
    _m, inst, _s, _c, _sel = _bank({"a": "seplos_bms_v3_rtu_tap"})
    assert _wire(inst, {name: value}, name) == pytest.approx(sent)


def test_no_limit_of_one_decimal_is_lowered_by_the_way_numbers_are_kept():
    _m, inst, _s, _c, _sel = _bank({"a": "seplos_bms_v3_rtu_tap"})
    for i in range(0, 6000):
        assert round(_wire(inst, {CCL: i / 10}, CCL) * 10) == i
