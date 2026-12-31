# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Arming while writes are off: still refused (403, the same words), and the answer
carries what the guided dialog needs (ADR-0046)."""
from tests.rules.test_ov_boot_tuning_api import OV, _Inverter, _rule_app, needs_tc


@needs_tc
def test_arming_with_writes_off_names_the_prerequisite(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='shadow')
    cfg.security.allow_writes = False
    r = client.put('/api/rules/ov-inv1', json=dict(OV, mode='armed'))
    assert r.status_code == 403 and rt.rules['ov-inv1'].mode == 'shadow'
    detail = r.json()['detail']
    assert 'allow_writes' in detail['errors'][0]
    assert [(p['id'], p['met'], p['fix']['url']) for p in detail['prerequisites']] == [
        ('allow_writes', False, '/api/config/security')]
