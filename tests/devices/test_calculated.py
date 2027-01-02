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
"""Calculated registers: safe expression evaluator + config persistence + API."""
import pytest

from multibus import expressions as ex
from multibus.config import Config

from tests.devices.test_devices_api import make_app, needs_tc


# ---- evaluator safety -----------------------------------------------------------

@pytest.mark.parametrize("expr", [
    "__import__('os')",
    "os.system('rm -rf /')",         # Call on an Attribute → not a whitelisted func
    "[x for x in range(3)]",         # comprehension
    "lambda: 1",                     # lambda
    "'a string'",                    # non-numeric constant
    "a.b.c",                         # attribute chain (only <dev>.<reg> allowed)
    "unknown_func(1)",               # function not in whitelist
    "",                              # empty
])
def test_validate_rejects(expr):
    ok, err, _refs = ex.validate_expression(expr)
    assert ok is False and err


@pytest.mark.parametrize("expr", [
    "_P_SUM3 / _S_SUM3",
    "min(a, b) + 3",
    "a if a > 0 else 0",
    "pow(x, 2) + sqrt(y)",
    "fronius._P + _P_L1",            # cross-device ref
])
def test_validate_accepts(expr):
    ok, err, _refs = ex.validate_expression(expr)
    assert ok is True and err is None


def test_refs_collection():
    ok, _e, refs = ex.validate_expression("janitza._P + _S - avg(a, b)")
    assert ok
    assert set(refs) == {"janitza._P", "_S", "a", "b"}


@pytest.mark.parametrize("expr", [
    "_G_ULN[1] / _G_ULN[2]",
    "_ILN[0] + _ILN[1] + _ILN[2]",
    "fronius._P[0] * 2",
    "avg(_PLN[0], _PLN[1], _PLN[2])",
])
def test_bracket_register_names_accepted(expr):
    ok, err, _refs = ex.validate_expression(expr)
    assert ok is True and err is None


def test_bracket_ref_collection_and_eval():
    ok, _e, refs = ex.validate_expression("_ILN[0] + _ILN[1]")
    assert ok and set(refs) == {"_ILN[0]", "_ILN[1]"}
    ns = {"_ILN[0]": 5.0, "_ILN[1]": 3.0}
    assert ex.evaluate("_ILN[0] * 2 + _ILN[1]", lambda n: ns.get(n)) == 13.0


def test_non_constant_subscript_rejected():
    ok, err, _refs = ex.validate_expression("_ILN[x]")
    assert ok is False and err


@pytest.mark.parametrize("expr", [
    "round(_P, 1, 2)",        # too many args
    "clamp(_P, 0)",           # too few args
    "min(_P)",                # min needs >= 2
    "round(_P, ndigits=1)",   # keyword arg
])
def test_validate_rejects_bad_arity(expr):
    ok, err, _refs = ex.validate_expression(expr)
    assert ok is False and err


def test_exponent_bounded_at_eval():
    ok, _e, _r = ex.validate_expression("2 ** 100")   # syntactically fine
    assert ok
    with pytest.raises(ex.ExpressionError):            # 100 > MAX_POW_EXP (64)
        ex.evaluate("2 ** 100", lambda n: None)
    assert ex.evaluate("2 ** 8", lambda n: None) == 256


def test_nested_pow_magnitude_bounded():
    # each exponent stays at 64 (under the cap) but the base grows super-
    # exponentially — must be rejected on the second level BEFORE allocation.
    ok, _e, _r = ex.validate_expression("((2**64)**64)**64")
    assert ok                                         # syntactically valid
    with pytest.raises(ex.ExpressionError):
        ex.evaluate("(2**64)**64", lambda n: None)    # 2^64 base, exp 64 → too large
    assert ex.evaluate("2 ** 60", lambda n: None) == 2 ** 60   # single level still fine
    with pytest.raises(ex.ExpressionError):                     # 3.83.0: results are int64-sized
        ex.evaluate("2 ** 64", lambda n: None)


