# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A counter that is one part of a total (``part_of``, ADR-0098, CNT-PART-1): a Fronius inverter
answers its total in the register of the first string while it wakes up or falls asleep. The
figures are invented, with the ratios between total and strings that let it through."""
import copy
import time
import types

import pytest

from multibus.catalog.device_template import parse_template, validate_template
from multibus.codec.counter_filter import PartGuard, energy_unit, part_rule
from multibus.codec.register_parser import RegisterParser
from multibus.core.config.models import SelectedRegister
from multibus.devices.device_runtime import apply_template_hygiene
from multibus.devices.device_seed import seed_row
from multibus.transports.modbus.modbus_client import RegisterPoller, part_rules

RULE = {'total': 'total', 'others': ['string2']}


class Conn:
    """A device: address → 32-bit value; an address in ``silent`` does not answer."""
    config = types.SimpleNamespace(max_gap=0, illegal_registers=[], drop_all_zero=False)

    def __init__(self, **v):
        self.v, self.silent = v, set()

    def read_registers(self, start, count, *_a, **_k):
        words = []
        for name, addr in ADDR.items():
            if start <= addr < start + count:
                if name in self.silent:
                    return None
                words += [int(self.v[name]) >> 16, int(self.v[name]) & 0xFFFF]
        return words

    def record_event(self, *_a):
        pass


# as on a real inverter: the second string is another read than the first (a gap of more than ten words)
ADDR = {'total': 10, 'string1': 100, 'string2': 120}


def reg(name, **kw):
    return SelectedRegister(address=ADDR[name], name=name, label=name, unit='Wh', data_type='uint32', poll_group='g',
                            monotonic=True, **kw)


def pollers(conn, rows=None, **shared):
    """The total in one poll group, the strings in another, as on a real device."""
    rows = rows or [reg('total'), reg('string1', part_of=RULE), reg('string2')]
    rules, known = part_rules(rows), {}
    return [RegisterPoller(n, 60, [r for r in rows if (r.name == 'total') == (n == 'ac')], conn, RegisterParser('big'),
                           lambda *a: None, rules=rules, part_known=known) for n in ('ac', 'mppt')]


@pytest.fixture
def clock(monkeypatch):
    """The time of the pollers and of the guards, moved by hand."""
    now = types.SimpleNamespace(t=1000.0)
    monkeypatch.setattr(time, 'monotonic', lambda: now.t)
    orig = PartGuard.__init__
    monkeypatch.setattr(PartGuard, '__init__', lambda self, *a, **k: orig(self, *a, **{**k, 'clock': lambda: now.t}))
    return now


def sweep(p):
    return {d['register'].name: d['value'] for d in p._poll_registers().values()}


@pytest.mark.parametrize("total,one,two", [
    (29000000, 20000100, 8999900),      # a step of 45 %, which the counter filter lets through
    (98000000, 50256000, 47743904),     # a step of 95 %, which three reads confirm
    (31000000, 20602000, 10398010),    # just over the 50 % where the counter filter begins to ask
])
def test_the_total_in_the_first_string_is_never_published(total, one, two, clock):
    c = Conn(total=total, string1=one, string2=two)
    ac, mppt = pollers(c)
    sweep(ac)
    assert sweep(mppt)['string1'] == one
    c.v['string1'] = total
    for _ in range(90):                                   # an hour and a half of it
        clock.t += 60
        sweep(ac)
        assert sweep(mppt) == {'string1': one, 'string2': two}
    c.v.update(string1=one + 10, total=total + 10)
    sweep(ac)
    assert sweep(mppt)['string1'] == one + 10             # and no reset was adopted on the way back
    assert not mppt._counter_filters[mppt.registers[0].key].just_reset


def test_started_while_the_device_says_it_nothing_is_published_until_the_true_value():
    c = Conn(total=29000000, string1=29000000, string2=8999900)
    ac, mppt = pollers(c)
    assert sweep(mppt) == {'string2': 8999900}            # the total is not read yet: wait
    sweep(ac)
    assert sweep(mppt) == {'string2': 8999900}            # it is the total, and there is no good value to keep
    c.v['string1'] = 20000100
    assert sweep(mppt)['string1'] == 20000100


def test_the_other_part_is_read_first_in_the_same_sweep():
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac)
    assert sweep(mppt)['string1'] == 20000100


def test_the_total_was_read_a_little_earlier():
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    c.v['string1'] = 29000000 + 400                       # the last watt-hours before dusk
    assert sweep(mppt)['string1'] == 20000100


def test_one_string_only_is_the_total():
    c = Conn(total=5000000, string1=5000000, string2=0)
    ac, mppt = pollers(c)
    sweep(ac)
    assert sweep(mppt)['string1'] == 5000000


def test_a_new_plant_and_a_real_reset_are_not_held():
    c = Conn(total=900, string1=500, string2=400)         # the first day: everything within a kWh
    ac, mppt = pollers(c)
    sweep(ac)
    assert sweep(mppt)['string1'] == 500
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    c.v.update(total=300000, string1=200000, string2=100000)      # another inverter
    for _ in range(3):
        sweep(ac)
        last = sweep(mppt)
    assert last['string1'] == 200000


def test_a_total_that_never_answers_hides_nothing_for_long_and_a_wrong_one_is_taken_back(clock):
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    c.v.update(total=29006000, string1=29006000)          # the total moved on, its group does not answer any more
    for _ in range(3):
        clock.t += 60
        assert sweep(mppt)['string1'] == 29006000 or clock.t < 1200      # still fresh: 6 kWh apart is judged as it is
    ac, mppt = pollers(c)
    c.v['string1'] = 20000100
    sweep(ac), sweep(mppt)
    c.v['string1'] = 29006000
    clock.t += 600                                        # the last total is old now
    c.silent.add('total')
    seen = []
    for _ in range(20):
        seen.append(sweep(mppt)['string1'])
        clock.t += 60
    assert seen[0] == 20000100 and seen[14] == 20000100
    c.silent.clear()
    sweep(ac)
    assert sweep(mppt)['string1'] == 20000100             # proved wrong: back to the last proved value
    c.v['string1'] = 20000110
    assert sweep(mppt)['string1'] == 20000110             # and the way back is no reset
    assert not mppt._counter_filters[mppt.registers[0].key].just_reset


def test_without_a_total_it_waits_then_shows_and_is_taken_back(clock):
    c = Conn(total=29000000, string1=29000000, string2=8999900)
    c.silent.add('total')
    ac, mppt = pollers(c)
    for i in range(20):
        got = sweep(mppt).get('string1')
        assert got == (None if i < 15 else 29000000), i
        clock.t += 60
    c.silent.clear()
    sweep(ac)
    assert 'string1' not in sweep(mppt)                   # it was the total: no value is better
    c.v['string1'] = 20000100
    assert sweep(mppt)['string1'] == 20000100


def test_a_night_is_not_a_wait(clock):
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    clock.t += 600
    assert sweep(mppt)['string1'] == 20000100             # the total is old: a wait begins, then it sleeps
    clock.t += 14 * 3600
    c.v.update(string1=29000000 + 9000, total=29000000 + 9000)
    assert sweep(mppt)['string1'] == 20000100             # first read of the morning, before the total
    sweep(ac)
    assert sweep(mppt)['string1'] == 20000100


def test_a_string_that_is_not_there_any_more_does_not_freeze_the_other(clock):
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    c.silent.add('string2')                               # another inverter, with one string
    c.v.update(total=40000000, string1=40000000)
    for _ in range(25):
        clock.t += 60
        sweep(ac)
        last = sweep(mppt)
    assert last['string1'] == 40000000


def test_a_frame_of_zeros_teaches_nothing():
    c = Conn(total=29000000, string1=0, string2=0)
    c.config = types.SimpleNamespace(max_gap=0, illegal_registers=[], drop_all_zero=True)
    ac, mppt = pollers(c)
    sweep(ac)
    assert sweep(mppt) == {} and set(mppt._part_known) == {'total'}
    assert mppt.registers[0].key not in mppt._counter_filters
    c.v['string1'] = 29000000
    c.silent.add('string2')
    assert sweep(mppt) == {}                              # no zero of the night speaks for the second string


def test_the_units_are_made_the_same():
    now = time.monotonic()
    known = {'total': (29000000.0, now, 60), 'string2': (8999900.0, now, 60)}         # kept in Wh
    assert PartGuard(RULE, known, 'kWh').check(29000.0) == 'repeat'
    assert PartGuard(RULE, known, 'MWh').check(29.0) == 'repeat'
    assert PartGuard(RULE, known, 'kWh').check(20000.1) == 'ok'
    assert energy_unit('mWh') != energy_unit('MWh')

    def rows(**units):
        out = [reg('total'), reg('string1', part_of=RULE), reg('string2')]
        for r in out:
            r.unit = units.get(r.name, r.unit)
        return out
    assert part_rules(rows(total='kWh')) and not part_rules(rows(total='varh')) and not part_rules(rows(total='mWh'))


def test_without_the_total_or_the_other_string_selected_there_is_no_rule():
    for left_out in ('total', 'string2'):
        rows = [r for r in (reg('total'), reg('string1', part_of=RULE), reg('string2')) if r.name != left_out]
        assert part_rules(rows) == {}
        c = Conn(total=29000000, string1=20000100, string2=8999900)
        assert sweep(pollers(c, rows)[1])['string1'] == 20000100


def test_said_once_an_episode(caplog):
    c = Conn(total=29000000, string1=20000100, string2=8999900)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    caplog.set_level('INFO')
    for _ in range(2):
        c.v['string1'] = 29000000
        sweep(mppt), sweep(mppt), sweep(mppt)
        c.v['string1'] = 20000100
        sweep(mppt)
    assert sum('answers its total here' in r.message for r in caplog.records) == 2


def bundled():
    import json
    import pathlib
    import multibus
    p = pathlib.Path(multibus.__file__).parent / 'device_templates' / 'fronius_sunspec_inverter.json'
    return json.loads(p.read_text(encoding='utf-8'))


def test_the_fronius_template_declares_it_and_a_device_made_before_gets_it():
    tpl = parse_template(bundled())
    row = next(r for r in tpl.registers if r.name == 'energy_dc_mppt1')
    want = {'total': 'energy_active_generated', 'others': ['energy_dc_mppt2']}
    assert row.part_of == want and row.to_dict()['part_of'] == want
    assert 'part_of' not in seed_row(row)                 # it is the template's: a device takes it from there each time

    def sel(name, addr):
        return SelectedRegister(address=addr, name=name, label=name, unit='Wh', data_type='uint32', poll_group='slow')
    regs = [sel('energy_active_generated', 40093), sel('energy_dc_mppt1', 40275), sel('energy_dc_mppt2', 40295)]
    _, changed = apply_template_hygiene(regs, tpl)
    assert regs[1].part_of == want and 'energy_dc_mppt1:part_of' in changed
    regs = [sel('my_total', 40093), sel('energy_dc_mppt1', 40275), sel('east', 40295)]      # renamed by the operator
    apply_template_hygiene(regs, tpl)
    assert regs[1].part_of == {'total': 'my_total', 'others': ['east']}
    regs[2].name = 'west'                                                                   # renamed again
    apply_template_hygiene(regs, tpl)
    assert regs[1].part_of == {'total': 'my_total', 'others': ['west']}
    regs = [sel('energy_dc_mppt1', 40275), sel('energy_dc_mppt2', 40295)]                   # the total is not read
    apply_template_hygiene(regs, tpl)
    assert regs[0].part_of is None


@pytest.mark.parametrize("rule,says", [
    ({'total': 'energy_active_generated'}, "must be {total"),
    ('energy_active_generated', "must be {total"),
    ({'total': 'nothing_such', 'others': ['energy_dc_mppt2']}, "'nothing_such' does not match"),
    ({'total': 'energy_dc_mppt1', 'others': ['energy_dc_mppt2']}, "different counters"),
    ({'total': 'energy_active_generated', 'others': ['energy_active_generated']}, "different counters"),
])
def test_a_rule_that_cannot_work_is_refused(rule, says):
    d = copy.deepcopy(bundled())
    next(r for r in d['device_template']['registers'] if r['name'] == 'energy_dc_mppt1')['part_of'] = rule
    assert any(says in e for e in validate_template(d)), validate_template(d)


def test_part_rule_reads_only_what_is_whole():
    assert part_rule(RULE) == RULE
    for bad in (None, {}, [], 'x', {'total': '', 'others': ['a']}, {'total': 'a', 'others': []}, {'total': 'a', 'others': 'b'}):
        assert part_rule(bad) is None


def test_a_selection_replaced_while_it_runs_keeps_what_the_template_adds():
    """HYG-RELOAD-1: a save on the Measurements page, or another interval, gave the driver the rows of
    the file as they are; the flags the template adds were gone until the next start."""
    from multibus.devices.device_runtime import hygiene_of
    from multibus.transports.modbus.modbus_client import ModbusClient
    m = ModbusClient.__new__(ModbusClient)
    m.prepare_registers = hygiene_of({'t': parse_template(bundled())}, 't')
    m.update_registers([SelectedRegister(address=a, name=n, label=n, unit='Wh', data_type='uint32', poll_group='slow') for n, a in (
        ('energy_active_generated', 40093), ('energy_dc_mppt1', 40275), ('energy_dc_mppt2', 40295))])
    one = m.registers[1]
    assert one.monotonic and one.part_of == {'total': 'energy_active_generated', 'others': ['energy_dc_mppt2']}


def test_every_driver_prepares_a_replaced_selection():
    import inspect
    from multibus.transports.can.can_client import CanClient
    from multibus.transports.http.http_client import HttpClient
    from multibus.transports.modbus.modbus_client import ModbusClient
    from multibus.transports.modbus.rtu_tap import RtuTapClient
    from multibus.transports.mqtt.mqtt_input import MqttInputClient
    from multibus.vendors.seplos_v2 import SeplosV2Client
    for cls in (CanClient, HttpClient, ModbusClient, RtuTapClient, MqttInputClient, SeplosV2Client):
        assert 'prepared(self, registers)' in inspect.getsource(cls.update_registers), cls.__name__


def test_the_rule_stays_with_the_register_when_two_names_are_swapped():
    regs = [SelectedRegister(address=a, name=n, label=n, unit='Wh', data_type='uint32', poll_group='slow') for n, a in (
        ('energy_active_generated', 40093), ('energy_dc_mppt2', 40275), ('energy_dc_mppt1', 40295))]
    apply_template_hygiene(regs, parse_template(bundled()))
    assert regs[1].part_of == {'total': 'energy_active_generated', 'others': ['energy_dc_mppt1']} and regs[2].part_of is None


def test_a_yaml_map_keeps_it():
    from multibus.catalog.yaml_import import parse_yaml
    got = parse_yaml("""
