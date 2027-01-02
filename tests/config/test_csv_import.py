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
"""CSV register-map importer: parsing, aliases, and template round-trip."""
import pytest

from multibus.codec.value_decode import apply_corrections
from multibus.csv_import import parse_csv
from multibus.canonical_fields import guess_canonical
from multibus.device_template import validate_template
from multibus.yaml_import import parse_yaml


def _template(regs):
    return {"device_template": {"id": "csv_dev", "name": "CSV Device", "registers": regs}}


def test_imported_csv_auto_canonicalizes():
    """End-to-end user flow: import a cryptic vendor CSV, then auto-canonicalize.
    Classification is driven by the descriptive labels; a comms-config row that
    isn't a measurement must stay unmapped (None), never guessed."""
    csv = (
        "address,name,label,unit,type,scale\n"
        "0,Uln1,Voltage L1-N,V,float,1\n"
        "6,Ull12,Voltage L1-L2,V,float,1\n"
        "8,Il2,Current L2,A,float,1\n"
        "14,Ptot,Active power total,kW,float,1\n"
        "18,Qtot,Reactive power total,kvar,float,1\n"   # kvar must not read as apparent
        "20,Stot,Apparent power total,kVA,float,1\n"
        "26,EimpT,Active energy import,kWh,float,1\n"
        "30,ErimpT,Reactive energy import,kvarh,float,1\n"
        "32,ThdU1,Voltage THD L1,%,float,1\n"
        "36,Sernum,Serial number,,uint32,1\n"
        "38,ComBaud,RS485 baud rate,,uint16,1\n"        # comms config → stays None
    )
    regs = parse_csv(csv)["registers"]
    got = {r["name"]: guess_canonical(name=r["name"], label=r.get("label", ""),
                                      unit=r.get("unit", ""))
           for r in regs}
    assert got == {
        "Uln1": "voltage_l1_n", "Ull12": "voltage_l1_l2", "Il2": "current_l2",
        "Ptot": "power_active_total", "Qtot": "power_reactive_total",
        "Stot": "power_apparent_total", "EimpT": "energy_active_import",
        "ErimpT": "energy_reactive_import", "ThdU1": "thd_voltage_l1",
        "Sernum": "serial", "ComBaud": None,
    }


def test_basic_comma_with_aliases_and_hex():
    csv = ("Register,Name,Description,Unit,Type,Factor\n"
           "0x0000,V_L1,Voltage L1-N,V,float32,1\n"
           "40,P_total,Total power,W,int32,0.1\n"
           "19000,Freq,Frequency,Hz,u16,0.01\n")
    r = parse_csv(csv)
    assert r['errors'] == []
    regs = {x['name']: x for x in r['registers']}
    assert regs['V_L1']['address'] == 0 and regs['V_L1']['data_type'] == 'float'
    assert regs['P_total']['address'] == 40 and regs['P_total']['data_type'] == 'int32'
    assert regs['P_total']['scale'] == 10.0
    assert regs['Freq']['data_type'] == 'uint16'          # 'u16' alias
    assert regs['V_L1']['label'] == 'Voltage L1-N'         # 'Description' -> label


def test_semicolon_delimiter_and_type_aliases():
    r = parse_csv("addr;name;type\n100;A;dword\n102;B;word\n")
    regs = {x['name']: x for x in r['registers']}
    assert regs['A']['data_type'] == 'uint32'
    assert regs['B']['data_type'] == 'uint16'


def test_bad_rows_are_skipped_with_warnings_not_fatal():
    csv = "addr,name,type\n1,Good,float\nbad,BadAddr,float\n,,\n5,,float\n"
    r = parse_csv(csv)
    assert [x['name'] for x in r['registers']] == ['Good']
    assert len(r['warnings']) >= 2 and r['errors'] == []


def test_http_json_path_gets_synthetic_addresses():
    csv = "name,json_path,unit\nP,Body.Data.PowerReal_P_Sum,W\nF,Body.Data.Frequency,Hz\n"
    r = parse_csv(csv)
    addrs = [x['address'] for x in r['registers']]
    assert addrs == [0, 1]
    assert r['registers'][0]['json_path'] == 'Body.Data.PowerReal_P_Sum'


