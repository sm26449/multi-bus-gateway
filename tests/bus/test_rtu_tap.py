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
"""rtu_tap — the listen-only Modbus RTU observer.

Everything here runs against synthetic byte streams: the framer is pure
(bytes + timestamps in, frames out) and the reader's frame handler is called
directly, so no serial port is involved."""
from types import SimpleNamespace

from multibus.rtu_tap import (RtuFramer, RtuTapClient, TapReader, crc16,
                              frame_crc_ok)
from tests.serial_fakes import opened_late  # noqa: E402


def _fake_port(monkeypatch, cls):
    """``serial.Serial`` is ``cls`` for this file's own ports only: a reader another test left
    running (it opens its port again every few seconds) must not open, or be counted as, ours."""
    import serial

    def make(**kw):
        if not str(kw.get('port')).startswith('/dev/null-tap'):
            raise serial.SerialException(f"{kw.get('port')}: not this test's port")
        return cls(**kw)
    monkeypatch.setattr(serial, 'Serial', opened_late(make))


def adu(body: bytes) -> bytes:
    c = crc16(body)
    return body + bytes([c & 0xFF, (c >> 8) & 0xFF])


def req_read(unit, fc, addr, count):
    return adu(bytes([unit, fc, addr >> 8, addr & 0xFF, count >> 8, count & 0xFF]))


def resp_read(unit, fc, words):
    body = bytes([unit, fc, 2 * len(words)])
    for w in words:
        body += bytes([w >> 8, w & 0xFF])
    return adu(body)


def conn(port='/dev/null-tap', unit=1, **kw):
    return SimpleNamespace(serial_port=port, baudrate=9600, parity='N',
                           stopbits=1, bytesize=8, unit_id=unit,
                           stale_after_s=kw.get('stale_after_s', 30))


def make_pair(port, unit=1, registers=(), byte_order='big'):
    """A TapReader + attached client WITHOUT opening any serial port."""
    c = conn(port=port, unit=unit)
    reader = TapReader(c)
    client = RtuTapClient(conn_cfg=c, registers=list(registers), device_id='tap-dev')
    client._reader = reader                     # bypass the shared-port registry
    reader._clients[unit] = client
    client._registered = True
    reader._serial = SimpleNamespace(close=lambda: None)   # "open", never read
    return reader, client


def reg(address, name, data_type='uint16', **kw):
    d = {'address': address, 'name': name, 'label': name, 'unit': '',
         'data_type': data_type, 'poll_group': 'normal', 'scale': 1.0,
         'offset': 0.0, 'nan': None, 'monotonic': False, 'enum': None,
         'bits': None, 'mask': None, 'shift': None, 'scale_from': ''}
    d.update(kw)
    return SimpleNamespace(**d)


def test_crc_roundtrip_and_reject():
    f = req_read(1, 3, 100, 2)
    assert frame_crc_ok(f)
    assert not frame_crc_ok(f[:-1] + bytes([f[-1] ^ 0xFF]))
    assert not frame_crc_ok(b'\x01\x03')


def test_framer_extracts_complete_frames_regardless_of_chunking():
    fr = RtuFramer(baudrate=19200)
    f1, f2 = req_read(1, 3, 0, 1), resp_read(1, 3, [7])
    # a frame arriving in two chunks is emitted the moment it completes
    assert fr.feed(f1[:3], now=0.000) == []
    assert fr.feed(f1[3:], now=0.001) == [f1]
    # the PRODUCTION case: request + response glued into ONE read chunk
    # (pyserial returns ~50 ms batches; a whole exchange fits inside)
    assert fr.feed(f1 + f2, now=0.100) == [f1, f2]
    assert fr.dropped_bytes == 0


def test_framer_resyncs_after_mid_frame_attach():
    fr = RtuFramer(baudrate=19200)
    f2 = resp_read(1, 3, [7])
    # we attached mid-frame: a tail of garbage that validates at no length
    assert fr.feed(f2[3:], now=0.0) == []
    assert fr.flush(now=0.5) == []
    # the junk slides out as the next real frame arrives — stream realigns
    assert fr.feed(f2, now=1.0) == [f2]
    assert fr.dropped_bytes == len(f2) - 3


