# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""NIGHT-DEV-1: a device read through a datalogger that sleeps at night is asleep in the dark,
not down; a night wake of the datalogger neither resolves nor reopens its episode."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from multibus.catalog.template_facts import protocol_hint_errors
from multibus.outputs.alerting import sun_sleep
from multibus.outputs.alerting.episode_probes import probe
from multibus.outputs.alerting.link_alerts import DOWN_GRACE_S, LinkAlertTracker
from tests.alerts.test_episode_reconcile import E, ctx


class Log:
    def __init__(self):
        self.lines = []

    def add(self, level, src, msg, kind='', ts=None):
        self.lines.append((level, msg))


def _tracker(elev, sleeper=True):
    """A tracker on a hand clock; ``elev[0]`` is the sun at the device."""
    fired, clock, log = [], [0.0], Log()
    t = LinkAlertTracker(lambda *a, **k: fired.append((a[1], bool(k.get("resolves")))), log,
                         clock=lambda: clock[0],
                         sun=(lambda pk: elev[0]) if sleeper else None)
    return t, fired, clock, log


def _see(t, clock, connected, dt=10.0):
    clock[0] += dt
    t.update("dev:pv", "PV", connected, "device", enabled=True)


def _quiet_for(t, clock, seconds, step=10.0):
    for _ in range(int(seconds // step)):
        _see(t, clock, False, step)


def test_a_sleeper_going_quiet_after_sunset_fires_nothing():
    elev = [3.0]                                  # dusk, live
    t, fired, clock, log = _tracker(elev)
    _see(t, clock, True)
    elev[0] = -8.0
    _quiet_for(t, clock, 3600)
    assert fired == []
    assert ("info", "asleep — the sun is down") in log.lines


def test_night_wakes_of_a_sleeper_say_nothing():
    """The evidence of 2026-11-17: back for ~90 s every ~30 min, all night."""
    elev = [-20.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    for _ in range(6):
        _quiet_for(t, clock, 1800)
        for _ in range(9):
            _see(t, clock, True)
    assert fired == []


def test_a_non_sleeper_still_alerts_at_night():
    elev = [-20.0]
    t, fired, clock, _log = _tracker(elev, sleeper=False)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    assert fired == [("dev:pv:down", False)]


def test_a_sleeper_that_stops_by_day_is_down():
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    assert fired == [("dev:pv:down", False)]


def test_one_that_stopped_by_day_is_still_down_at_dusk():
    """The aggregator's rule: it went quiet with the sun high; dusk does not make it asleep."""
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _see(t, clock, False)
    elev[0] = 2.0
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    assert fired == [("dev:pv:down", False)]


def test_an_episode_open_from_the_day_survives_night_wakes_and_closes_in_the_morning():
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)             # a real fault by day
    elev[0] = -20.0
    for _ in range(4):                                  # night: brief wakes
        _quiet_for(t, clock, 1800)
        for _ in range(9):
            _see(t, clock, True)
    assert fired == [("dev:pv:down", False)]
    elev[0] = 2.0                                       # dawn: back for good
    for _ in range(int(sun_sleep.UP_HOLD_LOW_SUN_S // 10) + 1):
        _see(t, clock, True)
    assert fired == [("dev:pv:down", False), ("dev:pv:up", True)]


def test_by_day_a_recovery_is_announced_at_once():
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    _see(t, clock, True)
    assert fired == [("dev:pv:down", False), ("dev:pv:up", True)]


def test_a_sleeper_still_quiet_after_sunrise_is_down_after_the_grace_from_then():
    elev = [-20.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, 7200)
    elev[0] = 6.0                                       # the sun is up; it is not
    _see(t, clock, False)
    assert fired == []                                  # the grace starts now, not at sunset
    _quiet_for(t, clock, DOWN_GRACE_S + 10)
    assert fired == [("dev:pv:down", False)]


def test_no_location_means_no_sleep():
    elev = [None]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    assert fired == [("dev:pv:down", False)]


@pytest.mark.parametrize("elev,last,want", [
    (30.0, None, False), (3.0, 30.0, False), (3.0, 4.0, True), (3.0, None, False),
    (-2.0, None, True), (-2.0, 30.0, True), (None, 1.0, False),
])
def test_the_asleep_rule_is_the_aggregators(elev, last, want):
    assert sun_sleep.asleep(elev, last) is want


# ── which devices sleep ──────────────────────────────────────────────────────
def test_a_device_sleeps_when_its_template_or_a_sources_says_so():
    tpls = {"a": {"protocol": {"sleeps_with_sun": True}}, "b": {"protocol": {}}}
    dev = SimpleNamespace(template="b", sources=[SimpleNamespace(template="a")])
    assert sun_sleep.sleeps_with_sun(dev, tpls.get) is True
    assert sun_sleep.sleeps_with_sun(SimpleNamespace(template="b", sources=[]), tpls.get) is False
    assert sun_sleep.sleeps_with_sun(None, tpls.get) is False


DATALOGGER_TEMPLATES = ("fronius_solar_api_inverter", "fronius_solar_api_inverter_3p",
                        "fronius_solar_api_meter", "fronius_solar_api_site",
                        "fronius_sunspec_inverter", "fronius_sunspec_meter")


@pytest.mark.parametrize("tid", DATALOGGER_TEMPLATES)
def test_the_datalogger_templates_declare_it(tid):
    root = Path(__file__).resolve().parents[2] / "multibus" / "device_templates"
    doc = json.loads((root / f"{tid}.json").read_text())["device_template"]
    assert doc["protocol"]["sleeps_with_sun"] is True


def test_a_direct_rs485_meter_does_not():
    root = Path(__file__).resolve().parents[2] / "multibus" / "device_templates"
    doc = json.loads((root / "fronius_smart_meter_65a.json").read_text())["device_template"]
    assert "sleeps_with_sun" not in (doc.get("protocol") or {})


def test_a_template_save_checks_the_key():
    assert protocol_hint_errors({"sleeps_with_sun": True}) == []
    assert protocol_hint_errors({"sleeps_with_sun": "yes"})


# ── a carried episode is not closed by a night wake ──────────────────────────
class _Client:
    def get_stats(self):
        return {"last_success_ts": 9e9}


def test_a_carried_episode_of_a_sleeper_stays_open_while_the_sun_is_low():
    c = ctx(device_config=lambda d: SimpleNamespace(id=d, enabled=True),
            device_client=lambda d: _Client(), boot_wall=0.0, sun_low=lambda d: True)
    assert probe(E("dev:pv"), c)[0] == "keep"
    c.sun_low = lambda d: False
    assert probe(E("dev:pv"), c)[0] == "good"


def test_a_carried_episode_closes_once_the_device_has_held_live_while_the_sun_is_low():
    """Review: a restart at dusk kept a healthy device's episode open until the next morning."""
    c = ctx(device_config=lambda d: SimpleNamespace(id=d, enabled=True),
            device_client=lambda d: _Client(), boot_wall=0.0, sun_low=lambda d: True,
            live_for=lambda d: sun_sleep.UP_HOLD_LOW_SUN_S - 1)
    assert probe(E("dev:pv"), c)[0] == "keep"
    c.live_for = lambda d: sun_sleep.UP_HOLD_LOW_SUN_S
    assert probe(E("dev:pv"), c)[0] == "good"
    c.live_for = lambda d: None
    assert probe(E("dev:pv"), c)[0] == "keep"


def test_live_for_follows_the_tracker():
    elev = [-20.0]
    t, _fired, clock, _log = _tracker(elev)
    assert t.live_for("dev:pv") is None
    _see(t, clock, True)
    _see(t, clock, True, 50)
    assert t.live_for("dev:pv") == 50
    _see(t, clock, False)
    assert t.live_for("dev:pv") is None


def test_the_night_excuse_ends_after_a_day_of_quiet():
    """Review: north of ~61°N the sun stays below 5° for weeks in December; a sleeper quiet
    that long is down."""
    elev = [-3.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, sun_sleep.MAX_ASLEEP_S - 60, step=60)
    assert fired == []
    _quiet_for(t, clock, DOWN_GRACE_S + 120, step=10)
    assert fired == [("dev:pv:down", False)]


def test_a_sun_provider_that_raises_means_no_sleep():
    fired, clock = [], [0.0]

    def boom(pk):
        raise RuntimeError("no sun")
    t = LinkAlertTracker(lambda *a, **k: fired.append(a[1]), Log(), clock=lambda: clock[0], sun=boom)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    assert fired == ["dev:pv:down"]


def test_a_standby_forgets_the_sun_state_too():
    elev = [-20.0]
    t, _fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _see(t, clock, False)
    t.drop_devices()
    assert not t.up_since and not t.live_elev and not t.quiet_since


def test_a_long_wake_closes_and_the_quiet_night_after_it_says_nothing():
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)               # a real fault by day
    elev[0] = -20.0
    for _ in range(int(sun_sleep.UP_HOLD_LOW_SUN_S // 10) + 1):
        _see(t, clock, True)                                # back for good, at night
    _quiet_for(t, clock, 3600)                              # then asleep
    assert fired == [("dev:pv:down", False), ("dev:pv:up", True)]


def test_a_forgotten_episode_is_not_reopened_while_asleep():
    elev = [30.0]
    t, fired, clock, _log = _tracker(elev)
    _see(t, clock, True)
    _quiet_for(t, clock, DOWN_GRACE_S + 20)
    elev[0] = -20.0
    t.forget("dev:pv")                                     # the reconciler closed it
    _quiet_for(t, clock, 3600)
    assert fired == [("dev:pv:down", False)]
