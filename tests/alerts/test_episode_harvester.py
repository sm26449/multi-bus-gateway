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


class Log:
    def add(self, *a, **k):
        pass


def _harvester(am, config, influx, stop):
    return EventHarvester(
        config=config, app=NS(state=NS(vmeter_manager=None, bridge_diag=None, rules_runtime=None)),
        alert_mgr=am, event_log=Log(), registry=NS(pairs=lambda: [], store_for=lambda d: {}),
        gw_role=NS(active=True), threshold_engine=NS(deadband_pct=2, alert_on_start=True),
        modbus_client=None, _pub=NS(mqtt=None, influx=influx), harvester_stop=stop,
        client_is_live=lambda c: True, _display_of=lambda d: {}, _unit_alarms=lambda d: {"active": []})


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
