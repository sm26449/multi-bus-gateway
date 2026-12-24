# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""The template's `display` block: declared alarms, sections, bitmasks."""
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

from multibus.device_template import validate_template
from multibus.display import active_alarms, display_of

DISP = {"alarms": [{"field": "alarm_count", "severity": "warning"},
                   {"field": "protection_count", "severity": "danger"},
                   {"field": "fault_word", "severity": "danger"}]}


def test_active_alarms_counts_what_the_device_says_is_wrong():
    now = time.time()
    store = [{"name": "alarm_count", "value": 2.0, "label": "Alarm Count", "ts": now},
             {"name": "protection_count", "value": 0, "ts": now},
             {"name": "fault_word", "value": "OK", "ts": now}]
    out = active_alarms(DISP, store)
    assert (out["warning"], out["danger"]) == (1, 0)
    assert out["active"][0]["label"] == "Alarm Count"
    store[1]["value"] = 1
    store[2]["value"] = "Overtemp"
    out = active_alarms(DISP, store)
    assert (out["warning"], out["danger"]) == (1, 2)


def test_stale_or_missing_alarm_fields_count_as_nothing():
    store = [{"name": "alarm_count", "value": 3, "ts": 0}]
    assert active_alarms(DISP, store, fresh=lambda e: False)["warning"] == 0
    assert active_alarms({}, store) == {"danger": 0, "warning": 0, "active": []}


def test_display_of_reads_the_units_template():
    reg = NS(get=lambda tid: NS(display={"glance": ["x"]}) if tid == "t1" else None)
    assert display_of(reg, NS(template="t1", sources=[])) == {"glance": ["x"]}
    assert display_of(reg, NS(template="", sources=[NS(template="t1")]))["glance"] == ["x"]
    assert display_of(reg, NS(template="nope", sources=[])) == {}


def test_display_alarms_sections_bitmasks_are_validated():
    p = Path("multibus/device_templates/seplos_bms_v3_rtu_tap.json")
    data = json.loads(p.read_text())
    assert validate_template(data) == []
    d = data["device_template"]["display"]
    d["alarms"].append({"field": "nope"})
    d["alarms"].append({"field": "alarm_count", "severity": "critical"})
    d["sections"]["nope"] = {"widget": "grid"}
    d["sections"]["cells"] = {"widget": "pie"}
    d["bitmasks"]["balancing_bits"] = "no placeholder"
    errs = " | ".join(validate_template(data))
    for frag in ("display.alarms[3]", "display.alarms[4]", "display.sections.nope",
                 "display.sections.cells", "display.bitmasks.balancing_bits"):
        assert frag in errs, frag


def test_grid_tiles_and_decimals_are_validated():
    p = Path("multibus/device_templates/seplos_bms_v3_rtu_tap.json")
    data = json.loads(p.read_text())
    secs = data["device_template"]["display"]["sections"]
    assert secs["cells"]["tiles"] and secs["cells"]["decimals"] == 3
    secs["cells"] = {"widget": "grid", "tiles": "cell_(", "decimals": 9}
    errs = " | ".join(validate_template(data))
    assert "display.sections.cells.tiles" in errs
    assert "display.sections.cells.decimals" in errs


def test_python_only_regex_syntax_is_refused_for_tiles():
    p = Path("multibus/device_templates/seplos_bms_v3_rtu_tap.json")
    for bad in ("(?i)^cell_\\d+$", "^(?P<n>cell)_\\d+$"):
        data = json.loads(p.read_text())
        data["device_template"]["display"]["sections"]["cells"]["tiles"] = bad
        assert any("sections.cells.tiles" in e for e in validate_template(data)), bad


def test_a_dash_reads_as_nothing_active():
    disp = {"alarms": [{"field": "fault", "severity": "danger"}]}
    assert active_alarms(disp, [{"name": "fault", "value": "—"}], fresh=None)["danger"] == 0


def test_a_silent_unit_stops_alarming_and_zero_text_or_nan_say_nothing():
    disp = {"alarms": [{"field": "fault", "severity": "danger"}]}
    old = [{"name": "fault", "value": 2, "ts": time.time() - 3600, "interval": 5}]
    assert active_alarms(disp, old)["danger"] == 0          # stale by default
    for quiet in ("0.0", float("nan"), "0"):
        assert active_alarms(disp, [{"name": "fault", "value": quiet}], fresh=None)["danger"] == 0
    assert active_alarms(disp, [{"name": "fault", "value": "2.0"}], fresh=None)["danger"] == 1


def test_update_from_template_keeps_the_unit_of_a_rescaled_row():
    from multibus.template_refresh import _refresh_rows, _TemplateRows
    tpl = _TemplateRows([NS(name="p", label="Power", unit="W", scale=1, offset=0,
                   description="", category="power", aggregates=None)])
    mine = [{"name": "p", "label": "old", "unit": "kW", "scale": 0.001}]
    theirs = [{"name": "p", "label": "old", "unit": "w", "scale": 1}]
    _refresh_rows(mine, tpl, ("label", "unit"))
    _refresh_rows(theirs, tpl, ("label", "unit"))
    assert (mine[0]["label"], mine[0]["unit"]) == ("Power", "kW")
    assert (theirs[0]["label"], theirs[0]["unit"]) == ("Power", "W")