def test_request_response_pairing_dispatches_decoded_values():
    got = {}
    r, c = make_pair('/p1', unit=5, registers=[
        reg(100, 'voltage', 'uint16', scale=10.0, unit='V'),   # raw/10
        reg(101, 'current', 'int16'),
    ])
    c.publish_callback = lambda g, data: got.update(data)
    r._on_frame(req_read(5, 3, 100, 2), now=1.0)
    r._on_frame(resp_read(5, 3, [2315, 0xFFFE]), now=1.05)
    assert got[100]['value'] == 231.5
    assert got[101]['value'] == -2
    assert c.windows == 1 and c.updates == 2
    assert r.frames == 2 and r.crc_errors == 0 and r.orphans == 0


def test_int32_spans_two_words_and_partial_windows_are_skipped():
    got = {}
    r, c = make_pair('/p2', unit=1, registers=[
        reg(200, 'energy', 'uint32', register_type='input'),   # FC4 below: the input table
        reg(202, 'outside', 'uint16', register_type='input'),  # not in this window
    ])
    c.publish_callback = lambda g, data: got.update(data)
    r._on_frame(req_read(1, 4, 200, 2), now=0.0)
    r._on_frame(resp_read(1, 4, [0x0001, 0x86A0]), now=0.01)   # 100000
    assert got[100_000 + 200]['value'] == 100000      # store key: input table offset
    assert 202 not in got


def test_unpaired_response_is_an_orphan_and_bad_crc_is_counted():
    r, c = make_pair('/p3', unit=1, registers=[reg(0, 'x')])
    c.publish_callback = lambda g, data: None
    r._on_frame(resp_read(1, 3, [1]), now=0.0)        # response with no request
    assert r.orphans == 1
    bad = bytearray(req_read(1, 3, 0, 1)); bad[-1] ^= 0xFF
    r._on_frame(bytes(bad), now=0.1)
    assert r.crc_errors == 1


def test_late_response_does_not_pair():
    got = {}
    r, c = make_pair('/p4', unit=1, registers=[reg(10, 'v')])
    c.publish_callback = lambda g, data: got.update(data)
    r._on_frame(req_read(1, 3, 10, 1), now=0.0)
    r._on_frame(resp_read(1, 3, [9]), now=5.0)        # way past the window
    assert got == {} and r.orphans == 1


def test_write_observations_fc6_deduped_echo_and_fc16():
    got = {}
    r, c = make_pair('/p5', unit=2, registers=[
        reg(50, 'setpoint', 'uint16'), reg(60, 'a'), reg(61, 'b')])
    c.publish_callback = lambda g, data: got.update(data)
    w6 = adu(bytes([2, 6, 0, 50, 0x01, 0x2C]))        # write 300 @50
    r._on_frame(w6, now=0.0)
    assert 50 not in got                              # asked is not taken: the slave may refuse it
    r._on_frame(w6, now=0.01)                         # the slave's echo
    assert got[50]['value'] == 300
    assert r.writes_seen == 1                         # echo deduped
    body = bytes([2, 16, 0, 60, 0, 2, 4, 0, 7, 0, 8])
    r._on_frame(adu(body), now=1.0)
    assert 60 not in got
    r._on_frame(adu(body[:6]), now=1.02)              # the slave confirms: unit, function, start, count
    assert got[60]['value'] == 7 and got[61]['value'] == 8


def test_exception_responses_are_counted_not_dispatched():
    got = {}
    r, c = make_pair('/p6', unit=1, registers=[reg(0, 'x')])
    c.publish_callback = lambda g, data: got.update(data)
    r._on_frame(req_read(1, 3, 0, 1), now=0.0)
    r._on_frame(adu(bytes([1, 0x83, 2])), now=0.01)   # illegal data address
    assert r.exceptions == 1 and got == {}


