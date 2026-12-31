#!/usr/bin/env python3
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A Victron GX (Venus OS dbus-flashmq) simulator for several portals.

    gx_sim.py --broker HOST --portals P1,P2,... [--delay 0.3] [--log /out/gx_writes.jsonl]

- answers `R/<portal>/keepalive` by publishing an `N/` value for every
  register the victron_gx_mqtt template reads (ess_mode=1, dvcc=1, ...);
- echoes every `W/<portal>/<path>` write to `N/<portal>/<path>` after
  --delay seconds and LOGS it (one JSON line per write: what the
  scripts read back with gxWrites);
- publishes a heartbeat (battery power) every 2 s so the source stays alive;
- `sim/<portal>/set` {"<register name>": value, ...} changes a value and
  publishes it (to make a guard refuse);
- `--slow PORTAL=SECONDS` echoes that portal's writes later (a write
  holds its bus for seconds, so a rule decides while it runs).

Runs in the gateway image (paho); the template is read from the mounted tree.
"""
import argparse
import json
import random
import threading
import time

import paho.mqtt.client as mqtt

TEMPLATE = '/app/multibus/device_templates/victron_gx_mqtt.json'
VEBUS = '276'
DEFAULTS = {
    'soc': 75.0, 'battery_power': 120.0, 'battery_voltage': 53.1, 'battery_current': 2.3,
    'battery_temperature': 21.0, 'battery_status': 1, 'ess_state': 10, 'active_soc_limit': 10,
    'dvcc': 1, 'ac_input_source': 1, 'ess_setpoint': 0.0, 'max_charge_current': 420.0,
    'max_charge_power': -1, 'max_discharge_power': -1, 'max_feed_in_power': -1,
    'min_soc_limit': 10, 'ess_mode': 1, 'battery_life_state': 9, 'grid_connected': 1,
    'bms_connection_lost': 0,
}


def load_paths():
    with open(TEMPLATE) as f:
        t = json.load(f)['device_template']
    return {r['name']: r['topic'] for r in t['registers'] if r.get('topic')}


class Sim:
    def __init__(self, a):
        self.a = a
        self.paths = load_paths()                 # name -> 'N/{portal}/...'
        self.state = {p: {} for p in a.portals}   # portal -> 'path' (no N/ prefix) -> value
        self.by_name = {}
        for p in a.portals:
            for name, topic in self.paths.items():
                path = topic.replace('{portal}', p).replace('{vebus}', VEBUS).split('/', 2)[2]
                self.state[p][path] = DEFAULTS.get(name, 0.0)
                self.by_name[(p, name)] = path
        self.log_lock = threading.Lock()
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='mbg-next-gxsim')
        self.c.on_connect = self.on_connect
        self.c.on_message = self.on_message

    def pub(self, portal, path, value):
        self.c.publish(f'N/{portal}/{path}', json.dumps({'value': value}), qos=0, retain=False)

    def pub_all(self, portal):
        for path, v in list(self.state[portal].items()):
            self.pub(portal, path, v)

    def on_connect(self, c, u, flags, rc, props=None):
        c.subscribe('R/+/keepalive')
        c.subscribe('W/#')
        c.subscribe('sim/+/set')
        print(f'gx_sim connected rc={rc} portals={self.a.portals}', flush=True)

    def log(self, rec):
        with self.log_lock, open(self.a.log, 'a') as f:
            f.write(json.dumps(rec) + '\n')

    def on_message(self, c, u, m):
        parts = m.topic.split('/', 2)
        if len(parts) < 2 or parts[1] not in self.state:
            return
        portal = parts[1]
        if parts[0] == 'R':
            threading.Thread(target=self.pub_all, args=(portal,), daemon=True).start()
        elif parts[0] == 'W' and len(parts) == 3:
            raw = m.payload.decode('utf-8', 'replace')
            try:
                d = json.loads(raw)
                value = d.get('value') if isinstance(d, dict) else d
            except ValueError:
                value = raw
            self.log({'ts': time.time(), 'portal': portal, 'path': parts[2], 'value': value, 'payload': raw})

            def echo(path=parts[2], v=value):
                self.state[portal][path] = v
                self.pub(portal, path, v)
            threading.Timer(self.a.slow.get(portal, self.a.delay), echo).start()
        elif parts[0] == 'sim' and m.topic.endswith('/set'):
            try:
                d = json.loads(m.payload)
            except ValueError:
                return
            for name, v in (d or {}).items():
                path = self.by_name.get((portal, name))
                if path:
                    self.state[portal][path] = v
                    self.pub(portal, path, v)
            self.log({'ts': time.time(), 'portal': portal, 'sim_set': d})

    def heartbeat(self):
        bp = self.paths['battery_power'].split('/', 2)[2]
        while True:
            time.sleep(2)
            for p in self.a.portals:
                v = round(100 + random.random() * 50, 1)
                self.state[p][bp] = v
                self.pub(p, bp, v)

    def run(self):
        while True:
            try:
                self.c.connect(self.a.broker, 1883, 30)
                break
            except OSError:
                time.sleep(0.5)
        threading.Thread(target=self.heartbeat, daemon=True).start()
        self.c.loop_forever()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--broker', required=True)
    ap.add_argument('--portals', required=True)
    ap.add_argument('--delay', type=float, default=0.3)
    ap.add_argument('--log', default='/out/gx_writes.jsonl')
    ap.add_argument('--slow', default='', help='PORTAL=SECONDS,… echo delay per portal')
    a = ap.parse_args()
    a.portals = [p for p in a.portals.split(',') if p]
    a.slow = {k: float(v) for k, _, v in (x.partition('=') for x in a.slow.split(',') if x)}
    Sim(a).run()