def test_stateful_prev_and_dt():
    # validation: prev() needs a single reference; dt is allowed and not a ref
    ok, _e, refs = ex.validate_expression("(_E - prev(_E)) / dt * 3600")
    assert ok and set(refs) == {"_E"}          # dt is not a measurement ref
    bad, err, _ = ex.validate_expression("prev(1 + 2)")
    assert bad is False and err
    # first run: no prev history -> MissingValue (caller snapshots + skips)
    with pytest.raises(ex.MissingValue):
        ex.evaluate("_E - prev(_E)", lambda n: {"_E": 100.0}.get(n))
    # next run: prev + dt available -> average power from a Wh counter
    val = ex.evaluate("(_E - prev(_E)) / dt * 3600",
                      lambda n: {"_E": 100.0}.get(n),
                      prev_resolve=lambda r: {"_E": 40.0}.get(r), dt=10.0)
    assert val == (100.0 - 40.0) / 10.0 * 3600


def test_evaluate_arithmetic_and_funcs():
    ns = {"a": 2, "b": 3, "x": 3.0, "y": 16.0}
    assert ex.evaluate("2 + 3 * 4", lambda n: ns.get(n)) == 14
    assert ex.evaluate("pow(a, 10)", lambda n: ns.get(n)) == 1024
    assert ex.evaluate("sqrt(y)", lambda n: ns.get(n)) == 4.0
    assert ex.evaluate("a > 1 and b > 1", lambda n: ns.get(n)) is True


def test_evaluate_zero_division_is_expression_error():
    with pytest.raises(ex.ExpressionError):
        ex.evaluate("a / b", lambda n: {"a": 1, "b": 0}.get(n))


def test_evaluate_missing_value():
    with pytest.raises(ex.MissingValue):
        ex.evaluate("x + 1", lambda n: None)


# ---- API ------------------------------------------------------------------------

@needs_tc
def test_presets_and_functions(tmp_path):
    _cfg, client = make_app(tmp_path)
    presets = client.get("/api/calculated/presets").json()["presets"]
    assert any(p["id"] == "pf_total" for p in presets)
    fns = client.get("/api/calculated/functions").json()
    assert any(f["name"] == "avg" for f in fns["functions"]) and fns["operators"]


@needs_tc
def test_save_validates_and_persists(tmp_path):
    _cfg, client = make_app(tmp_path)
    # bad expression rejected
    bad = {"calculated": [{"name": "X", "expr": "__import__('os')"}]}
    assert client.post("/api/devices/umg512/calculated", json=bad).status_code == 422
    # duplicate name rejected
    dup = {"calculated": [{"name": "X", "expr": "1+1"}, {"name": "X", "expr": "2"}]}
    assert client.post("/api/devices/umg512/calculated", json=dup).status_code == 422
    # good expression saved + persisted
    good = {"calculated": [{"name": "PF_TOTAL", "label": "Power factor",
                            "unit": "", "expr": "_P_SUM3 / _S_SUM3",
                            "poll_group": "normal", "decimals": 3}]}
    r = client.post("/api/devices/umg512/calculated", json=good)
    assert r.status_code == 200 and r.json()["count"] == 1
    reloaded = Config(str(tmp_path / "config.yaml"))
    saved = reloaded.load_calculated("umg512")
    assert saved and saved[0]["name"] == "PF_TOTAL" and saved[0]["expr"] == "_P_SUM3 / _S_SUM3"


@needs_tc
def test_user_templates_save_list_delete(tmp_path):
    _cfg, client = make_app(tmp_path)
    assert client.get("/api/calculated/templates").json()["templates"] == []
    # bad expr rejected
    assert client.post("/api/calculated/templates",
                       json={"name": "Bad", "expr": "lambda: 1"}).status_code == 422
    # save one
    r = client.post("/api/calculated/templates",
                    json={"name": "My PF", "unit": "", "expr": "_P_SUM3 / _S_SUM3", "decimals": 3})
    assert r.status_code == 200
    tid = r.json()["id"]
    assert tid == "my-pf"
    # listed + persisted
    tpls = client.get("/api/calculated/templates").json()["templates"]
    assert len(tpls) == 1 and tpls[0]["expr"] == "_P_SUM3 / _S_SUM3"
    reloaded = Config(str(tmp_path / "config.yaml"))
    assert reloaded.load_calculated_templates()[0]["name"] == "My PF"
    # delete
    assert client.delete(f"/api/calculated/templates/{tid}").json()["templates"] == []


