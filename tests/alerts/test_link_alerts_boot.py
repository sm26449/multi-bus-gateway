# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A3-02 (ADR-0060): a device or a sink that is already down when the gateway
starts is alerted — after a boot grace — instead of never. The down alert used to
need a connected→disconnected transition, and the first observation has none."""
from multibus.outputs.alerting import link_alerts
from multibus.outputs.alerting.link_alerts import DOWN_GRACE_S, LinkAlertTracker


class Log:
    def __init__(self):
        self.lines = []

    def add(self, level, src, msg, kind='', ts=None):
        self.lines.append((level, msg))


def _tracker(elev=None):
    fired, clock = [], [0.0]
    t = LinkAlertTracker(lambda *a, **k: fired.append((a[1], k.get('episode'), bool(k.get('resolves')))),
                         Log(), clock=lambda: clock[0],
                         sun=(lambda pk: elev[0]) if elev is not None else None)
    return t, fired, clock


def _feed(t, clock, pk, connected, seconds, step=10.0):
    for _ in range(int(seconds // step)):
        t.update(pk, pk, connected, 'device' if pk.startswith('dev:') else 'sink', enabled=True)
        clock[0] += step


def test_a_device_down_from_the_first_second_is_alerted_after_the_boot_grace():
    t, fired, clock = _tracker()
    _feed(t, clock, 'dev:x', False, link_alerts.FIRST_DOWN_GRACE_S - 10)
    assert fired == []                                   # the boot grace is longer than the normal one
    _feed(t, clock, 'dev:x', False, 30)
    assert fired == [('dev:x:down', 'dev:x', False)]
    _feed(t, clock, 'dev:x', False, 600)
    assert len(fired) == 1                               # once
    _feed(t, clock, 'dev:x', True, 20)
    assert fired[-1] == ('dev:x:up', 'dev:x', True)       # and its recovery


def test_the_boot_grace_is_longer_than_the_normal_one():
    assert link_alerts.FIRST_DOWN_GRACE_S > DOWN_GRACE_S


def test_a_sink_down_at_start_is_alerted():
    t, fired, clock = _tracker()
    _feed(t, clock, 'influx', False, link_alerts.FIRST_DOWN_GRACE_S + 20)
    assert fired == [('influx:down', 'sink:influx', False)]


def test_a_device_that_comes_up_within_the_boot_grace_says_nothing():
    t, fired, clock = _tracker()
    _feed(t, clock, 'dev:x', False, 60)
    _feed(t, clock, 'dev:x', True, 600)
    assert fired == []


def test_a_sleeper_down_at_a_night_start_stays_silent():
    t, fired, clock = _tracker(elev=[-20.0])
    _feed(t, clock, 'dev:pv', False, 3 * 3600)
    assert fired == []


def test_a_device_up_at_start_keeps_the_normal_grace():
    t, fired, clock = _tracker()
    _feed(t, clock, 'dev:x', True, 30)
    _feed(t, clock, 'dev:x', False, DOWN_GRACE_S + 20)
    assert fired == [('dev:x:down', 'dev:x', False)]


def test_a_sleeper_first_seen_quiet_at_dawn_waits_for_the_sun():
    """A night deploy: the DataManager is asleep at the first observation; the sun
    passes -1° long before it wakes. That must not alert every morning."""
    elev = [-20.0]
    t, fired, clock = _tracker(elev=elev)
    _feed(t, clock, 'dev:pv', False, 3600)
    for e in (-0.5, 1.0, 3.0):
        elev[0] = e
        _feed(t, clock, 'dev:pv', False, 1200)
    assert fired == []


def test_a_sleeper_first_seen_quiet_at_dusk_stays_silent():
    elev = [3.0]
    t, fired, clock = _tracker(elev=elev)
    _feed(t, clock, 'dev:pv', False, 1800)
    assert fired == []


def test_a_sleeper_first_seen_quiet_by_day_is_down():
    elev = [30.0]
    t, fired, clock = _tracker(elev=elev)
    _feed(t, clock, 'dev:pv', False, link_alerts.FIRST_DOWN_GRACE_S + 20)
    assert fired == [('dev:pv:down', 'dev:pv', False)]


def test_a_device_with_nothing_to_read_raises_no_boot_down():
    t, fired, clock = _tracker()
    for _ in range(60):
        t.update('dev:x', 'x', False, 'device', enabled=True, idle=True)
        clock[0] += 10
    assert fired == []


def test_an_idle_device_that_gets_something_to_read_and_is_down_is_alerted():
    t, fired, clock = _tracker()
    for _ in range(30):
        t.update('dev:x', 'x', False, 'device', enabled=True, idle=True)
        clock[0] += 10
    _feed(t, clock, 'dev:x', False, link_alerts.FIRST_DOWN_GRACE_S + 20)
    assert fired == [('dev:x:down', 'dev:x', False)]
