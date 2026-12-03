# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053: the bridge and rules-engine pairs are episodes; the accessors the reconciler reads
(D7a) and the standby forget (D8)."""
from multibus.transports.serial import bridge_diag as bd
from tests.bus.test_bridge_diag import Bridge, _adapter, _diag


class KwAlerts:
    def __init__(self, on=True, th=None):
        self.sig_bridge = on
        self.bridge_thresholds = th or {"line_errors_per_min": 5}
        self.fired = []

    def fire(self, severity, key, source, message, transition=False, **kw):
        self.fired.append((severity, key, kw.get("episode"), bool(kw.get("resolves"))))


def _storm(d, br, clock, start, n, errors=True):
    for i in range(start, start + n):
        clock[0] = 1000.0 + 30 * i
        br.adapters = [_adapter(frame=(15 * i if errors else 15 * (start - 1)), rx=10 * i, tx=10 * i)]
        d.poll_once()


def test_a_bridge_line_alert_is_an_episode_and_its_clear_resolves_it():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    _storm(d, br, clock, 13, 20, errors=False)
    line = [f for f in am.fired if f[1] == "bridge:pi:7001:line"]
    assert [(f[2], f[3]) for f in line] == [("bridge:pi:7001:line", False),
                                            ("bridge:pi:7001:line", True)]


def test_evidence_is_the_trackers_own_clear_bar():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    assert d.alert_evidence("pi", 7001, "line") is False
    _storm(d, br, clock, 13, 20, errors=False)
    assert d.alert_evidence("pi", 7001, "line") is True
    assert d.alert_evidence("pi", 7999, "line") is None          # never seen: unknown
    assert d.monitored("pi") is True and d.monitored("nope") is False


def test_forget_alert_drops_one_key_so_a_still_bad_line_fires_again():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    d.forget_alert("bridge:pi:7001:line")
    _storm(d, br, clock, 13, 3)
    line = [f for f in am.fired if f[1] == "bridge:pi:7001:line"]
    assert [f[3] for f in line] == [False, False]


def test_a_standby_forgets_its_alert_state():
    br, clock = Bridge(), [1000.0]
    am = KwAlerts()
    d, _mq, _ix = _diag(br, clock, alerts=am)
    _storm(d, br, clock, 0, 13)
    d.is_active = lambda: False
    _storm(d, br, clock, 13, 1)
    assert not [k for k in d._alerting if k.startswith("bridge:pi:")]


# ── the rules-engine stall ───────────────────────────────────────────────────
def _rt():
    from multibus.control.rules_runtime import RulesRuntime
    rt = RulesRuntime.__new__(RulesRuntime)
    rt.rules = {'r': type('R', (), {'enabled': True, 'timing': type('T', (), {'every_s': 2})(),
                                    'id': 'r'})()}
    rt.errors = {}
    rt._mono = lambda: 0.0
    calls = []

    class AM:
        def fire(self, severity, key, source, message, transition=False, **kw):
            calls.append((severity, key, kw.get("episode"), bool(kw.get("resolves"))))
    rt.alert_mgr = AM()
    rt.event_log = None
    rt._last_tick_mono = 0.0
    return rt, calls


def test_the_stall_and_its_end_are_one_episode():
    rt, calls = _rt()
    rt.check_stall(now=40)
    rt._last_tick_mono = 50.0
    rt.check_stall(now=51)
    assert calls == [("error", "rules:stalled", "rules:stalled", False),
                     ("info", "rules:stalled", "rules:stalled", True)]


def test_other_rules_alerts_keep_their_plain_call():
    rt, calls = _rt()
    rt._alert("error", "rules:store", "rules.yaml unreadable")
    assert calls == [("error", "rules:store", None, False)]


def test_the_runtime_says_whether_it_started_and_when_it_last_ticked():
    rt, _calls = _rt()
    rt._thread = None
    assert rt.started is False and rt.last_tick_mono == 0.0
    rt._thread = object()
    assert rt.started is True


def test_bridge_step_is_unchanged():
    st = {}
    lv = lambda v: (v, 10.0, "m")  # noqa: E731
    assert bd.step(st, lv(11)) is None and bd.step(st, lv(11)) == "fire"
