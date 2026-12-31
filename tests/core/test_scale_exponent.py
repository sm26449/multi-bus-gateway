# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""SF-NAN-1: one decision on whether a scale factor counts, for what is read and
for what is written. An unavailable factor drops the value and refuses the command."""
import json
from types import SimpleNamespace

import pytest

from multibus.control.commands import parse_command_def, run_command
from multibus.core.config import SelectedRegister
from multibus.codec.register_parser import RegisterParser
from multibus.transports.modbus.modbus_client import RegisterPoller


def _rows(**sf):
    def row(address, name, dt, **kw):
        return SelectedRegister(**{**dict(address=address, name=name, label=name, unit='', data_type=dt,
                                          poll_group='controls', register_type='holding'), **kw})
    return [row(40232, 'limit', 'uint16', scale_from='limit_sf'), row(40250, 'limit_sf', 'int16', **sf)]


class _Conn:
    config = None

    def __init__(self, *factors):
        self.factors, self.mem, self.writes = list(factors), {40232: 7500}, []

    def read_registers(self, address, count, register_type='holding', stop_event=None, **kw):
        if address <= 40250 < address + count:
            f = self.factors.pop(0) if len(self.factors) > 1 else self.factors[0]
            if f is None:
                return None
            self.mem[40250] = f & 0xFFFF
        return [self.mem.get(address + i, 0) for i in range(count)]

    def write(self, address, register_type='holding', values=None, **kw):
        self.writes.append((address, list(values)))
        self.mem.update({address + i: v for i, v in enumerate(values)})
        return True, None


def _poller(conn, together, **sf):
    rows = _rows(**sf)
    p = RegisterPoller('controls', 3600, rows, conn, RegisterParser('big'), lambda *a: None)
    one = [{'start': 40232, 'end': 40250, 'count': 19, 'register_type': 'holding', 'registers': rows}]
    two = [{'start': r.address, 'end': r.address, 'count': 1, 'register_type': 'holding', 'registers': [r]} for r in rows]
    p._read_groups = one if together else two
    return p


def _limit(p):
    return {d['register'].name: d['value'] for d in p._poll_registers().values()}.get('limit')


UNAVAILABLE = [(0, {'nan': [0]}), (0, {'nan': 0}), (-32768, {'nan': True}), (-32768, {}), (11, {}),
               (3, {'valid_max': 2}), (-5, {'valid_min': -3})]


@pytest.mark.parametrize("together", [True, False], ids=["one-read", "two-reads"])
@pytest.mark.parametrize("raw,sf", UNAVAILABLE)
def test_an_unavailable_factor_drops_the_value(raw, sf, together):
    assert _limit(_poller(_Conn(raw), together, **sf)) is None           # never 7500


@pytest.mark.parametrize("together", [True, False], ids=["one-read", "two-reads"])
@pytest.mark.parametrize("raw,sf,want", [(0, {}, 7500), (0, {'nan': True}, 7500), (-2, {'nan': [0]}, 75), (1, {}, 75000)])
def test_a_factor_of_zero_counts_unless_a_sentinel_says_otherwise(raw, sf, want, together):
    assert _limit(_poller(_Conn(raw), together, **sf)) == pytest.approx(want)


def test_a_factor_that_became_unavailable_drops_the_value_a_lost_read_does_not():
    p = _poller(_Conn(-2, 0, -2, None), False, nan=[0])
    assert [_limit(p) for _ in range(4)] == [75, None, 75, 75]


CMD = parse_command_def("limit", {"params": {"value": {"min": 0, "max": 100, "required": True}},
                                  "writes": [{"register": "limit", "value": "${value}"}],
                                  "verify": [{"read": "limit", "expect": "${value}"}]})


@pytest.mark.parametrize("raw,sf", UNAVAILABLE)
def test_a_command_without_its_factor_is_refused(raw, sf):
    conn = _Conn(raw)
    res = run_command(CMD, {'value': 50}, conn, {r.name: r for r in _rows(**sf)}, sleep=lambda s: None)
    assert res['status'] == 'rejected' and 'scale factor' in res['reason'], res
    assert conn.writes == []


@pytest.mark.parametrize("raw,sf,want", [(-2, {'nan': [0]}, 5000), (0, {}, 50), (0, {'nan': True}, 50)])
def test_a_command_writes_by_a_factor_that_counts(raw, sf, want):
    conn = _Conn(raw)
    res = run_command(CMD, {'value': 50}, conn, {r.name: r for r in _rows(**sf)}, sleep=lambda s: None)
    assert res['status'] == 'success' and conn.writes == [(40232, [want])], res


# ── the same decision on the other ways in ───────────────────────────────────

def _mqtt():
    from multibus.transports.mqtt.mqtt_input import MqttInputClient
    regs = [SelectedRegister(address=1, name='limit', label='', unit='', data_type='float', poll_group='g', topic='t',
                             json_path='v', scale_from='limit_sf'),
            SelectedRegister(address=2, name='limit_sf', label='', unit='', data_type='float', poll_group='g', topic='t',
                             json_path='sf', nan=[0])]
    c = MqttInputClient(mqtt_cfg={'broker': 'b', 'topic': 't', 'keepalive': False}, registers=regs, poll_groups={})
    got = {}
    c.publish_callback = lambda g, data: got.update({d['register'].name: d['value'] for d in data.values()})

    def say(**doc):
        got.clear()
        c._on_message(None, None, SimpleNamespace(topic='t', payload=json.dumps(doc).encode(), retain=False))
        return got.get('limit')
    return c, say


def test_an_mqtt_source_drops_it_too():
    c, say = _mqtt()
    assert say(v=7500, sf=-2) == pytest.approx(75)
    assert say(v=7500) == pytest.approx(75)                              # not said: as it was
    assert say(v=7500, sf=0) is None and 'limit_sf' not in c._sf_last_good
    assert say(v=7500, sf=-2) == pytest.approx(75)
    assert say(v=7500, sf=None) is None                                  # said to be unavailable


def test_a_listen_only_tap_drops_it_too():
    from multibus.transports.modbus.rtu_tap import RtuTapClient
    rows = _rows(valid_max=2)
    tap = RtuTapClient(conn_cfg=SimpleNamespace(unit_id=1, serial_port='/dev/null', baudrate=9600), registers=rows, poll_groups={},
                       byte_order='big', device_id='t')
    got = {}
    tap.publish_callback = lambda g, data: got.update({d['register'].name: d['value'] for d in data.values()})
    for factor, want in ((-2, 75), (3, None), (11, None), (-2, 75)):
        got.clear()
        tap._ingest_window(40232, [7500] + [0] * 17 + [factor & 0xFFFF], 1.0)
        assert got.get('limit') == (pytest.approx(want) if want else None), factor


@pytest.mark.parametrize("said", [False, True, "N/A", "", {"a": 1}, float("nan")])
def test_a_factor_said_but_no_number_is_not_available(said):
    """SF-NAN-2: false was taken for 0, and "N/A" left the last good factor in use."""
    c, say = _mqtt()
    assert say(v=7500, sf=-2) == pytest.approx(75)
    assert say(v=7500, sf=said) is None and 'limit_sf' not in c._sf_last_good
    assert say(v=7500, sf="-2") == pytest.approx(75)                     # a number written as text
    assert say(v=7500) == pytest.approx(75)