@needs_tc
def test_calculated_listed_in_history_picker(tmp_path):
    _cfg, client = make_app(tmp_path)
    good = {"calculated": [{"name": "PF_TOTAL", "unit": "",
                            "expr": "_P_SUM3 / _S_SUM3", "poll_group": "normal"}]}
    assert client.post("/api/devices/umg512/calculated", json=good).status_code == 200
    regs = client.get("/api/history/registers").json()["registers"]
    pf = next((r for r in regs if r["name"] == "PF_TOTAL"), None)
    assert pf is not None and pf.get("calculated") is True
    # one kept off InfluxDB has no history to offer
    good["calculated"][0]["influxdb"] = False
    assert client.post("/api/devices/umg512/calculated", json=good).status_code == 200
    assert not [r for r in client.get("/api/history/registers").json()["registers"] if r["name"] == "PF_TOTAL"]


@needs_tc
def test_test_endpoint_live_preview(tmp_path):
    _cfg, client = make_app(tmp_path)
    st = client.app.state.current_values
    st[100] = {"value": 4000.0, "name": "_P_SUM3", "unit": "W", "timestamp": "t"}
    st[102] = {"value": 5000.0, "name": "_S_SUM3", "unit": "VA", "timestamp": "t"}
    r = client.post("/api/devices/umg512/calculated/test",
                    json={"expr": "_P_SUM3 / _S_SUM3"}).json()
    assert r["ok"] is True and abs(r["value"] - 0.8) < 1e-9
    # missing ref reported, not crashed
    r2 = client.post("/api/devices/umg512/calculated/test",
                     json={"expr": "_P_SUM3 / _NOPE"}).json()
    assert r2["ok"] is False and "_NOPE" in r2["missing"]


# ── P0: calc results inherit the oldest input timestamp (no staleness laundering) ──

def test_calc_result_inherits_oldest_input_timestamp():
    from types import SimpleNamespace
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE
    # one store with two inputs of different age; the calc P = A + B must be
    # stamped with the OLDER of the two, not now()
    old_ts = "2020-01-01T00:00:00"
    new_ts = "2020-01-01T00:00:30"
    store = {
        1: {"name": "_A", "value": 10.0, "timestamp": new_ts},
        2: {"name": "_B", "value": 20.0, "timestamp": old_ts},   # the stale input
    }
    cfg = SimpleNamespace(load_calculated=lambda d: [{"name": "_P", "expr": "_A + _B"}])
    eng = CalcEngine(cfg, store_for=lambda d: store,
                     publishers=lambda: (None, None))
    eng.load("dev")
    eng.run("dev", "normal", store, topic_prefix="", bucket=None, device_tag=None,
            device_id="dev", mqtt_on=False, influx_on=False)
    calc = store[CALC_ADDR_BASE]
    assert calc["value"] == 30.0 and calc["calculated"] is True
    assert calc["timestamp"] == old_ts          # oldest input, NOT now()


