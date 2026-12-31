#!/usr/bin/env python3
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Two SunSpec inverters (port 5502, units 1 and 2) and a pump drive (port 5503, unit 1) over
Modbus TCP, for quick_live: every write is logged with its values, and each unit fails as asked.

HTTP on :8099 (the harness only):
  GET  /state              {unit: {name: raw register}, log: [{ts, unit, fc, address, values, applied}]}
  POST /fault              {"unit": "inv1", "mode": M}; M = null (none) | silent (hears nothing, answers
                           nothing) | deaf (writes are applied, never answered) | refuse (writes get
                           exception 4) | ignore (writes are answered, not applied) | slow (every answer 0.5 s late)
  POST /poke               {"unit": "inv1", "address": N, "value": V}: another master wrote it directly
  POST /clear              empties the log

An inverter drops its own limit WMaxLimPct_RvrtTms seconds after a limit is enabled, as the real one does.
"""
import asyncio
import json
import struct
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


def words(text, n):
    raw = text.encode().ljust(2 * n, b'\0')[:2 * n]
    return struct.unpack('>' + 'H' * n, raw)


class Unit:
    def __init__(self, name, regs):
        self.name, self.regs, self.mode, self.revert_at = name, dict(regs), None, None

    def write(self, addr, vals):
        for i, v in enumerate(vals):
            self.regs[addr + i] = v
        if self.name == 'pump':
            if 8193 in range(addr, addr + len(vals)):
                self.regs[8450] = self.regs[8193]
            self.regs[8451] = self.regs[8450] if self.regs[8192] in (6, 10) else 0
        elif 40236 in range(addr, addr + len(vals)) or 40234 in range(addr, addr + len(vals)):
            t = self.regs[40234]
            self.revert_at = time.monotonic() + t if self.regs[40236] == 1 and t else None

    def tick(self):
        if self.revert_at and time.monotonic() >= self.revert_at:
            self.revert_at = None
            self.regs[40236] = 0                 # the percentage stays, the limit is off
            LOG.append({'ts': time.time(), 'unit': self.name, 'fc': 0, 'address': 40236, 'values': [0], 'applied': 'own timer'})


def inverter(name, power):
    r = {a: 0 for a in range(40000, 40300)}
    r.update({40071: 120, 40072: 40, 40073: 40, 40074: 40, 40075: 0xFFFF, 40076: 4010, 40077: 4012, 40078: 4008, 40079: 2310,
              40080: 2315, 40081: 2308, 40082: 0xFFFF, 40083: power, 40085: 5000, 40086: 0xFFFE, 40087: power, 40091: 100, 40092: 0xFFFE,
              40094: 41000, 40096: 105, 40097: 0xFFFF, 40098: 6200, 40099: 0xFFFF, 40100: power + 90, 40102: 38, 40103: 41, 40107: 4, 40108: 4,
              40227: 123, 40231: 1, 40232: 10000, 40250: 0xFFFE, 40255: 0xFFFE, 40256: 0xFFFE, 40261: 2, 40272: 500, 40273: 60000,
              40274: power // 2, 40292: 500, 40293: 60000, 40294: power // 2})
    for a, t in ((40004, 'Simulated'), (40020, 'Inverter'), (40052, name)):
        r.update({a + i: w for i, w in enumerate(words(t, 16))})
    return Unit(name, r)


LOG = []
PUMP = {a: 0 for r in (range(512, 530), range(8192, 8200), range(8448, 8470)) for a in r}
PUMP.update({512: 3, 8192: 1})
UNITS = {'inv1': inverter('inv1', 5200), 'inv2': inverter('inv2', 4800), 'pump': Unit('pump', PUMP)}
PORTS = {5502: {1: 'inv1', 2: 'inv2'}, 5503: {1: 'pump'}}


async def serve(port, reader, writer):
    try:
        while True:
            tid, _p, length, uid = struct.unpack('>HHHB', await reader.readexactly(7))
            pdu = await reader.readexactly(length - 1)
            u = UNITS.get(PORTS[port].get(uid, ''))
            if u is None or u.mode == 'silent':
                continue
            if u.mode == 'slow':
                await asyncio.sleep(0.5)
            fc, body = pdu[0], pdu[1:]
            if fc in (3, 4):
                addr, n = struct.unpack('>HH', body[:4])
                got = [u.regs.get(addr + i) for i in range(n)]
                out = bytes([fc | 0x80, 2]) if None in got else bytes([fc, 2 * n]) + struct.pack('>' + 'H' * n, *got)
            elif fc in (6, 16):
                addr = struct.unpack('>H', body[:2])[0]
                n = (len(body) - 5) // 2
                vals = list(struct.unpack('>H', body[2:4]) if fc == 6 else struct.unpack('>' + 'H' * n, body[5:]))
                applied = u.mode not in ('refuse', 'ignore')
                if applied:
                    u.write(addr, vals)
                LOG.append({'ts': time.time(), 'unit': u.name, 'fc': fc, 'address': addr, 'values': vals, 'applied': applied})
                if u.mode == 'deaf':
                    continue
                out = bytes([fc | 0x80, 4]) if u.mode == 'refuse' else bytes([fc]) + body[:4]
            else:
                out = bytes([fc | 0x80, 1])
            writer.write(struct.pack('>HHHB', tid, 0, len(out) + 1, uid) + out)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


class Http(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _say(self, doc):
        raw = json.dumps(doc).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        inv = {n: {'pct': u.regs[40232], 'revert_s': u.regs[40234], 'enabled': u.regs[40236], 'mode': u.mode}
               for n, u in UNITS.items() if n != 'pump'}
        p = UNITS['pump']
        self._say({**inv, 'pump': {'word': p.regs[8192], 'freq': p.regs[8193], 'mode': p.mode}, 'log': list(LOG), 'now': time.time()})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path == '/fault':
            UNITS[d['unit']].mode = d.get('mode')
        elif self.path == '/poke':
            UNITS[d['unit']].write(int(d['address']), [int(d['value'])])
        elif self.path == '/clear':
            LOG.clear()
        self._say({'ok': True})


async def main():
    for port in PORTS:
        await asyncio.start_server(lambda r, w, p=port: serve(p, r, w), '0.0.0.0', port)
    Thread(target=ThreadingHTTPServer(('0.0.0.0', 8099), Http).serve_forever, daemon=True).start()
    print('plant_sim up', flush=True)
    while True:
        for u in UNITS.values():
            u.tick()
        await asyncio.sleep(0.2)


if __name__ == '__main__':
    asyncio.run(main())