def test_health_and_stats_shape():
    r, c = make_pair('/p7', unit=1, registers=[reg(0, 'x')])
    c.publish_callback = lambda g, data: None
    assert c.data_health()['status'] == 'stale'        # attached, nothing seen
    import time as _t
    t0 = _t.monotonic()
    r._on_frame(req_read(1, 3, 0, 1), now=t0)
    r._on_frame(resp_read(1, 3, [1]), now=t0 + 0.05)
    assert c.data_health()['status'] == 'ok'
    s = c.get_stats()
    assert s['mode'].startswith('rtu_tap') and s['successful_reads'] == 1
    assert s['bus']['port'] == '/p7'
    # the debug ring remembers the exchange
    kinds = [e['kind'] for e in c.recent_frames()]
    assert kinds[-2:] == ['request', 'response']


def test_driver_factory_builds_tap_client(tmp_path):
    """device_runtime routes protocol rtu_tap to RtuTapClient (template byte
    order resolved like any Modbus source)."""
    from multibus.device_runtime import driver_for
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path, extra_yaml="""
devices:
  - id: tapped
    name: Tapped meter
    connection: { protocol: rtu_tap, serial_port: /dev/ttyTAP0, unit_id: 7 }
""")
    dev = next(d for d in cfg.devices if d.id == 'tapped')
    src = dev.sources[0]

    class _TplReg:                                     # no template declared
        def get(self, tid): return None
        def byte_order_for(self, tid): return 'big'

    regs, groups = cfg.load_device_registers(dev)
    drv = driver_for(cfg, _TplReg(), dev, src, regs, groups, allow_nonlan=False)
    from multibus.rtu_tap import RtuTapClient as _C
    assert isinstance(drv, _C) and drv.unit_id == 7
    assert dev.protocol == 'rtu_tap'


def test_seplos_v3_template_decodes_pia_like_the_collector():
    """The bundled seplos_bms_v3_rtu_tap template, fed a synthetic PIA frame,
    must land on the collector's math: V/100, A/100 signed, SOC/10,
    cell V/1000, Kelvin/10 - 273.15."""
    import json
    tpl = json.load(open('multibus/device_templates/seplos_bms_v3_rtu_tap.json'))
    regs = [reg(x['address'], x['name'], x.get('data_type', 'uint16'),
                scale=x.get('scale', 1.0), offset=x.get('offset', 0.0),
                unit=x.get('unit', ''), register_type=x.get('register_type', 'holding'))
            for x in tpl['device_template']['registers']]
    r, c = make_pair('/seplos', unit=1, registers=regs)
    got = {}
    c.publish_callback = lambda g, data: got.update(
        {data[a]['register'].name: data[a]['value'] for a in data})
    # PIA: 18 words — 52.29 V, -12.34 A, SOC 34.5 %, avg cell 3.268 V,
    # avg cell temp 21.45 °C (2946 raw Kelvin*10)
    words = [5229, 65536 - 1234, 7730, 28000, 1234, 345, 1000, 42,
             3268, 2946, 3270, 3261, 2950, 2940, 0, 180, 80, 0]
    r._on_frame(req_read(1, 4, 0x1000, 18), now=0.0)
    r._on_frame(resp_read(1, 4, words), now=0.05)
    assert got['pack_voltage'] == 52.29
    assert got['current'] == -12.34
    assert got['soc'] == 34.5
    assert got['average_cell_voltage'] == 3.268
    assert abs(got['average_cell_temp'] - 21.45) < 0.01
    assert got['maxdiscurt'] == 180 and got['maxchgcurt'] == 80
    # PIB: 16 cells + 4 temps + skip 4 + ambient/mosfet = 26 words
    pib = [3265 + i for i in range(16)] + [2950, 2951, 2952, 2953] + [0]*4 + [2990, 3050]
    r._on_frame(req_read(1, 4, 0x1100, 26), now=1.0)
    r._on_frame(resp_read(1, 4, pib), now=1.05)
    assert got['cell_1'] == 3.265 and got['cell_16'] == 3.280
    assert abs(got['mosfet_temp'] - 31.85) < 0.01