def test_update_from_template_carries_how_a_value_is_decoded():
    from multibus.template_refresh import REGISTER_KEYS, _refresh_rows, _TemplateRows
    t = NS(name="defrost", label="Defrost", unit="", description="", category="status",
           scale=1, offset=0, aggregates=None, enum={0: "Off", 7: "On (step 7)"},
           bits=None, mask=None, shift=None, nan=32767)
    row = [{"name": "defrost", "enum": {"0": "Off"}}]
    assert _refresh_rows(row, _TemplateRows([t]), REGISTER_KEYS) == 1
    assert row[0]["enum"] == {0: "Off", 7: "On (step 7)"} and row[0]["nan"] == 32767
    assert row[0]["enum"] is not t.enum                     # the template's map stays its own
    assert _refresh_rows(row, _TemplateRows([t]), REGISTER_KEYS) == 0


def test_update_from_template_adds_new_calculated_fields_only_when_asked(tmp_path):
    from multibus.template_refresh import refresh_file
    tpl = NS(registers=[], calculated=[
        NS(name="alarm_count", label="Alarm Count", unit="", aggregates=None,
           to_dict=lambda: {"name": "alarm_count", "expr": "a"}),
        NS(name="warning_count", label="Warning Count", unit="", aggregates=None,
           to_dict=lambda: {"name": "warning_count", "expr": "b"})])
    f = tmp_path / "selected_registers.json"
    f.write_text(json.dumps({"registers": [], "calculated": [{"name": "alarm_count", "expr": "mine"}]}))
    assert refresh_file(f, tpl)["added"] == 0
    assert refresh_file(f, tpl, add_new=True)["added"] == 1
    calcs = json.loads(f.read_text())["calculated"]
    assert [c["name"] for c in calcs] == ["alarm_count", "warning_count"]
    assert calcs[0]["expr"] == "mine"                       # the operator's formula kept
    assert refresh_file(f, tpl, add_new=True)["added"] == 0  # idempotent


def test_seplos_warnings_exclude_protections():
    t = json.loads(Path("multibus/device_templates/seplos_bms_v3_rtu_tap.json").read_text())["device_template"]
    c = {x["name"]: set(x["expr"].split(" + ")) for x in t["calculated"]
         if x["name"] in ("alarm_count", "protection_count", "warning_count")}
    assert not (c["warning_count"] & c["protection_count"])
    assert c["warning_count"] <= c["alarm_count"]
    assert {"field": "warning_count", "severity": "warning"} in t["display"]["alarms"]


def test_filling_a_blank_section_or_description_is_no_reason_to_announce(tmp_path):
    from multibus.template_refresh import plan_file
    tpl = NS(registers=[NS(name="p", label="Power", unit="W", description="what it is",
                           category="power", aggregates=None, scale=1, offset=0)], calculated=[])
    f = tmp_path / "selected_registers.json"
    f.write_text(json.dumps({"registers": [{"name": "p", "label": "Power", "unit": "W"}]}))
    assert plan_file(f, tpl)["changes"] == []                 # blanks only: nothing to say
    f.write_text(json.dumps({"registers": [{"name": "p", "label": "Pwr", "unit": "W",
                                            "category": "other"}]}))
    keys = sorted(c["key"] for c in plan_file(f, tpl)["changes"])
    assert keys == ["category", "label"]                      # a real change still shows


def test_an_alarm_decoded_by_states_reads_its_zero_state_as_nothing():
    """A drive's fault code is decoded: 0 reads "No error". That word was
    counted as an active danger alarm on every healthy drive."""
    now = time.time()
    tpl = NS(display={"alarms": [{"field": "error_code", "severity": "danger"}]},
             registers=[NS(name="error_code", enum={"0": "No error", "1": "Over-current (oc)"})])
    reg = NS(get=lambda tid: tpl if tid == "drive" else None)
    disp = display_of(reg, NS(template="drive", sources=[]))
    assert disp["alarms"][0]["idle"] == "No error"
    ok = [{"name": "error_code", "value": "No error", "ts": now}]
    bad = [{"name": "error_code", "value": "Over-current (oc)", "ts": now}]
    assert active_alarms(disp, ok)["danger"] == 0
    assert active_alarms(disp, bad)["danger"] == 1


def test_every_bundled_alarm_names_a_field_the_template_has():
    """An alarm on a plain measurement (a temperature) is active at any value
    but zero; it must name a register or a calculated flag that exists."""
    for f in sorted((Path(__file__).resolve().parents[2] / "multibus" / "device_templates").glob("*.json")):
        t = json.loads(f.read_text())["device_template"]
        names = {r["name"] for r in t.get("registers", [])} | {c["name"] for c in t.get("calculated", [])}
        for a in (t.get("display") or {}).get("alarms") or []:
            assert a["field"] in names, (f.name, a["field"])
    drive = json.loads((Path(__file__).resolve().parents[2] / "multibus" / "device_templates" / "delta_vfd_el.json").read_text())
    assert "igbt_temperature" not in {a["field"] for a in drive["device_template"]["display"]["alarms"]}
