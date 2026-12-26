# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A CAN device is alive by its own frames, not by the bus's (AUD-ACQ-3)."""
import time

from multibus.devices.device_registry import client_is_live
from tests.canbus.test_can_client import client


def test_an_inverter_talking_does_not_hide_a_dead_battery():
    c, got = client()
    c.connected = True
    ours = next(iter(c._by_frame))
    now = time.monotonic()
    c.on_frame(ours[0], ours[1], False, False, bytes(8), now_mono=now - 3600)
    for i in range(5):
        c.on_frame(0x7AA, False, False, False, bytes(8), now_mono=now - i)
    assert c.unknown_frames == 5 and c.data_health()['status'] == 'stale' and not client_is_live(c)
    c.on_frame(ours[0], ours[1], False, False, bytes(8), now_mono=now)
    assert c.data_health()['status'] == 'ok' and client_is_live(c)


def test_only_foreign_frames_is_nothing_heard():
    c, got = client()
    c.connected = True
    c.on_frame(0x7AA, False, False, False, bytes(8))
    assert c.frames == 1 and c.data_health()['status'] == 'stale' and c.get_stats()['last_success_ts'] is None
