# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 D2/D9: every paired emitter says which episode it opens or resolves; a changed
fault code resolves the old episode at once and opens a new one."""
from multibus.outputs.alerting.alarm_alerts import AlarmTracker
from multibus.outputs.alerting.link_alerts import DOWN_GRACE_S, LinkAlertTracker
from multibus.outputs.alerting.vmeter_alerts import DEFAULT_VMETER_THRESHOLDS, VMeterAlertTracker


def _rec():
    fired = []
    return fired, (lambda *a, **k: fired.append((a, k)))


def _eps(fired):
    return [(k.get("episode"), bool(k.get("resolves"))) for _a, k in fired]


# ── device and sink ──────────────────────────────────────────────────────────
class Log:
    def add(self, *a, **k):
        pass


def test_a_device_outage_opens_dev_episode_and_the_recovery_resolves_it():
    fired, fire = _rec()
    clock = [0.0]
    t = LinkAlertTracker(fire, Log(), clock=lambda: clock[0])
    t.update("dev:a", "A", True, "device", enabled=True)
    t.update("dev:a", "A", False, "device", enabled=True)
    clock[0] = DOWN_GRACE_S + 1
    t.update("dev:a", "A", False, "device", enabled=True)
    t.update("dev:a", "A", True, "device", enabled=True)
    assert _eps(fired) == [("dev:a", False), ("dev:a", True)]
    assert fired[0][0][1] == "dev:a:down" and fired[1][0][1] == "dev:a:up"   # alert keys as today
    assert fired[0][1]["context"] == {"device_id": "a"}


def test_a_sink_outage_is_a_sink_episode():
    fired, fire = _rec()
    clock = [0.0]
    t = LinkAlertTracker(fire, Log(), clock=lambda: clock[0])
    t.update("mqtt", "MQTT", True, "sink", enabled=True)
    t.update("mqtt", "MQTT", False, "sink", enabled=True)
    clock[0] = DOWN_GRACE_S + 1
    t.update("mqtt", "MQTT", False, "sink", enabled=True)
    t.update("mqtt", "MQTT", True, "sink", enabled=True)
    assert _eps(fired) == [("sink:mqtt", False), ("sink:mqtt", True)]


def test_a_blip_shorter_than_the_grace_says_nothing():
    fired, fire = _rec()
    clock = [0.0]
    t = LinkAlertTracker(fire, Log(), clock=lambda: clock[0])
    t.update("dev:a", "A", True, "device", enabled=True)
    t.update("dev:a", "A", False, "device", enabled=True)
    clock[0] = 10
    t.update("dev:a", "A", True, "device", enabled=True)
    assert fired == []


def test_forget_lets_a_still_down_device_be_detected_again():
    fired, fire = _rec()
    clock = [0.0]
    t = LinkAlertTracker(fire, Log(), clock=lambda: clock[0])
    t.update("dev:a", "A", True, "device", enabled=True)
    t.update("dev:a", "A", False, "device", enabled=True)
    clock[0] = 100
    t.update("dev:a", "A", False, "device", enabled=True)
    t.forget("dev:a")                                  # closed by the reconciler (signal off)
    clock[0] = 200
    t.update("dev:a", "A", False, "device", enabled=True)
    clock[0] = 260
    t.update("dev:a", "A", False, "device", enabled=True)
    assert _eps(fired) == [("dev:a", False), ("dev:a", False)]


# ── template alarms (D9) ─────────────────────────────────────────────────────
DECL = [{"field": "err", "severity": "danger"}]


def _alarm():
    fired, fire = _rec()
    clock = [0.0]
    return AlarmTracker(fire, clock=lambda: clock[0]), fired, clock


def _act(v):
    return [{"field": "err", "label": "Error", "severity": "danger", "value": v}]


def test_an_alarm_episode_carries_its_value():
    t, fired, clock = _alarm()
    t.update("hp", "HP", DECL, _act(101))
    t.update("hp", "HP", DECL, [])
    clock[0] = 61
    t.update("hp", "HP", DECL, [])
    assert _eps(fired) == [("alarm:hp:err@101", False), ("alarm:hp:err@101", True)]


def test_a_changed_code_resolves_the_old_episode_at_once_and_opens_the_new_one():
    t, fired, clock = _alarm()
    t.update("hp", "HP", DECL, _act(101))
    t.update("hp", "HP", DECL, _act(201))
    assert _eps(fired) == [("alarm:hp:err@101", False), ("alarm:hp:err@101", True),
                           ("alarm:hp:err@201", False)]
    assert "101" in fired[1][0][3] and "201" in fired[1][0][3]          # "Error: 101 → 201"


def test_a_change_keeps_the_alarms_age_and_every_episode_closes_once():
    decl = [{"field": "err", "severity": "danger", "for_s": 30}]
    t, fired, clock = _alarm()
    t.update("hp", "HP", decl, _act(5))
    clock[0] = 31
    t.update("hp", "HP", decl, _act(5))               # @5 opens after its for_s
    clock[0] = 40
    t.update("hp", "HP", decl, _act(7))               # @5 resolved; the alarm is 40 s old: @7 opens
    clock[0] = 45
    t.update("hp", "HP", decl, [])
    clock[0] = 200
    t.update("hp", "HP", decl, [])
    assert _eps(fired) == [("alarm:hp:err@5", False), ("alarm:hp:err@5", True),
                           ("alarm:hp:err@7", False), ("alarm:hp:err@7", True)]


def test_a_new_code_that_never_held_its_time_leaves_nothing_open():
    decl = [{"field": "err", "severity": "danger", "for_s": 30}]
    t, fired, clock = _alarm()
    t.update("hp", "HP", decl, _act(5))
    clock[0] = 31
    t.update("hp", "HP", decl, _act(5))               # @5 opens
    t.state["alarm:hp:err"]["since"] = 31             # (as if the alarm had just begun)
    clock[0] = 40
    t.update("hp", "HP", decl, _act(7))               # @5 resolved at once; @7 waits its for_s
    clock[0] = 45
    t.update("hp", "HP", decl, [])
    clock[0] = 200
    t.update("hp", "HP", decl, [])
    eps = _eps(fired)
    assert eps == [("alarm:hp:err@5", False), ("alarm:hp:err@5", True)]


def test_five_seven_five_is_three_episodes_each_closed():
    t, fired, clock = _alarm()
    for v in (5, 7, 5):
        t.update("hp", "HP", DECL, _act(v))
    t.update("hp", "HP", DECL, [])
    clock[0] = 61
    t.update("hp", "HP", DECL, [])
    opens = [e for e, r in _eps(fired) if not r]
    closes = [e for e, r in _eps(fired) if r]
    assert opens == ["alarm:hp:err@5", "alarm:hp:err@7", "alarm:hp:err@5"]
    assert closes == opens


# ── virtual meters ───────────────────────────────────────────────────────────
def test_a_vmeter_condition_is_an_episode():
    fired, fire = _rec()
    t = VMeterAlertTracker(fire)
    th = dict(DEFAULT_VMETER_THRESHOLDS)
    s = {"id": "em24", "name": "EM24", "serving": "not_serving", "idle_s": 1.0}
    t.update(s, th, 0.0)
    t.update(s, th, 31.0)
    t.update(dict(s, serving="ok"), th, 40.0)
    assert _eps(fired) == [("vmeter:em24:not_serving", False), ("vmeter:em24:not_serving", True)]


def test_a_vmeter_forget_of_one_key():
    fired, fire = _rec()
    t = VMeterAlertTracker(fire)
    th = dict(DEFAULT_VMETER_THRESHOLDS)
    s = {"id": "em24", "name": "EM24", "serving": "held", "idle_s": 1.0}
    t.update(s, th, 0.0)
    t.update(s, th, 21.0)
    t.forget("em24", "held")
    t.update(s, th, 22.0)
    t.update(s, th, 43.0)
    assert _eps(fired) == [("vmeter:em24:held", False), ("vmeter:em24:held", False)]