def test_unpaired_response_dispatches_via_learned_shape():
    """A bus MASTER answers no requests — it emits its blocks unsolicited.
    The tap learns (fc, byte_count) -> address from the other units' paired
    exchanges and dispatches the master's unpaired responses through it;
    a shape seen at two addresses becomes ambiguous and never infers."""
    got = {}
    r, c = make_pair('/p8', unit=1, registers=[reg(0x1000, 'v', 'uint16', register_type='input')])
    c.publish_callback = lambda g, data: got.update(data)
    # unit 2's paired exchange teaches: (fc4, 2 bytes) -> 0x1000
    r._on_frame(req_read(2, 4, 0x1000, 1), now=0.0)
    r._on_frame(resp_read(2, 4, [111]), now=0.05)
    # unit 1 (our device, the master) emits the same shape with NO request
    r._on_frame(resp_read(1, 4, [222]), now=1.0)
    assert got[100_000 + 0x1000]['value'] == 222
    assert r.inferred == 1 and r.orphans == 0
    # a conflicting mapping poisons the shape: no more inference
    r._on_frame(req_read(2, 4, 0x2000, 1), now=2.0)
    r._on_frame(resp_read(2, 4, [5]), now=2.05)
    got.clear()
    r._on_frame(resp_read(1, 4, [9]), now=3.0)
    assert got == {} and r.orphans == 1


def req_coils(unit, addr, count):
    return adu(bytes([unit, 1, addr >> 8, addr & 0xFF, count >> 8, count & 0xFF]))


def resp_coils(unit, payload: bytes):
    return adu(bytes([unit, 1, len(payload)]) + payload)


def test_seplos_pic_coils_decode_like_the_collector():
    """FC01 PIC block: masks pack 16 bits LSB-first, status decodes to its
    label through mask+enum, FETs read ON/OFF, failures read 0/1 — and the
    master pack's unsolicited PIC dispatches via the learned shape."""
    import json
    tpl = json.load(open('multibus/device_templates/seplos_bms_v3_rtu_tap.json'))
    regs = []
    for x in tpl['device_template']['registers']:
        if x.get('register_type') != 'coil':
            continue
        regs.append(reg(x['address'], x['name'], x['data_type'],
                        mask=x.get('mask'), enum=x.get('enum'),
                        register_type='coil'))
    r, c = make_pair('/pic', unit=2, registers=regs)
    got = {}
    c.publish_callback = lambda g, data: got.update(
        {data[a]['register'].name: data[a]['value'] for a in data})
    # 18 bytes: cells 3+9 undervolt; balancing cells 1,2; status=Charge(bit1);
    # byte9 alarm_pack_low_v(bit6); byte15 fet_charge(bit1); byte17 failure_afe(bit1)
    payload = bytes([
        0b00000100, 0b00000010,   # bytes 0-1: undervolt mask = 0x0204 (cells 3, 10)
        0, 0,                     # overvolt
        0, 0,                     # cell temp
        0b00000011, 0,            # balancing: cells 1,2
        0b00000010,               # byte 8: status = Charge
        0b01000000,               # byte 9: pack_low_v
        0, 0, 0, 0,               # bytes 10-13
        0,                        # byte 14
        0b00000010,               # byte 15: fet_charge ON
        0,                        # byte 16
        0b00000010,               # byte 17: failure_afe
    ])
    r._on_frame(req_coils(2, 0x1200, 144), now=0.0)
    r._on_frame(resp_coils(2, payload), now=0.05)
    assert got['alarm_cell_undervolt'] == 0x0204
    assert got['balancing_bits'] == 0b11
    assert got['status'] == 'Charge'
    assert got['alarm_pack_low_v'] == 1 and got['alarm_pack_high_v'] == 0
    assert got['fet_charge'] == 'ON' and got['fet_discharge'] == 'OFF'
    assert got['failure_afe'] == 1 and got['failure_ntc'] == 0
    # the master's unsolicited PIC (no request) rides the learned shape
    got.clear()
    r2, c2 = make_pair('/pic2', unit=1, registers=regs)
    c2.publish_callback = lambda g, data: got.update(
        {data[a]['register'].name: data[a]['value'] for a in data})
    r2._on_frame(req_coils(3, 0x1200, 144), now=0.0)      # unit 3 teaches the shape
    r2._on_frame(resp_coils(3, bytes(18)), now=0.05)
    r2._on_frame(resp_coils(1, payload), now=1.0)         # master, unpaired
    assert r2.inferred == 1
    assert got['status'] == 'Charge'