registers:
  - {name: total, address: 10, unit: Wh, data_type: uint32, monotonic: true, scale_from: sf}
  - {name: string1, address: 20, unit: Wh, data_type: uint32, monotonic: true, scale_from: sf2, part_of: {total: total, others: [string2]}}
  - {name: string2, address: 40, unit: Wh, data_type: uint32, monotonic: true, scale_from: sf2}
""")
    one = next(r for r in got['registers'] if r['name'] == 'string1')
    assert one['part_of'] == RULE and one['scale_from'] == 'sf2'


def test_a_value_let_in_unproved_is_no_baseline_when_the_true_one_comes_back(clock):
    """A small second string: the step back from the total is under 1 %, which the counter filter would hold."""
    c = Conn(total=10000000, string1=9950000, string2=50000)
    ac, mppt = pollers(c)
    sweep(ac), sweep(mppt)
    c.silent.add('string2')
    c.v['string1'] = 10000000
    for _ in range(22):
        clock.t += 60
        sweep(ac)
        last = sweep(mppt)
    assert last['string1'] == 10000000                    # nobody to say otherwise for a quarter of an hour
    c.silent.clear()
    c.v['string1'] = 9950000
    assert sweep(mppt)['string1'] == 9950000


def test_the_wait_begins_anew_after_a_verdict(clock):
    c = Conn(total=29000000, string1=29000000, string2=8999900)
    ac, mppt = pollers(c)
    sweep(mppt)                                           # waits for the total
    for _ in range(20):
        clock.t += 60
        sweep(ac)
        assert 'string1' not in sweep(mppt)
    c.silent.add('string2')
    for _ in range(5):
        clock.t += 60
        assert 'string1' not in sweep(mppt)