def test_missing_required_columns_is_fatal():
    r = parse_csv("foo,bar\n1,2\n")
    assert r['registers'] == [] and r['errors']


def test_duplicate_address_name_skipped():
    r = parse_csv("addr,name\n1,A\n1,A\n2,B\n")
    assert len(r['registers']) == 2


def test_parsed_registers_validate_as_a_template():
    csv = ("address,name,label,unit,type,scale,category\n"
           "0,volt,Voltage,V,float,1,voltage\n"
           "2,power,Power,W,int32,10,power\n")
    r = parse_csv(csv)
    assert validate_template(_template(r['registers'])) == []


def test_default_data_type_applied_when_type_missing_or_unknown():
    r = parse_csv("addr,name\n1,A\n2,B\n", default_data_type='uint16')
    assert all(x['data_type'] == 'uint16' for x in r['registers'])


def test_sm16_sm32_validate_as_template_types():
    """sm16/sm32 (signed-magnitude, 3.17.0) are decoded by RegisterParser and
    passed through by yaml_import — CSV alias table and template validator must
    accept them too, or a community map previews fine and then fails on save
    (audit 2026-08-14)."""
    r = parse_csv("addr,name,type\n1,A,sm16\n2,B,sm32\n")
    assert [x['data_type'] for x in r['registers']] == ['sm16', 'sm32']
    assert not r['warnings']
    assert validate_template(_template(r['registers'])) == []


def _read(header, factor, raw=830):
    """raw, read through the map a CSV with this factor column makes."""
    r = parse_csv(f"address;name;unit;type;{header}\n52;watts;W;float;{factor}\n")
    assert r['errors'] == [] and not r['refused'], r
    assert validate_template(_template(r['registers'])) == []
    return apply_corrections(raw, r['registers'][0])


@pytest.mark.parametrize('header', ['multiplier', 'Multiply by', 'GAIN', 'factor'])
@pytest.mark.parametrize('factor, value', [('0.1', 83), ('0,1', 83), ('-0,1', -83), ('10', 8300), ('1', 830), ('1e-2', 8.3), ('', 830), ('-', 830)])
def test_a_multiplier_multiplies(header, factor, value):
    """FE-01: 830 × 0.1 is 83 W, not 8300."""
    assert _read(header, factor) == pytest.approx(value, rel=1e-12)


@pytest.mark.parametrize('factor, value', [('0.1', 8300), ('10', 83), ('-10', -83), ('2,5', 332)])
def test_a_scale_stays_the_divisor(factor, value):
    assert _read('scale', factor) == pytest.approx(value) and _read('Divisor', factor) == pytest.approx(value)


def test_a_small_multiplier_is_stored_as_a_round_divisor():
    assert parse_csv("addr,name,gain\n1,a,0.00001\n")['registers'][0]['scale'] == 100000.0


@pytest.mark.parametrize('header, factor, said', [
    ('multiplier', '0', "multiplier '0' is zero"), ('scale', '0,0', "scale '0,0' is zero"),
    ('gain', '1,000', "gain '1,000' can be read as 1000 or as 1.000"), ('factor', 'x10', "factor 'x10' is not a number"),
    ('scale', 'nan', "scale 'nan' is not a number"), ('Scale factor', '0.1', "'Scale factor' does not say")])
def test_a_factor_that_cannot_be_taken_is_refused_by_name(header, factor, said):
    r = parse_csv(f"address;name;{header}\n1;bad;{factor}\n2;ok;\n")
    assert [x['name'] for x in r['registers']] == ['ok']
    assert len(r['refused']) == 1 and r['refused'][0].startswith('line 2 (bad): ') and said in r['refused'][0]
    assert r['refused'][0] in r['warnings']


def test_two_factor_columns():
    r = parse_csv("address,name,scale,multiplier\n1,both,10,0.1\n2,one,1,0.1\n3,other,10,\n4,none,,\n")
    assert {x['name']: x.get('scale') for x in r['registers']} == {'one': 10.0, 'other': 10.0, 'none': None}
    assert "'scale' (10) and 'multiplier' (0.1) both give a factor" in r['refused'][0]
    assert 'scale' in r['columns'] and 'multiplier' in r['columns']
    assert parse_csv("address,name,factor,gain\n1,both,2,3\n")['refused']


