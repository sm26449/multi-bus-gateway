# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 through the real harvester loop: the reconciler's wiring (context, held, forget).
Review 2 finding 1: a sink switched off in Settings while down must close its episode once —
not close, re-arm and re-open it every round."""
import json
import threading
from types import SimpleNamespace as NS

from multibus.outputs.alerting import alert_harvest as H
from multibus.outputs.alerting import alerts as A
from multibus.outputs.alerting.alert_harvest import EventHarvester
from multibus.outputs.alerting.alerts import AlertManager

URL = "http://klopot.test/v1/fire"


class _Resp:
    status = 202

    def __init__(self, body):
        self._b = json.dumps(body).encode()

    def read(self, n=-1):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Rounds:
    """The harvester's stop event: ``n`` rounds, the wall clock 5 s further each round."""

    def __init__(self, n, clock, on_round):
        self.n, self.i, self.clock, self.on_round = n, 0, clock, on_round

    def is_set(self):
        return self.i >= self.n

    def wait(self, _t):
        self.i += 1
        self.clock[0] += 5.0
        self.on_round(self.i)


class Influx:
    def __init__(self):
        self.connected = True

    def get_stats(self):
        return {"connected": self.connected, "buffer_points": 0}


class Log(list):
    def add(self, *a, **k):
        self.append(a)


def _harvester(am, config, influx, stop, pairs=(), store_for=lambda d: {}, engine=None, mqtt=None):
    log = Log()
    h = EventHarvester(
        config=config, app=NS(state=NS(vmeter_manager=None, bridge_diag=None, rules_runtime=None)),
        alert_mgr=am, event_log=log, registry=NS(pairs=lambda: list(pairs), store_for=store_for),
        gw_role=NS(active=True), threshold_engine=engine or NS(deadband_pct=2, alert_on_start=True, retain=lambda keep: None),
        modbus_client=None, _pub=NS(mqtt=mqtt, influx=influx), harvester_stop=stop,
        client_is_live=lambda c: True, _display_of=lambda d: {}, _unit_alarms=lambda d: {"active": []})
    h.log = log
    return h


def test_influx_switched_off_while_down_closes_its_episode_once(monkeypatch):
    sent, lock = [], threading.Lock()

    def opener(req, timeout=8):
        b = json.loads(req.data.decode())
        with lock:
            sent.append((b.get("status", "firing"), b.get("idempotency_key")))
        return _Resp({"id": "n", "status": "sent",
                      "episode": "resolved" if b.get("status") == "resolved" else "opened"})
    monkeypatch.setattr(A._NO_REDIRECT_OPENER, "open", opener)
    clock = [1_000_000.0]
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": True, "mqtt": False, "min_interval_s": 300,
                       "alertd": {"enabled": True, "url": URL}}, None, None, scope=lambda: "gw")
    config = NS(devices=[], mqtt=NS(enabled=False), influxdb=NS(enabled=True))
    fires = []                                       # every alert the harvester raised
    _fire = am.fire
    am.fire = lambda *a, **k: (fires.append(a[1]), _fire(*a, **k))
    influx = Influx()

    def on_round(i):
        assert am.flush(5)                           # rounds are 5 s apart: the sender keeps up
        if i == 1:
            influx.connected = False                 # InfluxDB goes away
        if i == 20:
            config.influxdb.enabled = False          # the operator switches it off in Settings
    _harvester(am, config, influx, Rounds(60, clock, on_round)).run()
    assert am.flush(5)
    keyed = [s for s in sent if s[1]]
    assert keyed == [("firing", "mbg:gw:sink:influx"), ("resolved", "mbg:gw:sink:influx")]
    assert fires == ["influx:down"]                  # announced once, never re-armed
    am.stop()


def test_two_devices_with_one_name_keep_their_own_events(monkeypatch):
    """Each remembers what it already told: under one name they made each other's old events new."""
    clock = [1_000_000.0]
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": False}, None, None, scope=lambda: "gw")
    config = NS(devices=[], mqtt=NS(enabled=False), influxdb=NS(enabled=False))
    ev = lambda ts, m: [{"ts": ts, "level": "warn", "kind": "read", "message": m}]   # noqa: E731
    pairs = [(NS(id=i, name="Inverter", enabled=True), NS(get_stats=lambda e=e: {"events": e}))
             for i, e in (("a", ev(1.0, "one")), ("b", ev(2.0, "two")))]
    h = _harvester(am, config, Influx(), Rounds(20, clock, lambda i: None), pairs=pairs)
    h.log.clear()
    h.run()
    assert sorted(m for _l, _s, m, *_ in h.log if m in ("one", "two")) == ["one", "two"]
    am.stop()


def test_the_alarm_list_raises_a_sink_that_is_switched_on_again_and_still_down(monkeypatch):
    """Over when it is switched off; still down when it is switched on: raised again (REV-ALM-3)."""
    clock = [1_000_000.0]
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": False}, None, None, scope=lambda: "gw")
    config = NS(devices=[], mqtt=NS(enabled=False), influxdb=NS(enabled=True))
    influx, seen = Influx(), {}

    def on_round(i):
        if i == 1:
            influx.connected = False
        if i in (20, 30):
            seen[i] = am.alarms.counts()['active']
            config.influxdb.enabled = i == 30
    _harvester(am, config, influx, Rounds(60, clock, on_round)).run()
    one, = am.alarms.view()['alarms']
    assert seen == {20: 1, 30: 0} and one['cleared'] is None and one['count'] == 2


def test_a_sink_alarm_says_why(monkeypatch):
    """The publisher knew the reason; the alarm said only "not responding"."""
    clock = [1_000_000.0]
    monkeypatch.setattr(H, "_wall", lambda: clock[0])
    am = AlertManager({"enabled": True, "mqtt": False, "min_interval_s": 300}, None, None, scope=lambda: "gw")
    fires = []
    am.fire = lambda *a, **k: fires.append((a[1], a[3]))
    config = NS(devices=[], mqtt=NS(enabled=True), influxdb=NS(enabled=True))
    mst = {"connected": True, "broker": "user:pw@broker.lan", "port": 1883, "last_error": ""}
    ist = {"connected": True, "buffer_points": 0}

    def on_round(i):
        if i == 1:
            mst.update(connected=False, last_error="[Errno 111] Connection refused")
            ist.update(connected=False, last_error="the database http://influx:8086 refused the login")
    _harvester(am, config, NS(get_stats=lambda: ist), Rounds(60, clock, on_round), mqtt=NS(get_stats=lambda: mst)).run()
    said = dict(fires)
    assert "refused by broker.lan:1883" in said["mqtt:down"] and "pw" not in said["mqtt:down"]
    assert said["influx:down"] == "down — the database http://influx:8086 refused the login"
    am.stop()