def test_calc_dt_uses_monotonic_clock_not_wall(monkeypatch):
    """3.4.1: dt for rate/integral formulas is computed on time.monotonic(),
    so a wall-clock step (NTP/chrony) between two calc runs does NOT corrupt
    the derived value. We drive two runs, step the WALL clock wildly between
    them, and assert dt reflects only the monotonic delta."""
    from types import SimpleNamespace
    from multibus import calc_engine as ce
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE

    mono = {"t": 1000.0}
    monkeypatch.setattr(ce.time, "monotonic", lambda: mono["t"])
    monkeypatch.setattr(ce.time, "time", lambda: 5.0)      # wall frozen/absurd
    store = {1: {"name": "_E", "value": 100.0, "timestamp": "2020-01-01T00:00:00",
                 "mono": 1000.0}}
    # expose dt via the expression itself: result = dt
    cfg = SimpleNamespace(load_calculated=lambda d: [{"name": "_R", "expr": "dt"}])
    eng = CalcEngine(cfg, store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load("dev")
    eng.run("dev", "normal", store, topic_prefix="", bucket=None, device_tag=None,
            device_id="dev", mqtt_on=False, influx_on=False)      # first run: dt=0
    mono["t"] = 1005.0                                    # +5s monotonic
    monkeypatch.setattr(ce.time, "time", lambda: 9.0e9)  # wall jumps forward billions
    eng.run("dev", "normal", store, topic_prefix="", bucket=None, device_tag=None,
            device_id="dev", mqtt_on=False, influx_on=False)
    assert store[CALC_ADDR_BASE]["value"] == 5.0         # dt = monotonic delta, not wall


def test_calc_batch_carries_ts_and_mono_for_publishers():
    """3.3.4: the batch handed to the MQTT/Influx publishers carries the same
    ts/mono as the store entry — InfluxDB must stamp the point with the OLDEST
    input's time, never fall back to now() for an old value."""
    from types import SimpleNamespace
    from datetime import datetime
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE
    old_ts = "2020-01-01T00:00:00"
    new_ts = "2020-01-01T00:00:30"
    store = {
        1: {"name": "_A", "value": 10.0, "timestamp": new_ts, "mono": 200.0},
        2: {"name": "_B", "value": 20.0, "timestamp": old_ts, "mono": 100.0},
    }
    cfg = SimpleNamespace(load_calculated=lambda d: [{"name": "_P", "expr": "_A + _B"}])
    eng = CalcEngine(cfg, store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load("dev")
    batch = eng.run("dev", "normal", store, topic_prefix="", bucket=None,
                    device_tag=None, device_id="dev", mqtt_on=False, influx_on=False)
    item = batch[CALC_ADDR_BASE]
    assert item["ts"] == datetime.fromisoformat(old_ts).timestamp()   # oldest input
    assert item["mono"] == 100.0                                      # oldest mono
    assert item["ts"] == store[CALC_ADDR_BASE]["ts"]                  # same as store


def test_calc_with_no_timestamped_inputs_falls_back_to_now():
    from types import SimpleNamespace
    from datetime import datetime
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE
    store = {1: {"name": "_A", "value": 5.0}}   # no timestamp
    cfg = SimpleNamespace(load_calculated=lambda d: [{"name": "_P", "expr": "_A * 2"}])
    eng = CalcEngine(cfg, store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load("dev")
    eng.run("dev", "normal", store, topic_prefix="", bucket=None, device_tag=None,
            device_id="dev", mqtt_on=False, influx_on=False)
    calc = store[CALC_ADDR_BASE]
    assert calc["value"] == 10.0
    # a parseable recent ISO timestamp (fell back to now)
    assert datetime.fromisoformat(calc["timestamp"]).year >= 2020


# ── P1: calc registers evaluate on push-driven (mqtt) group ──────────────────

def test_calc_evaluates_on_mqtt_wildcard_group():
    from types import SimpleNamespace
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE
    store = {1: {"name": "_A", "value": 5.0, "timestamp": "2020-01-01T00:00:00"}}
    cfg = SimpleNamespace(load_calculated=lambda d: [
        {"name": "_P", "expr": "_A * 2", "poll_group": "normal"}])   # NOT 'mqtt'
    eng = CalcEngine(cfg, store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load("dev")
    # a push on the 'mqtt' group must still evaluate the 'normal'-group calc
    eng.run("dev", "mqtt", store, topic_prefix="", bucket=None, device_tag=None,
            device_id="dev", mqtt_on=False, influx_on=False)
    assert store[CALC_ADDR_BASE]["value"] == 10.0


@needs_tc
def test_saving_preserves_routing_and_decode(tmp_path):
    """A template ships derived measurements with a topic and an enum. Saving
    from the UI used to rebuild each entry from a fixed field list, so one save
    silently re-routed a template-shipped measurement and turned its text back
    into a bare code."""
    _cfg, client = make_app(tmp_path)
    body = {"calculated": [{
        "name": "status_text", "label": "Operating state",
        "expr": "1 + 1", "poll_group": "normal",
        "topic": "status/text", "measurement": "status",
        "enum": {"2": "Sleeping"}, "influxdb": False,
    }]}
    r = client.post("/api/devices/umg512/calculated", json=body)
    assert r.status_code == 200
    saved = Config(str(tmp_path / "config.yaml")).load_calculated("umg512")[0]
    assert saved["topic"] == "status/text"
    assert saved["measurement"] == "status"
    assert saved["enum"] == {"2": "Sleeping"}
    assert saved["influxdb"] is False


@needs_tc
def test_saving_keeps_category_aggregates_and_ui(tmp_path):
    """CALC-SAVE-1: the save rebuilt each entry from a fixed field list and
    dropped `category` (the section a value is grouped under), `aggregates`
    (the endpoint fan-out) and `ui` (dashboard card) — one save from the UI
    took every template-shipped calc out of its group (seen on a heat pump)."""
    _cfg, client = make_app(tmp_path)
    body = {"calculated": [{
        "name": "battery_power", "expr": "1 + 1", "category": "compressor",
        "aggregates": {"pack_total_power": "sum"},
        "ui": {"show_on_dashboard": True, "widget": "chart"},
    }]}
    r = client.post("/api/devices/umg512/calculated", json=body)
    assert r.status_code == 200
    saved = Config(str(tmp_path / "config.yaml")).load_calculated("umg512")[0]
    assert saved["category"] == "compressor"
    assert saved["aggregates"] == {"pack_total_power": "sum"}
    assert saved["ui"] == {"show_on_dashboard": True, "widget": "chart"}
    # and a save again from what the GET served changes nothing
    again = client.get("/api/devices/umg512/calculated").json()
    client.post("/api/devices/umg512/calculated", json=again)
    assert Config(str(tmp_path / "config.yaml")).load_calculated("umg512")[0] == saved


@needs_tc
def test_saving_rejects_a_bad_category_aggregates_or_ui(tmp_path):
    _cfg, client = make_app(tmp_path)
    for extra in ({"category": 5}, {"aggregates": {"x": "median"}},
                  {"aggregates": []}, {"ui": "chart"}):
        body = {"calculated": [{"name": "X", "expr": "1", **extra}]}
        assert client.post("/api/devices/umg512/calculated",
                           json=body).status_code == 422, extra


@needs_tc
def test_saving_rejects_a_wildcard_topic_and_an_empty_enum(tmp_path):
    _cfg, client = make_app(tmp_path)
    bad_topic = {"calculated": [{"name": "X", "expr": "1", "topic": "a/#"}]}
    assert client.post("/api/devices/umg512/calculated",
                       json=bad_topic).status_code == 422
    bad_enum = {"calculated": [{"name": "X", "expr": "1", "enum": {}}]}
    assert client.post("/api/devices/umg512/calculated",
                       json=bad_enum).status_code == 422


def test_round_decimals_bounded_and_results_finite():
    """F-08 (3.83.0): round(x, -10**8) made CPython build 10**(10**8) — a hang
    of the poller or the rules thread; a non-finite or oversized result must
    not leave the engine either (every sink chokes on inf/nan and >64-bit)."""
    ok, err, _r = ex.validate_expression("round(_P, -100000000)")
    assert ok is False and "round" in err               # rejected at save time
    ok, _e, _r = ex.validate_expression("round(_P, _N)")  # a measurement as n
    assert ok
    with pytest.raises(ex.ExpressionError):
        ex.evaluate("round(_P, _N)", lambda n: {'_P': 5.0, '_N': -100000000}[n])
    assert ex.evaluate("round(_P, _N)", lambda n: {'_P': 5.126, '_N': 2}[n]) == 5.13
    with pytest.raises(ex.ExpressionError):
        ex.evaluate("1e308 * 10", lambda n: None)          # inf
    with pytest.raises(ex.ExpressionError):
        ex.evaluate("2 ** 64 * 2 ** 64", lambda n: None)   # 128-bit int
    assert ex.evaluate("2 ** 62", lambda n: None) == 2 ** 62


# ── popcount (Seplos PIC derived counts, 3.85 Phase 2) ──────────────────────

def test_popcount_validates_and_evaluates():
    import multibus.expressions as ex
    ok, err, _refs = ex.validate_expression("popcount(balancing_bits)")
    assert ok, err
    assert ex.evaluate("popcount(x)", lambda n: {"x": 0b1011}.get(n)) == 3
    assert ex.evaluate("popcount(x, 255)", lambda n: {"x": 0x0104}.get(n)) == 1
    assert ex.evaluate("popcount(x)", lambda n: {"x": 0}.get(n)) == 0


def test_popcount_arity_rejected():
    import multibus.expressions as ex
    ok, _e, _r = ex.validate_expression("popcount()")
    assert not ok
    ok, _e, _r = ex.validate_expression("popcount(a, b, c)")
    assert not ok


def test_seplos_tap_template_counts_match_the_collector_math():
    """The template's shipped calculated registers reproduce the collector's
    derived fields: popcount of the balancing mask, the 27-term alarm_count,
    power = -I*V and cell delta in mV."""
    import json
    import multibus.expressions as ex
    tpl = json.load(open('multibus/device_templates/seplos_bms_v3_rtu_tap.json'))
    calcs = {c['name']: c for c in tpl['device_template']['calculated']}
    reg_names = [r['name'] for r in tpl['device_template']['registers']]
    ns = {n: 0 for n in reg_names}
    ns.update({'current': -2.78, 'pack_voltage': 53.18,
               'max_cell_voltage': 3.329, 'min_cell_voltage': 3.322,
               'balancing_bits': 0b0000000000000011,
               'alarm_pack_low_v': 1, 'alarm_soc_low': 1,
               'alarm_soc_prot': 1, 'failure_afe': 1})
    for c in calcs.values():                         # every expr validates
        ok, err, refs = ex.validate_expression(c['expr'])
        assert ok, f"{c['name']}: {err}"
        assert {r[0] if isinstance(r, tuple) else r for r in refs} <= set(reg_names)
    look = lambda n: ns.get(n)
    assert round(ex.evaluate(calcs['power']['expr'], look)) == 148
    assert round(ex.evaluate(calcs['cell_delta']['expr'], look)) == 7
    assert ex.evaluate(calcs['balancing_count']['expr'], look) == 2
    assert ex.evaluate(calcs['alarm_count']['expr'], look) == 2     # pack_low_v + soc_low
    assert ex.evaluate(calcs['protection_count']['expr'], look) == 1  # soc_prot
    assert ex.evaluate(calcs['failure_count']['expr'], look) == 1     # afe


def test_the_recipe_for_a_factor_in_another_register():
    """templates-advanced.md, "A scale that the device keeps in another register": its formulas, as written."""
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / 'docs' / 'templates-advanced.md').read_text()
    block = text.split('### A scale that the device keeps in another register')[1].split('```text\n')[1].split('```')[0]
    forms = {ln.split()[0]: ln.split(None, 1)[1].rsplit(None, 1)[0].strip() for ln in block.strip().splitlines()}
    here = {'power_raw': 57.5, 'ct_ratio': 40, 'current_l1_raw': 12}
    assert ex.evaluate(forms['power_active_total'], here.get) == 2300
    for code, amps in (0, 12), (1, 120), (2, 1200):
        assert ex.evaluate(forms['current_l1'], dict(here, range_code=code).get) == amps
    with pytest.raises(ex.MissingValue):
        ex.evaluate(forms['power_active_total'], {'power_raw': 57.5}.get)


@needs_tc
def test_a_device_says_how_many_of_its_values_are_calculated(tmp_path):
    """The Measurements tab counts what the editor lists: read and calculated (audit 2027-01, UI-17)."""
    _cfg, client = make_app(tmp_path)

    def entry():
        return next(d for d in client.get("/api/devices").json()["devices"] if d["id"] == "umg512")
    read = entry()["selected_registers"]
    assert entry()["calculated_registers"] == 0
    assert client.post("/api/devices/umg512/calculated", json={"calculated": [{"name": "TWICE", "expr": "1+1"}]}).status_code == 200
    assert entry()["calculated_registers"] == 1 and entry()["selected_registers"] == read
