# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The leftovers of the Klopot episodes work: RULES-STALL-1, ALERT-TYPE-1,
KLOPOT-EP-12."""
import threading

import pytest

from multibus.outputs.alerting.alertd_client import type_for
from multibus.outputs.alerting.episode_probes import probe
from multibus.transports.serial import bridge_diag as bd
from tests.alerts.test_episode_bridge_rules import KwAlerts, _storm
from tests.alerts.test_episode_reconcile import E, ctx
from tests.bus.test_bridge_diag import Bridge, _adapter, _diag


# ── RULES-STALL-1: the watchdog is armed from start() ────────────────────────
def _started_runtime(clock):
    """A runtime whose first tick never returns."""
    from multibus.control.rules_runtime import RulesRuntime
    rt = RulesRuntime.__new__(RulesRuntime)
    rt.rules = {'r': type('R', (), {'enabled': True, 'timing': type('T', (), {'every_s': 2})(),
                                    'id': 'r'})()}
    rt.errors = {}
    rt._mono = lambda: clock[0]
    rt._stop = threading.Event()
    rt._thread = None
    calls = []

    class AM:
        def fire(self, severity, key, source, message, transition=False, **kw):
            calls.append((severity, key, kw.get("episode"), bool(kw.get("resolves")), message))
    rt.alert_mgr = AM()
    rt.event_log = None
    hang = threading.Event()
    rt._loop = lambda: hang.wait(5)            # the first tick hangs
    rt._watch = lambda: None                   # the test drives check_stall itself
    return rt, calls, hang


def test_a_first_tick_that_hangs_is_a_stall():
    clock = [1000.0]
    rt, calls, hang = _started_runtime(clock)
    try:
        rt.start()
        assert rt.last_tick_mono is None
        assert rt.check_stall(now=1000.0 + 29) is None
        why = rt.check_stall(now=1000.0 + 31)
        assert why and "since it started" in why
        assert [c[:4] for c in calls] == [("error", "rules:stalled", "rules:stalled", False)]
    finally:
        hang.set()
        rt._stop.set()


def test_a_runtime_never_started_is_not_stalled():
    clock = [1000.0]
    rt, calls, _hang = _started_runtime(clock)
    assert rt.check_stall(now=5000.0) is None and calls == []


def test_a_restart_measures_from_the_new_start():
    clock = [1000.0]
    rt, calls, hang = _started_runtime(clock)
    try:
        rt.start()
        hang.set()
        rt.stop()
        hang.clear()
        clock[0] = 2000.0
        rt.start()
        assert rt.check_stall(now=2000.0 + 20) is None and calls == []
    finally:
        hang.set()
        rt._stop.set()


# ── ALERT-TYPE-1: a companion service's key is a gateway event, not a device ──
@pytest.mark.parametrize("key,typ", [
    ("svc:x:down", "mbg_gateway"),
    ("svc:x:up", "mbg_gateway"),
    ("rule-fail:a:down", "mbg_gateway"),
    ("role:sequence:s:up", "mbg_gateway"),
    ("svc:y", "mbg_gateway"),
    ("dev:x", "mbg_device"),
    ("x:down", "mbg_device"),
    ("pv-1:up", "mbg_device"),
])
def test_svc_role_and_rule_fail_win_over_the_device_suffix(key, typ):
    assert type_for(key) == (typ, "fire")


# ── KLOPOT-EP-12: a port the bridge stopped reporting is gone ───────────────
def _poll(d, br, clock, n, adapters):
    for _ in range(n):
        clock[0] += 30
        br.adapters = adapters
        d.poll_once()


def test_a_port_missing_from_three_answers_is_no_longer_monitored():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)                                   # the line alert fired
    assert "bridge:pi:7001:line" in d._alerting
    _poll(d, br, clock, 2, [])
    assert d.monitored("pi", 7001) is True                        # a flap is not a removal
    _poll(d, br, clock, 1, [])
    assert d.monitored("pi", 7001) is False
    assert d.monitored("pi") is True                              # the bridge still is
    assert not [k for k in d._alerting if k.startswith("bridge:pi:7001:")]
    assert not [f for f in am.fired if f[3]]                      # no "back to normal"


def test_a_port_reported_not_ok_counts_as_missing():
    br, clock = Bridge(), [1000.0]
    d, _mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _poll(d, br, clock, 1, [_adapter()])
    _poll(d, br, clock, 3, [{**_adapter(), "status": "error"}])
    assert d.monitored("pi", 7001) is False


def test_a_port_back_before_three_answers_stays_monitored():
    br, clock = Bridge(), [1000.0]
    d, _mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _poll(d, br, clock, 1, [_adapter()])
    _poll(d, br, clock, 2, [])
    _poll(d, br, clock, 1, [_adapter()])
    _poll(d, br, clock, 2, [])
    assert d.monitored("pi", 7001) is True


def test_an_unreachable_bridge_keeps_its_ports():
    br, clock = Bridge(), [1000.0]
    d, _mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _poll(d, br, clock, 1, [_adapter()])
    br.down = True
    for _ in range(5):
        clock[0] += 30
        d.poll_once()
    assert d.monitored("pi", 7001) is True


def test_a_port_that_returns_starts_fresh():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    _poll(d, br, clock, 3, [])
    _poll(d, br, clock, 1, [_adapter()])
    assert d.monitored("pi", 7001) is True


def test_the_probe_closes_the_episode_of_a_port_gone():
    class BDiag:
        def alert_evidence(self, bid, port, kind):
            return False

        def monitored(self, bid, port=None):
            return port is None
    out = probe(E("bridge:pi:7001:silent"), ctx(bridge_diag=BDiag()))
    assert out[0] == "gone" and "no longer reports" in out[1]


def test_the_probe_asks_about_the_port_of_a_real_poller():
    br, clock = Bridge(), [1000.0]
    d, _mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _storm(d, br, clock, 0, 13)
    _poll(d, br, clock, 3, [])
    assert probe(E("bridge:pi:7001:line"), ctx(bridge_diag=d))[0] == "gone"
    assert bd.PORT_GONE_POLLS == 3


def test_an_unreachable_bridge_does_not_bring_a_gone_port_back():
    """Review M2: the unreachable path evaluated every known port, re-creating a gone port's
    alert state."""
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    _poll(d, br, clock, 3, [])
    br.down = True
    for _ in range(6):
        clock[0] += 30
        d.poll_once()
    assert not [k for k in d._alerting if k.startswith("bridge:pi:7001:")]
    assert d.alert_evidence("pi", 7001, "silent") is None
    assert d.monitored("pi", 7001) is False


def test_a_port_never_seen_since_a_restart_is_gone_after_three_answers():
    """Review M1: a carried episode for a port this run never saw."""
    br, clock = Bridge(), [1000.0]
    d, _mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _poll(d, br, clock, 2, [_adapter()])
    assert d.monitored("pi", 7002) is True
    _poll(d, br, clock, 1, [_adapter()])
    assert d.monitored("pi", 7002) is False and d.monitored("pi", "7001") is True


def test_a_gone_port_leaves_the_views_and_its_retained_health():
    """Code review: Klopot closed the episode while the Bridges page and HA kept the port's
    last (bad) state for ever."""
    br, clock = Bridge(), [1000.0]
    d, mq, _ix = _diag(br, clock, alerts=KwAlerts())
    _storm(d, br, clock, 0, 13)
    assert d.port_view("pi", 7001) is not None
    mq.pub.clear()
    _poll(d, br, clock, 3, [])
    assert d.port_view("pi", 7001) is None
    assert ("bridges/pi/7001/health", "") in mq.pub
    _poll(d, br, clock, 1, [_adapter()])                     # back: a fresh port
    assert d.port_view("pi", 7001) is not None