def test_template_influx_parity_measurement_survives_the_seed(tmp_path):
    """The collector-parity measurement (seplos_battery) declared in template
    defaults must land on the seeded register, so enabling Influx at cutover
    continues the collector's series without re-typing 38 mappings."""
    from multibus.device_template import TemplateRegistry
    from multibus import device_seed
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path, extra_yaml="""
devices:
  - id: tap1
    template: seplos_bms_v3_rtu_tap
    connection: { protocol: rtu_tap, serial_port: /dev/null, unit_id: 1 }
""")
    tr = TemplateRegistry(builtin_dir='multibus/device_templates',
                          user_dir=str(tmp_path / 'none'))
    dev = next(d for d in cfg.devices if d.id == 'tap1')
    device_seed.autoselect_template_registers(cfg, tr, dev)
    regs, _g = cfg.load_device_registers(dev)
    by = {r.name: r for r in regs}
    assert by['pack_voltage'].influxdb_measurement == 'seplos_battery'
    assert by['cell_7'].influxdb_measurement == 'seplos_battery'
    assert by['alarm_cell_undervolt'].influxdb_measurement == ''   # not a collector field
    assert by['soc'].aggregates == {'pack_average_soc': 'avg', 'pack_min_soc': 'min',
                                    'pack_max_soc': 'max', 'pack_soc_spread': 'spread'}
    # 1.5.0 (cutover): publishing defaults ON — the template IS the writer now
    assert by['pack_voltage'].influxdb_enabled is True
    assert by['pack_voltage'].mqtt_enabled is True
    assert by['alarm_pack_low_v'].mqtt_enabled is False   # internal bit feeds counts only


def test_open_error_clears_once_the_port_opens(monkeypatch):
    """A tap that failed to open once (tty busy, wrong permissions) and then
    opened must stop reporting the old error — data flowing under a 'down'
    health/Test verdict is what the e2e caught."""
    import serial
    attempts = []

    class FakeSerial:
        def __init__(self, **kw):
            attempts.append(kw)
            if len(attempts) == 1:
                raise serial.SerialException("Permission denied")

        def read(self, n):
            import time as _t
            _t.sleep(0.01)
            return b''

        def close(self):
            pass

    _fake_port(monkeypatch, FakeSerial)
    reader = TapReader(conn(port='/dev/null-tap-reopen'))
    assert reader.register(1, object()) is False and 'Permission' in reader.open_error
    reader.unregister(1)
    assert reader.register(1, object()) is True
    assert reader.open_error == ''
    reader.unregister(1)


def test_reader_for_rebuilds_only_an_idle_reader_with_other_settings():
    from multibus import rtu_tap
    port = '/dev/null-tap-shared'
    rtu_tap._READERS.pop(port, None)
    a = rtu_tap.reader_for(conn(port=port))
    # units are built before any connects: same settings → the SAME reader
    assert rtu_tap.reader_for(conn(port=port, unit=2)) is a
    # idle, new baud → rebuilt with the new line settings
    c19 = conn(port=port)
    c19.baudrate = 19200
    b = rtu_tap.reader_for(c19)
    assert b is not a and b.baudrate == 19200
    # attached → never swapped out from under its devices
    b._clients[1] = object()
    assert rtu_tap.reader_for(conn(port=port)) is b
    rtu_tap._READERS.pop(port, None)


