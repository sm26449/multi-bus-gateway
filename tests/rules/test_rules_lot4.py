# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Rules lot 4 of the 2026-11-30 audit (ADR-0059): a blind start waits for the
on/off timers (A1-01), a queued want is not booked (A1-03), the closed loop runs
while stale (A1-02), the strictest rule holds a shared channel (A9-03), a lease
revert that keeps failing alerts (A9-05)."""
import threading
import time
from concurrent.futures import Future

import pytest

from multibus import clock
from multibus.rules import RuleState, parse_rule_def, validate_rule_def
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_timers import PUMP, _Run

# ── A1-01: a blind start is not an emergency ────────────────────────────────


def _pump(timing=None, **over):
    raw = dict(PUMP, **over)
    raw['timing'] = dict(PUMP['timing'], **(timing or {}))
    assert validate_rule_def(raw) == [], validate_rule_def(raw)
    r = parse_rule_def(raw)
    r.safe_params = {'value': 0}
    r.tolerance = 0.05
    return r


def _sends(ds, t0=0.0, dt=5.0):
    """(time, value) of every send."""
    return [(t0 + i * dt, d.want['value']) for i, d in enumerate(ds) if d.action in ('run', 'reassert')]


def test_a_stale_start_waits_for_the_rest_after_max_on():
    st = RuleState(_pump({'max_on_s': 60, 'min_off_s': 600}, on_stale=25))
    run = _Run(st)
    ds = run.feed(*([True] * 13))                     # t=0..60: on, then the rest's stop at 60
    assert _sends(ds) == [(0.0, 25), (60.0, 0)]
    ds = run.feed(*([None] * 100))                    # t=65..560: the sensor is lost
    assert [v for _, v in _sends(ds, 65.0)] == [], 'the blind start must wait for the rest'


def test_max_on_holds_while_the_signal_is_stale():
    st = RuleState(_pump({'max_on_s': 120, 'min_off_s': 600}, on_stale='hold'))
    run = _Run(st)
    run.feed(True)                                    # t=0: on
    ds = run.feed(*([None] * 40))                     # t=5..200, stale from t≈65
    assert (120.0, 0) in _sends(ds, 5.0), [d.reason for d in ds]


def test_a_flapping_sensor_never_starts_past_max_starts_per_h():
    st = RuleState(_pump({'max_starts_per_h': 3}, on_stale=25, stale_after_s=10))
    run = _Run(st)
    seq = []
    for _ in range(10):                               # 30 s gone, 30 s back asking OFF
        seq += [None] * 6 + [False] * 6
    ds = run.feed(*seq)
    starts = [t for t, v in _sends(ds) if v == 25]
    assert len(starts) <= 3, starts


def test_a_stale_off_value_still_goes_out_at_once():
    """Regression guard (passes before): fail closed never waits for min_on_s."""
    st = RuleState(_pump({'min_on_s': 600}, on_stale=0))
    run = _Run(st)
    run.feed(True)
    ds = run.feed(*([None] * 14))                     # stale at t≈65
    assert any(v == 0 for _, v in _sends(ds, 5.0))


def test_a_steps_limit_curtailing_while_blind_stays_urgent():
    """Regression guard: a steps rule with `normal` and a lower on_stale curtails at
    once — "on" (≠ normal) is the safe direction of a limit (ADR-0059 rev 2)."""
    from tests.rules.test_rules import OV
    raw = dict(OV, mode='armed', on_stale=30, timing=dict(OV['timing'], min_interval_s=300, debounce=1))
    assert validate_rule_def(raw) == []
    r = parse_rule_def(raw)
    r.tolerance = 0.5
    st = RuleState(r)
    d = st.evaluate(0.0, 251.5, 0.5, actual=100, actual_age_s=1, actual_stale_s=60)
    assert d.action == 'run' and d.want['value'] == 70
    out = [st.evaluate(float(t), None, None, actual=70, actual_age_s=1, actual_stale_s=60) for t in range(2, 130, 2)]
    assert any(x.action == 'run' and x.want['value'] == 30 for x in out), [x.reason for x in out][-3:]


# ── A1-02: the closed loop while stale ───────────────────────────────────────

def _blind(on_stale='hold', **timing):
    st = RuleState(_pump(dict({'reassert_s': 10}, **timing), on_stale=on_stale))
    d = st.evaluate(0.0, True, 0.5, actual=0, actual_age_s=1, actual_stale_s=60)
    assert d.action == 'run'
    return st


@pytest.mark.parametrize('on_stale', ['hold', 'safe', 25])
def test_a_stale_want_the_device_dropped_is_sent_again(on_stale):
    st = _blind(on_stale)
    want = 0 if on_stale == 'safe' else 25
    t, out = 5.0, []
    while t < 200:
        out.append(st.evaluate(t, None, None, actual=want if t < 100 else (25 - want), actual_age_s=1,
                               actual_stale_s=60))
        t += 5
    re = [d for d in out if d.action == 'reassert']
    assert re and re[0].want['value'] == want, [(d.action, d.reason) for d in out][-6:]


def test_an_old_read_back_while_stale_asks_for_no_sweep():
    st = _blind()
    out = [st.evaluate(float(t), None, None, actual=0, actual_age_s=500, actual_stale_s=60)
           for t in range(5, 300, 5)]
    assert {d.action for d in out[13:]} == {'stale'}, {d.action for d in out}


def test_a_stale_rule_whose_read_back_matches_says_stale():
    st = _blind()
    out = [st.evaluate(float(t), None, None, actual=25, actual_age_s=1, actual_stale_s=60)
           for t in range(5, 200, 5)]
    assert {d.action for d in out[13:]} == {'stale'}


# ── A1-01 / A9-03 save warnings ──────────────────────────────────────────────

@needs_tc
def test_a_timed_rule_whose_stale_value_starts_it_is_warned_at_save(tmp_path):
    from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    body = _rule('day', 'schedule', ALWAYS, 25, 0, on_stale=25,
                 timing={'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 0, 'min_off_s': 60})
    r = client.post("/api/rules", json=body)
    assert r.status_code == 200, r.text
    assert any('on_stale' in w for w in r.json().get('warnings', [])), r.json()
    r = client.post("/api/rules", json=_rule('night', 'optimize', ALWAYS, 0, 0))
    assert r.status_code == 200 and not r.json().get('warnings')


# ── A1-03: a queued want is not booked ──────────────────────────────────────

def _busy(rt, dev='vfd1'):
    """Another command to the device that has not answered yet."""
    fut = Future()
    rt.__dict__.setdefault('_inflight', {})[('someone-else', dev)] = (fut,)
    return fut


def _free(rt, dev='vfd1'):
    rt.__dict__['_inflight'].pop(('someone-else', dev), None)


@needs_tc
def test_a_want_queued_behind_another_command_goes_out_when_the_device_is_free(tmp_path):
    from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _freqs, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    body = _rule('day', 'schedule', ALWAYS, 25, timing={'every_s': 2, 'debounce': 1, 'min_interval_s': 900,
                                                        'reassert_s': 0})
    assert client.post("/api/rules", json=body).status_code == 200
    _busy(rt)
    for _ in range(3):
        rt.tick()
        ck.t += 2
    assert _freqs(drive) == []
    queued = [d for d in rt.decisions['day'] if d.get('result') == 'queued']
    assert len(queued) == 1, list(rt.decisions['day'])              # one record per queued spell
    _free(rt)
    rt.tick()
    assert _freqs(drive) == [25], list(rt.decisions['day'])[:3]      # not 900 s later
    assert rt.states[('day', 'vfd1')].send_no == 1


# ── A9-03: the strictest rule holds a shared channel ────────────────────────

def _two(tmp_path, hi_timing=None, lo_timing=None):
    from tests.rules.test_rules_arbiter import _drive_app, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    clock.set_now(lambda: 10 * 3600.0)
    ck.t = 10 * 3600.0
    base = {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 0}
    hi = _rule('hi', 'schedule', 'minute() < 5', 25, off_value=0, timing=dict(base, **(hi_timing or {})))
    lo = _rule('lo', 'optimize', 'minute() >= 0', 0, off_value=0, timing=dict(base, **(lo_timing or {})))
    for b in (hi, lo):
        r = client.post("/api/rules", json=b)
        assert r.status_code == 200, r.text
    return app, client, rt, drive, ck


def _at(ck, minute):
    t = 10 * 3600.0 + minute * 60
    clock.set_now(lambda: t)
    ck.t = t


@needs_tc
def test_a_lower_rule_cannot_stop_what_a_higher_one_started_inside_its_min_on(tmp_path):
    from tests.rules.test_rules_arbiter import _freqs
    app, client, rt, drive, ck = _two(tmp_path, hi_timing={'min_on_s': 600})
    rt.tick()
    assert _freqs(drive) == [25]                         # hi starts it
    _at(ck, 6)                                           # hi has no opinion; lo asks for 0, 360 s in
    rt.tick()
    assert _freqs(drive) == [25], list(rt.decisions['lo'])[:2]
    assert 'minimum run time' in list(rt.decisions['lo'])[0]['reason']
    _at(ck, 11)
    rt.tick()
    assert _freqs(drive)[-1] == 0


@needs_tc
def test_a_lower_rules_timers_do_not_hold_a_higher_one(tmp_path):
    from tests.rules.test_rules_arbiter import _freqs
    app, client, rt, drive, ck = _two(tmp_path, lo_timing={'min_off_s': 900})
    _at(ck, 6)
    rt.tick()                                            # lo stops it (nothing to stop yet)
    _at(ck, 60 + 0)                                      # next hour, minute 0: hi starts
    rt.tick()
    assert _freqs(drive)[-1] == 25, list(rt.decisions['hi'])[:2]


@needs_tc
def test_an_outside_command_keeps_the_channels_own_settings(tmp_path):
    app, client, rt, drive, ck = _two(tmp_path, hi_timing={'min_on_s': 600})
    rt.tick()
    _at(ck, 1)
    r = client.post("/api/devices/vfd1/commands/run_at", json={'value': 0, 'override_s': 600})
    assert r.status_code == 200, r.text                  # the rule's min_on_s does not hold an operator


@needs_tc
def test_the_channel_view_shows_the_rule_timers_in_force(tmp_path):
    app, client, rt, drive, ck = _two(tmp_path, hi_timing={'min_on_s': 600})
    view = client.get("/api/channels/vfd1").json()['channels']
    motor = next(c for c in view if c['channel'] == 'motor')
    assert motor.get('rule_timers', {}).get('min_on_s') == {'value': 600, 'rule': 'hi'}, motor


@needs_tc
def test_the_channel_view_says_which_command_a_rule_gives(tmp_path):
    """UI-CHAN-CMD-1: a channel holds several commands; a value is named from its own."""
    app, client, rt, drive, ck = _two(tmp_path)
    motor = next(c for c in client.get("/api/channels/vfd1").json()['channels'] if c['channel'] == 'motor')
    assert motor['rules'] and {r['rule']: r['command'] for r in motor['rules']} == {
        r['rule']: rt.rules[r['rule']].target['command'] for r in motor['rules']}


def test_the_heat_pump_power_command_says_what_on_is():
    import json
    from pathlib import Path

    from multibus.commands import parse_command_def, turns_on
    t = json.loads(Path('multibus/device_templates/samsung_mim_b19n.json').read_text())['device_template']
    cmd = parse_command_def('power', t['commands']['power'])
    assert turns_on(cmd, {'value': 1}) is True and turns_on(cmd, {'value': 0}) is False


# ── A9-05: a lease revert that keeps failing alerts ─────────────────────────

def _mgr(monkeypatch):
    from multibus.control.write_lease import WriteLeaseManager
    m = WriteLeaseManager(tick_s=0.01)
    monkeypatch.setattr(m, 'ALERT_AFTER_S', 0.3, raising=False)
    got = []
    m.on_failing = lambda **kw: got.append(('failing', kw))
    m.on_recovered = lambda **kw: got.append(('recovered', kw))
    return m, got


def _sweep_until(m, t_s):
    end = time.monotonic() + t_s
    while time.monotonic() < end:
        with m._lock:
            for v in m._leases.values():                 # retry at once, not in 3 ticks
                v['expiry'] = min(v['expiry'], time.monotonic())
        m._sweep()
        time.sleep(0.02)


def test_a_failing_revert_alerts_once_after_a_while_and_recovers(monkeypatch):
    m, got = _mgr(monkeypatch)
    ok = threading.Event()

    def revert(is_current):
        if not ok.is_set():
            raise RuntimeError('published, but no read-back arrived')
    m.arm('gx', 'mqtt', 1, 0, revert)
    _sweep_until(m, 0.1)
    assert got == []                                     # not before ALERT_AFTER_S
    _sweep_until(m, 0.5)
    assert [g[0] for g in got] == ['failing'] and got[0][1]['attempts'] >= 2
    assert 'no read-back' in got[0][1]['reason']
    ok.set()
    _sweep_until(m, 0.1)
    assert [g[0] for g in got] == ['failing', 'recovered']


def test_a_cleared_lease_ends_the_alert(monkeypatch):
    m, got = _mgr(monkeypatch)

    def revert(is_current):
        raise RuntimeError('offline')
    m.arm('gx', 'mqtt', 1, 0, revert)
    _sweep_until(m, 0.5)
    m.clear('gx', 'mqtt', 1)
    assert [g[0] for g in got] == ['failing', 'recovered']


def test_the_link_says_why_it_dropped(caplog):
    from multibus.transports.mqtt.mqtt_link import MqttLink
    link = MqttLink.__new__(MqttLink)
    link.broker, link.port, link.connected = '192.0.2.1', 8883, True
    link._members, link._lock = [], threading.Lock()
    link._stop = threading.Event()
    with caplog.at_level('WARNING'):
        link._on_disconnect(None, None, None, 'Keep alive timeout', None)
    assert any('192.0.2.1' in r.message and 'Keep alive timeout' in r.message for r in caplog.records)


@needs_tc
def test_a_rule_whose_own_timers_are_the_strictest_still_paces_its_reasserts(tmp_path):
    """Review: the channel's on/off may be another writer's, so a drift correction
    asks the gate even when this rule's timers win every key."""
    app, client, rt, drive, ck = _two(tmp_path, hi_timing={'min_on_s': 600}, lo_timing={'min_on_s': 900})
    rt.tick()
    assert rt.states[('lo', 'vfd1')].pace_reassert is True
    assert rt.states[('hi', 'vfd1')].pace_reassert is True


@needs_tc
def test_a_force_is_not_held_by_a_lower_rules_timers(tmp_path):
    from tests.rules.test_rules_arbiter import _freqs
    app, client, rt, drive, ck = _two(tmp_path, hi_timing={'min_off_s': 900})
    _at(ck, 6)
    rt.tick()                                            # hi has no opinion; lo stops it (0)
    _at(ck, 7)
    assert client.post("/api/rules/lo/force", json={'value': 30, 'seconds': 600}).status_code == 200
    rt.tick()
    assert _freqs(drive)[-1] == 30, list(rt.decisions['lo'])[:2]   # hi's min_off_s (rank 50 < MANUAL) does not hold it
