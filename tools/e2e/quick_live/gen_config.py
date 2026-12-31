#!/usr/bin/env python3
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The configuration of quick_live's gateway: gen_config.py OUTDIR PASSWORD. Runs in the gateway's image
(it hashes as the page would). Every address is a container of the internal network mbg-next-net."""
import os
import sys

import yaml

sys.path.insert(0, '/app')
from multibus.auth import hash_password  # noqa: E402

BROKER, SIM, PORTAL = 'mbg-next-broker', 'mbg-next-sim', 'c0ffee000001'


def main(out, pw):
    h = hash_password(pw)
    cfg = {
        'config_version': '3.91.0',
        'modbus': {'host': '127.0.0.1', 'port': 15020, 'unit_id': 1, 'timeout': 1, 'retry_attempts': 1, 'enabled': False},
        'mqtt': {'enabled': True, 'broker': BROKER, 'port': 1883, 'username': 'quick', 'password': 'quick',
                 'topic_prefix': 'mbg/gw', 'default_topic_pattern': 'mbg/devices/{device}', 'ha_discovery_enabled': True, 'allow_write_entities': True},
        'influxdb': {'enabled': False, 'url': 'http://none.invalid:8086'},
        'ui': {'host': '0.0.0.0', 'port': 8080, 'timezone': 'Europe/Paris',
               'auth': {'enabled': True, 'username': 'admin', 'password': h, 'operator_username': 'oper', 'operator_password': h,
                        'viewer_username': 'view', 'viewer_password': h, 'lockout_threshold': 50}},
        'security': {'allow_writes': True},
        'devices': [
            {'id': 'gx', 'name': 'GX', 'template': 'victron_gx_mqtt', 'enabled': True,
             'connection': {'protocol': 'mqtt', 'broker': BROKER, 'port': 1883, 'topic': f'N/{PORTAL}/#',
                            'vars': {'portal': PORTAL, 'vebus': '276'}, 'stale_after_s': 20},
             'commands': [{'name': 'ess_setpoint', 'enabled': True, 'safe': {'value': 0}},
                          {'name': 'max_charge_current', 'enabled': True}],
             'channels': {'ess_setpoint': {'min_interval_s': 2}}},
            {'id': 'pump', 'name': 'Pompa', 'template': 'delta_vfd_el', 'enabled': True,
             'connection': {'protocol': 'tcp', 'host': SIM, 'port': 5503, 'unit_id': 1, 'timeout': 2, 'retry_attempts': 1},
             'commands': [{'name': n, 'enabled': True} for n in ('run_at', 'set_frequency', 'run', 'stop', 'run_forward')],
             'channels': {'motor': {'min_off_s': 0, 'max_starts_per_h': 1000}}},
        ],
        'endpoints': [
            {'id': 'pv', 'name': 'Parc', 'enabled': True, 'groups': [
                {'id': 'inverters', 'role': 'inverter', 'template': 'fronius_sunspec_inverter',
                 'units': [{'unit_id': 1, 'id': 'inv1', 'name': 'Invertor 1'}, {'unit_id': 2, 'id': 'inv2', 'name': 'Invertor 2'}],
                 'sources': [{'id': 'sunspec', 'protocol': 'tcp', 'host': SIM, 'port': 5502, 'timeout': 2,
                              'template': 'fronius_sunspec_inverter'}],
                 'commands': [{'name': 'power_limit'}, {'name': 'restore'}]}]}],
    }
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'config.yaml'), 'w') as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


if __name__ == '__main__':
    main(*sys.argv[1:3])
