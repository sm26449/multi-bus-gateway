# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 D3–D5: AlertManager gates per channel. MQTT and the webhook keep today's gates and
bodies; Klopot gets keyed openings and recoveries through the ledger."""
import json
import threading

import pytest

from multibus.outputs.alerting import alerts as A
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


class Wire:
    """Every request through the shared opener: Klopot bodies and webhook bodies apart."""

    def __init__(self, monkeypatch):
        self.klopot, self.webhook = [], []
        self.lock = threading.Lock()
        monkeypatch.setattr(A._NO_REDIRECT_OPENER, "open", self.open)

    def open(self, req, timeout=8):
        body = json.loads(req.data.decode())
        with self.lock:
            (self.klopot if req.full_url == URL else self.webhook).append(body)
        ep = "resolved" if body.get("status") == "resolved" else "opened"
        return _Resp({"id": "n1", "status": "sent", "episode": ep})

    def keyed(self):
        with self.lock:
            return [(b.get("status", "firing"), b["idempotency_key"]) for b in self.klopot
                    if "idempotency_key" in b]


class Mqtt:
    def __init__(self):
        self.sent = []
        self.config = type("C", (), {"topic_prefix": "mbg"})()

    def _publish(self, topic, payload, retain=False):
        self.sent.append(json.loads(payload))


def _am(monkeypatch, scope="gw-1", **cfg):
    base = {"enabled": True, "mqtt": True, "min_interval_s": 300,
            "webhook_url": "http://hook.test/x",
            "alertd": {"enabled": True, "url": URL}}
    base.update(cfg)
    mq = Mqtt()
    am = AlertManager(base, mq, None, scope=lambda: scope)
    return am, mq


def _down(am, dev="a"):
    am.fire("error", f"dev:{dev}:down", dev, "down — not responding",
            context={"device_id": dev}, episode=f"dev:{dev}")


def _up(am, dev="a"):
    am.fire("info", f"dev:{dev}:up", dev, "recovered — connected",
            context={"device_id": dev}, episode=f"dev:{dev}", resolves=True)


@pytest.fixture
def wire(monkeypatch):
    # unkeyed alerts still post from their own thread: run it inline
    monkeypatch.setattr(A.threading, "Thread", _InlineThread)
    return Wire(monkeypatch)


class _InlineThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
        self._t, self._a, self._k = target, args, kwargs or {}

    def start(self):
        self._t(*self._a, **self._k)


def test_an_outage_opens_and_its_recovery_resolves_the_same_key(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _down(am)
    am.flush(5)
    _up(am)
    am.flush(5)
    assert wire.keyed() == [("firing", "mbg:gw-1:dev:a"), ("resolved", "mbg:gw-1:dev:a")]
    opening = wire.klopot[0]
    assert opening["resolved_type"] == "mbg_device_ok" and opening["type"] == "mbg_device"
    am.stop()


def test_mqtt_and_webhook_bodies_are_byte_for_byte_todays(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _down(am, "a")
    am.fire("error", "dev:b:down", "b", "down — not responding", context={"device_id": "b"})
    am.flush(5)
    keyed, plain = mq.sent
    assert set(keyed) == set(plain)
    assert {k: v for k, v in keyed.items() if k not in ("ts", "key", "source", "device_id")} == \
        {k: v for k, v in plain.items() if k not in ("ts", "key", "source", "device_id")}
    assert set(wire.webhook[0]) == set(wire.webhook[1])
    am.stop()


def test_alerts_disabled_mqtt_and_webhook_silent_but_a_held_recovery_still_reaches_klopot(
        wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _down(am)
    am.flush(5)
    am.configure({"enabled": False, "mqtt": True, "webhook_url": "http://hook.test/x",
                  "alertd": {"enabled": True, "url": URL}})
    n_mqtt, n_hook = len(mq.sent), len(wire.webhook)
    _up(am)
    am.flush(5)
    assert len(mq.sent) == n_mqtt and len(wire.webhook) == n_hook
    assert wire.keyed()[-1] == ("resolved", "mbg:gw-1:dev:a")
    am.stop()


def test_alerts_disabled_opens_nothing(wire, monkeypatch):
    am, mq = _am(monkeypatch, enabled=False)
    _down(am)
    am.flush(5)
    _up(am)
    am.flush(5)
    assert wire.klopot == [] and mq.sent == []
    am.stop()


def test_a_flap_inside_min_interval_still_opens_the_second_outage_in_klopot(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _down(am)
    am.flush(5)
    _up(am)
    am.flush(5)
    _down(am)                                    # inside min_interval_s of the first down
    am.flush(5)
    assert wire.keyed() == [("firing", "mbg:gw-1:dev:a"), ("resolved", "mbg:gw-1:dev:a"),
                            ("firing", "mbg:gw-1:dev:a")]
    assert [m["message"] for m in mq.sent] == ["down — not responding", "recovered — connected"]
    am.stop()


def test_a_recovery_without_an_open_episode_sends_nothing_to_klopot(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _up(am)
    am.flush(5)
    assert wire.klopot == []
    assert mq.sent and mq.sent[0]["message"] == "recovered — connected"     # MQTT as today
    am.stop()


def test_a_refire_of_an_open_episode_sends_nothing(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    am.fire("warn", "bridge:pi:7001:line", "Pi :7001", "line errors", transition=True,
            episode="bridge:pi:7001:line")
    am.flush(5)
    am.fire("warn", "bridge:pi:7001:line", "Pi :7001", "line errors", transition=True,
            episode="bridge:pi:7001:line")
    am.flush(5)
    assert wire.keyed() == [("firing", "mbg:gw-1:bridge:pi:7001:line")]
    am.stop()


def test_unpaired_alerts_post_exactly_as_today(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    am.fire("error", "config", "Config", "config.yaml failed to load")
    am.flush(5)
    assert [set(b) for b in wire.klopot] == [{"type", "context", "source"}]
    am.stop()


def test_without_a_gateway_id_the_scope_is_the_instance_id(wire, monkeypatch):
    am, mq = _am(monkeypatch, scope="")
    _down(am)
    am.flush(5)
    key = wire.keyed()[0][1]
    assert key.startswith("mbg:i-") and key.endswith(":dev:a")
    am.stop()


def test_a_scope_change_mid_episode_resolves_the_stored_key(wire, monkeypatch):
    holder = {"scope": "gw-old"}
    mq = Mqtt()
    am = AlertManager({"enabled": True, "alertd": {"enabled": True, "url": URL}}, mq, None,
                      scope=lambda: holder["scope"])
    _down(am)
    am.flush(5)
    holder["scope"] = "gw-new"
    _up(am)
    am.flush(5)
    assert wire.keyed() == [("firing", "mbg:gw-old:dev:a"), ("resolved", "mbg:gw-old:dev:a")]
    am.stop()


def test_the_status_page_counts_episodes(wire, monkeypatch):
    am, mq = _am(monkeypatch)
    _down(am, "a")
    _down(am, "b")
    am.flush(5)
    st = am.alertd_status()
    assert st["episodes"] == {"open": 2, "pending_resolve": 0}
    am.stop()


def test_the_ledger_file_lives_in_the_state_dir(wire, monkeypatch, tmp_path):
    mq = Mqtt()
    am = AlertManager({"enabled": True, "alertd": {"enabled": True, "url": URL}}, mq, None,
                      state_dir=tmp_path, scope=lambda: "gw")
    _down(am)
    am.flush(5)
    assert (tmp_path / "alertd_episodes.json").exists()
    am.stop()
