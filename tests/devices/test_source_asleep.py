# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""NIGHT-SRC-1: at dusk an inverter in standby still answers over one way and gives nothing over the
other. That source is asleep: the unit is not "partly answering", and its solar power is 0 W."""
from types import SimpleNamespace

import pytest

from multibus.devices import endpoint_aggregator as agg
from multibus.devices import energy_overview as eo
from multibus.devices import multi_source
from multibus.devices.device_registry import health_verdict
from multibus.outputs.alerting import sun_sleep

TEMPLATES = {"night": {"protocol": {"sleeps_with_sun": True}}, "plain": {"protocol": {}}}.get


class _Drv:
    connected, publish_callback = True, None

    def __init__(self, status, quiet=60.0):
        self.status, self.quiet = status, quiet

    def data_health(self, *a, **kw):
        return {"status": self.status, "staleness_age_s": self.quiet,
                **({"reason": "answers with nothing"} if self.status != "ok" else {})}

    def get_stats(self):
        return {"connected": True}


@pytest.fixture
def sun():
    at = SimpleNamespace(now=-3.0, before=2.0)
    agg.set_sun_provider(lambda place, when=None: at.now if when is None else at.before)
    multi_source.set_source_sleeper(lambda did, src, quiet: sun_sleep.quiet_is_sleep(
        SimpleNamespace(id=did, template=src.template, sources=[]), TEMPLATES, quiet))
    yield at
    agg.set_sun_provider(None)
    multi_source.set_source_sleeper(None)


def _unit(*parts):
    return multi_source.MultiSourceClient("pv-u1", [
        (SimpleNamespace(id=i, template=t, protocol="http", stale_after_s=0), d) for i, t, d in parts])


def test_the_way_that_went_quiet_with_the_sun_does_not_count(sun):
    c = _unit(("sunspec", "night", _Drv("ok")), ("api_3p", "night", _Drv("down")))
    h = c.data_health()
    assert h["status"] == "ok" and h["sources"] == {"sunspec": "ok", "api_3p": "asleep"}
    assert h["sources_down"] == [] and h["sources_asleep"] == ["api_3p"] and "reason" not in h
    assert health_verdict(h, True) == ("ok", None)


@pytest.mark.parametrize("now,before,template,quiet", [
    (30.0, 30.0, "night", 60.0),               # daylight: something is lost
    (2.0, 25.0, "night", 7200.0),              # dusk, and it stopped with the sun high
    (-20.0, -20.0, "plain", 60.0),             # its template does not sleep
    (-20.0, -20.0, "night", 21 * 3600.0),      # quiet for a day
])
def test_one_that_is_really_lost_is_still_said(sun, now, before, template, quiet):
    sun.now, sun.before = now, before
    h = _unit(("sunspec", "night", _Drv("ok")), ("api_3p", template, _Drv("down", quiet))).data_health()
    assert h["status"] == "degraded" and h["sources_down"] == ["api_3p"] and h["reason"]
    assert health_verdict(h, True) == ("degraded", "partial")


def test_with_no_way_left_the_unit_is_down_and_its_own_rule_speaks(sun):
    h = _unit(("a", "night", _Drv("down")), ("b", "night", _Drv("down"))).data_health()
    assert h["status"] == "down" and h["sources_down"] == ["a", "b"]


def test_a_way_that_has_read_nothing_yet_does_not_answer_for_the_other(sun):
    fresh = _Drv("ok", quiet=None)
    assert _unit(("a", "night", fresh), ("b", "night", _Drv("down"))).data_health()["status"] == "degraded"
    fresh.quiet, fresh.connected = 1.0, False
    assert _unit(("a", "night", fresh), ("b", "night", _Drv("down"))).data_health()["status"] == "degraded"


def test_another_fault_beside_a_sleeping_way_is_said(sun):
    h = _unit(("a", "night", _Drv("ok")), ("b", "night", _Drv("down")), ("c", "plain", _Drv("down"))).data_health()
    assert h["status"] == "degraded" and h["sources_down"] == ["c"] and h["reason"].startswith("c:")


def test_falling_asleep_is_no_error_in_the_log_and_waking_dead_is(sun):
    api = _Drv("ok")
    c = _unit(("sunspec", "night", _Drv("ok")), ("api_3p", "night", api))
    c.note_source_transitions()
    api.status = "down"
    c.note_source_transitions()
    assert [(e["kind"], e["level"]) for e in c.events] == [("source_asleep", "info")]
    # the last way goes quiet too, the datalogger wakes for a minute, and sleeps again: no error
    for a, b in (('down', 'down'), ('ok', 'ok'), ('down', 'down')):
        c.parts[0][1].status, api.status = a, b
        c.note_source_transitions()
    assert {e['level'] for e in c.events} == {'info'}
    c.parts[0][1].status = 'ok'
    sun.now = sun.before = 30.0
    c.note_source_transitions()
    assert ("source_down", "error") in [(e["kind"], e["level"]) for e in c.events]


@pytest.mark.parametrize("age,night,state", [(3600, True, "asleep"), (3600, False, "stale"), (None, True, "asleep")])
def test_a_unit_that_answers_without_a_power_at_night_makes_nothing(monkeypatch, age, night, state):
    from tests.devices.test_energy_overview import GRID, World
    monkeypatch.setattr(eo._agg, "asleep_units", lambda ep, g=None: frozenset())
    cfg = {"solar": [{"device": "a", "power": "p"}], "grid": GRID, "absent": ["battery"]}
    w = World(cfg).put("a", age=1, other=5).put("m", p=700)
    if age is None:
        w.load_device_registers = lambda dev, **kw: ([SimpleNamespace(name="p", label="", unit="W")], {})
    else:
        w.put("a", age=age, p=5)
    got = eo.now(w, w, lambda dev, quiet: night and (quiet is None or quiet > 600))
    assert got["roles"]["solar"]["state"] == state
    assert got["roles"]["load"]["w"] == (700 if night else None)


def test_a_field_that_is_gone_is_said_also_at_night(monkeypatch):
    from tests.devices.test_energy_overview import World
    monkeypatch.setattr(eo._agg, "asleep_units", lambda ep, g=None: frozenset())
    w = World({"solar": [{"device": "a", "power": "renamed"}]}).put("a", p=5)
    assert eo.now(w, w, lambda dev, quiet: quiet is None or quiet > 600)["roles"]["solar"]["state"] == "missing"