def test_a_tap_hears_a_bus_through_a_bridge_and_never_writes():
    """Over the network the bytes arrive in whatever pieces TCP likes; the
    CRC-driven framer does not care. The tap only reads, and reconnects when
    the bridge drops it."""
    import socket
    import threading
    import time as _t
    from multibus import rtu_tap
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', 0))
    srv.listen(2)
    port = srv.getsockname()[1]
    stream = req_read(1, 3, 100, 2) + resp_read(1, 3, [230, 50])
    written, accepted = [], []

    def serve():
        for _ in range(2):                      # the second accept is the reconnect
            s, _a = srv.accept()
            accepted.append(1)
            for i in range(0, len(stream), 3):  # torn into 3-byte pieces
                s.sendall(stream[i:i + 3])
                _t.sleep(0.005)
            s.settimeout(0.3)
            try:
                written.append(s.recv(64))
            except socket.timeout:
                pass
            s.close()
    threading.Thread(target=serve, daemon=True).start()

    c = SimpleNamespace(serial_port='', host='127.0.0.1', port=port, baudrate=9600,
                        parity='N', stopbits=1, bytesize=8, unit_id=1, stale_after_s=30)
    key = rtu_tap._reader_key(c)
    assert key == f'tcp:127.0.0.1:{port}'
    rtu_tap._READERS.pop(key, None)
    reader = rtu_tap.reader_for(c)
    assert reader.port == f'127.0.0.1:{port}'
    client = RtuTapClient(conn_cfg=c, registers=[reg(100, 'v'), reg(101, 'f')], device_id='tap-net')
    try:
        client.connect()
        deadline = _t.time() + 8
        while _t.time() < deadline and (len(accepted) < 2 or reader.frames < 4):
            _t.sleep(0.05)
        assert len(accepted) == 2                 # dropped, and came back
        assert reader.frames >= 4 and reader.crc_errors == 0
        assert client.windows >= 1
        assert written == [] or all(w == b'' for w in written)   # not one byte sent
    finally:
        client.disconnect()
        rtu_tap._READERS.pop(key, None)
        srv.close()


def test_a_window_feeds_only_the_rows_of_its_table():
    """coil 0, holding 0 and input 0 are three registers: FC3 feeds holding,
    FC4 input, FC1 coils — each under its own store key. A master reading in
    the other table than the map says is recorded, for Test to name it."""
    got = {}
    r, c = make_pair('/tables', unit=1, registers=[
        reg(0, 'h0', 'uint16'), reg(0, 'i0', 'uint16', register_type='input'),
        reg(0, 'c0', 'uint16', register_type='coil', mask=1)])
    c.publish_callback = lambda g, data: got.update({k: v['register'].name for k, v in data.items()})
    r._on_frame(req_read(1, 3, 0, 1), now=0.0)
    r._on_frame(resp_read(1, 3, [11]), now=0.01)
    r._on_frame(req_read(1, 4, 0, 1), now=0.1)
    r._on_frame(resp_read(1, 4, [22]), now=0.11)
    assert got == {0: 'h0', 100_000: 'i0'}
    assert c.table_mismatch is None
    # a map that says holding for what the master reads with FC4
    r2, c2 = make_pair('/tables2', unit=1, registers=[reg(10, 'v', 'uint16')])
    r2._on_frame(req_read(1, 4, 10, 1), now=0.0)
    r2._on_frame(resp_read(1, 4, [5]), now=0.01)
    assert c2.table_mismatch == {'heard': 'input', 'map': 'holding', 'address': 10}
    assert c2.get_stats()['table_mismatch']['heard'] == 'input'


def _wait(cond, within=10.0):
    import time as _t
    end = _t.monotonic() + within
    while _t.monotonic() < end:
        if cond():
            return True
        _t.sleep(0.02)
    return cond()


def test_a_port_missing_at_start_is_opened_when_it_appears(monkeypatch):
    """A USB adapter plugged in after the gateway started (or a PTY made a
    moment later) stayed down for good: nothing tried to open it again."""
    import serial
    attempts = []

    class FakeSerial:
        def __init__(self, **kw):
            attempts.append(kw)
            if len(attempts) <= 2:
                raise serial.SerialException("could not open port: No such file or directory")

        def read(self, n):
            import time as _t
            _t.sleep(0.01)
            return b''

        def close(self):
            pass

    _fake_port(monkeypatch, FakeSerial)
    monkeypatch.setattr(TapReader, 'REOPEN_S', 0.05)
    reader = TapReader(conn(port='/dev/null-tap-late'))
    assert reader.register(1, object()) is False and 'No such file' in reader.open_error
    assert _wait(lambda: reader._serial is not None and reader.open_error == '')
    assert len(attempts) == 3
    reader.unregister(1)