def test_the_preview_works_the_factor_out_on_a_row_of_the_map():
    r = parse_csv("address,name,unit,type,multiplier\n1,v,V,uint16,1\n2,sn,,string,0.5\n3,p,W,int32,0.1\n")
    assert r['scaling'] == [{'column': 'multiplier', 'op': 'multiply', 'factor': 0.1, 'name': 'p', 'unit': 'W', 'raw': 1000, 'value': 100.0}]
    assert parse_csv("address,name,scale\n1,p,10\n")['scaling'][0]['op'] == 'divide'
    assert parse_csv("address,name\n1,p\n")['scaling'] == []


def test_yaml_reads_a_factor_as_csv_does():
    r = parse_yaml("- {reg: 1, name: a, factor: 0.1}\n- {reg: 2, name: b, scale: 10}\n- {reg: 3, name: c}\n"
                   "- {reg: 4, name: d, gain: 0}\n- {reg: 5, name: e, scale: 10, gain: 0.5}\n")
    assert {x['name']: x['scale'] for x in r['registers']} == {'a': 10.0, 'b': 10.0, 'c': 1.0}
    assert [x.split(':')[0] for x in r['refused']] == ['d', 'e'] and [x['op'] for x in r['scaling']] == ['multiply', 'divide']


# ── what a wrong table or word order would read (audit 2027-01, F06 and F07) ──

MAP = 'address,name,unit,type,scale,{h},fc\n52,total_active_power,W,uint32,10,{o},{fc}\n'


@pytest.mark.parametrize('fc, table', [('04', 'input'), ('FC04', 'input'), ('0x04', 'input'), ('fc 4', 'input'), ('Input Register', 'input'),
                                       ('03', None), ('3/6/16', None), ('0x03, 0x10', None), ('02', 'discrete'), ('01/05', 'coil')])
def test_a_function_code_is_read_as_vendors_write_it(fc, table):
    if ',' in fc:
        fc = f'"{fc.replace("0x10", "16")}"'
    got = parse_csv(MAP.format(h='note', o='', fc=fc))
    assert got['registers'][0].get('register_type') == table and not got['refused']


@pytest.mark.parametrize('fc', ['43', 'analog', '3/4'])
def test_a_table_that_is_not_understood_is_refused_not_read_from_the_holding_registers(fc):
    got = parse_csv(MAP.format(h='note', o='', fc=fc))
    assert got['registers'] == [] and 'holding (FC3)' in got['refused'][0]


def test_a_block_column_may_be_a_chapter_of_the_manual():
    text = 'address,name,block\n1,a,Grid\n2,b,Battery\n'
    assert len(parse_csv(text)['registers']) == 2
    assert parse_csv(text.replace('Grid', 'input').replace('Battery', 'input'))['registers'][0]['register_type'] == 'input'


@pytest.mark.parametrize('head', ['word_order', 'Byte Order', 'endianness'])
@pytest.mark.parametrize('said, order', [('CDAB', 'little'), ('word-swapped', 'little'), ('ABCD', 'big'), ('DCBA', 'dcba')])
def test_the_word_order_the_file_gives_is_kept(head, said, order):
    assert parse_csv(MAP.format(h=head, o=said, fc=4))['byte_order'] == order


def test_two_word_orders_or_an_unclear_one_stop_the_import():
    two = MAP.format(h='word_order', o='CDAB', fc=4) + '54,b,W,uint32,1,ABCD,4\n'
    assert 'CDAB (line 2) and ABCD (line 3)' in parse_csv(two)['errors'][0]
    assert 'little endian' in parse_csv(MAP.format(h='word_order', o='little endian', fc=4))['errors'][0]
    one = MAP.format(h='word_order', o='CDAB', fc=4) + '54,b,W,uint16,1,AB,4\n'      # one register: no word order
    assert parse_csv(one)['byte_order'] == 'little'


def test_a_yaml_map_follows_the_same_reading_of_the_table():
    rows = 'registers:\n- {name: a, address: 1, fc: "04"}\n- {name: b, address: 2, fc: "3/4"}\n- {name: c, address: 3}\n'
    got = parse_yaml(rows)
    assert [(r['name'], r.get('register_type')) for r in got['registers']] == [('a', 'input'), ('c', None)] and 'b:' in got['refused'][0]