def test_an_adapter_pulled_out_and_back_is_read_again(monkeypatch):
    import serial
    opened, reads = [], []

    class FakeSerial:
        def __init__(self, **kw):
            opened.append(kw)

        def read(self, n):
            import time as _t
            reads.append(len(opened))
            if len(opened) == 1 and len(reads) == 3:
                raise serial.SerialException("device reports readiness to read but returned no data")
            _t.sleep(0.01)
            return b''

        def close(self):
            pass

    _fake_port(monkeypatch, FakeSerial)
    monkeypatch.setattr(TapReader, 'REOPEN_S', 0.05)
    # another test's reader, still running and opening its port again and again
    stray = TapReader(conn(port='/dev/ttyTAP'))
    stray.register(1, object())
    reader = TapReader(conn(port='/dev/null-tap-yank'))
    assert reader.register(1, object()) is True
    assert _wait(lambda: len(opened) == 2 and reads and reads[-1] == 2)
    reader.unregister(1)
    stray.unregister(1)


def test_a_quick_stop_and_start_leaves_one_loop(monkeypatch):
    import threading as _th

    class FakeSerial:
        def __init__(self, **kw):
            pass

        def read(self, n):
            import time as _t
            _t.sleep(0.01)
            return b''

        def close(self):
            pass

    _fake_port(monkeypatch, FakeSerial)
    port = '/dev/null-tap-twice'
    reader = TapReader(conn(port=port))
    for _ in range(3):
        assert reader.register(1, object()) is True
        reader.unregister(1)
    assert reader.register(1, object()) is True
    assert _wait(lambda: sum(1 for t in _th.enumerate() if t.name == f"rtu-tap:{port}" and t.is_alive()) == 1)
    reader.unregister(1)


def test_a_device_whose_port_opened_late_reads_as_connected(monkeypatch):
    """The reader opened the port on its own, the values flowed, and the device
    still said "not connected": its flag was the first open's answer."""
    import serial
    from multibus import rtu_tap
    attempts = []

    class FakeSerial:
        def __init__(self, **kw):
            attempts.append(kw)
            if len(attempts) == 1:
                raise serial.SerialException("could not open port: No such file or directory")

        def read(self, n):
            import time as _t
            _t.sleep(0.01)
            return b''

        def close(self):
            pass

    _fake_port(monkeypatch, FakeSerial)
    monkeypatch.setattr(TapReader, 'REOPEN_S', 0.05)
    port = '/dev/null-tap-flag'
    rtu_tap._READERS.pop(port, None)
    client = RtuTapClient(conn_cfg=conn(port=port), registers=[], device_id='late')
    assert client.connect() is False and client.connected is False
    assert _wait(lambda: client.connected is True)
    client.disconnect()
    assert client.connected is False


def test_a_monotonic_register_decodes_through_the_tap():
    """DUP-19 (closed 2026-11-07): the tap's monotonic block imported a class that
    never existed (`CounterFilter`), so the first `monotonic: true` row raised
    inside the decode and the WHOLE window was dropped, every poll. The counter
    row must decode like any other, through a MonotonicFilter."""
    from multibus.codec.counter_filter import MonotonicFilter
    got = []
    _, client = make_pair('/dev/not-opened', registers=[reg(0, 'energy', monotonic=True),
                                                         reg(1, 'power')])
    client.publish_callback = lambda kind, data: got.append(data)
    client._ingest_window(0, [100, 7], 1.0)
    client._ingest_window(0, [120, 8], 2.0)
    assert len(got) == 2, got                                   # both windows published
    names = {r['register'].name: r['value'] for r in got[-1].values()}
    assert names['energy'] == 120 and names['power'] == 8
    assert all(isinstance(f, MonotonicFilter) for f in client._counter_filters.values()) \
        and client._counter_filters
