# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Codex lot L09: what is retained on the broker follows what the gateway knows
(CX-MQTT-01/02/03, ADR-0066)."""
import json
from types import SimpleNamespace

import pytest

import multibus.mqtt_publisher as mp
from multibus.config import MQTTConfig
from multibus.mqtt_publisher import MQTTPublisher


class Broker:
    """A client whose broker keeps retained messages."""

    def __init__(self):
        self.retained, self.sent, self.up = {}, [], True

    def publish(self, topic, payload, qos=0, retain=False):
        if not self.up:
            return SimpleNamespace(rc=mp.mqtt.MQTT_ERR_NO_CONN, wait_for_publish=lambda timeout: None)
        self.sent.append((topic, payload))
        if retain:
            self.retained.pop(topic, None) if payload == "" else self.retained.update({topic: payload})
        return SimpleNamespace(rc=mp.mqtt.MQTT_ERR_SUCCESS, wait_for_publish=lambda timeout: None)

    def __getattr__(self, name):
        return lambda *a, **k: None


def _pub(client=None, **cfg):
    pub = MQTTPublisher(MQTTConfig(enabled=False, retain=True, ha_discovery_enabled=False, **cfg), [])
    pub.client = client or Broker()
    pub.connected = True
    return pub


def _reconnect(pub):
    pub.client.up = True
    pub._on_connect(pub.client, None, None, 0)


def _away(pub):
    pub.client.up = pub.connected = False


def test_a_value_deleted_while_the_broker_is_away_is_cleared_at_the_reconnect():
    pub = _pub()
    pub.publish("m/energy", 123)
    _away(pub)
    assert pub.clear_topics({"m/energy"}) == 0
    assert "m/energy" in pub.client.retained
    _reconnect(pub)
    assert "m/energy" not in pub.client.retained and not pub._owed


def test_a_topic_published_again_meanwhile_is_not_cleared():
    pub = _pub()
    _away(pub)
    pub.clear_topics({"m/energy", "m/power"})
    pub.discovery_hooks.append(lambda: pub._publish("m/energy", "7", retain=True))   # announced again
    pub.config.ha_discovery_enabled = True
    pub.has_primary = False
    _reconnect(pub)
    assert pub.client.retained["m/energy"] == "7"
    assert ("m/power", "") in pub.client.sent and ("m/energy", "") not in pub.client.sent


def test_an_owed_clear_survives_a_restart(tmp_path):
    path = tmp_path / "owed.json"
    pub = _pub()
    pub.keep_owed_in(path)
    _away(pub)
    pub.clear_topics({"m/energy"})
    assert path.stat().st_mode & 0o777 == 0o600
    after = _pub()
    after.client.retained["m/energy"] = "123"
    after.connected = False
    after.keep_owed_in(path)
    _reconnect(after)
    assert "m/energy" not in after.client.retained and not path.exists()


def test_a_damaged_or_hostile_list_is_no_reason_not_to_start(tmp_path):
    path = tmp_path / "owed.json"
    path.write_text("{cut")
    _pub().keep_owed_in(path)
    path.write_text(json.dumps({"localhost:1883": ["#", "a/+/b", 5, ""]}))
    pub = _pub()
    pub.keep_owed_in(path)
    assert not any(pub._owed.values())


def test_a_clear_is_owed_to_the_broker_that_holds_the_value():
    pub = _pub(broker="a", port=1883)
    _away(pub)
    pub.clear_topics({"m/energy"})
    pub.config = MQTTConfig(enabled=False, retain=True, ha_discovery_enabled=False, broker="b", port=1883)
    _reconnect(pub)
    assert ("m/energy", "") not in pub.client.sent
    pub.config = MQTTConfig(enabled=False, retain=True, ha_discovery_enabled=False, broker="a", port=1883)
    _reconnect(pub)
    assert ("m/energy", "") in pub.client.sent


def test_a_standby_takes_nothing_back(monkeypatch):
    pub = _pub()
    _away(pub)
    pub.clear_topics({"m/energy"})
    monkeypatch.setattr(mp.gateway_role, "is_active", lambda: False)
    _reconnect(pub)
    assert ("m/energy", "") not in pub.client.sent and pub._owed


def test_a_clear_refused_on_a_live_connection_is_tried_again(monkeypatch):
    pub = _pub()
    pub.client.up = False                            # the send fails, no disconnect yet
    pub.clear_topics({"m/energy"})
    pub.client.up = True
    pub._owed_tried = -100.0
    pub.publish_register_data("normal", {})
    assert ("m/energy", "") in pub.client.sent


# ── CX-MQTT-02 ───────────────────────────────────────────────────────────────

@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mp.time, "monotonic", lambda: now[0])
    return now


def _throttled(monkeypatch):
    pub = _pub(min_interval_s=5)
    monkeypatch.setattr(pub, "_ensure_throttle_flusher", lambda mi: None)
    return pub


def test_a_final_value_refused_by_the_broker_is_sent_at_the_next_flush(monkeypatch, clock):
    pub = _throttled(monkeypatch)
    pub._publish_throttled("m/p", 1.0, "changed", 0, 5, 0)
    pub._publish_throttled("m/p", 2.0, "changed", 0, 5, 0)       # held
    clock[0] += 6
    pub.client.up = False
    assert pub.flush_throttled() == 0
    pub.client.up = True
    assert pub.flush_throttled() == 1 and pub.client.retained["m/p"] == "2.0"


def test_a_newer_value_replaces_the_one_that_waits(monkeypatch, clock):
    pub = _throttled(monkeypatch)
    pub.client.up = False
    assert not pub._publish_throttled("m/p", 1.0, "changed", 0, 5, 0)     # refused, kept
    assert not pub._publish_throttled("m/p", 3.0, "changed", 0, 5, 0)
    pub.client.up = True
    assert pub.flush_throttled() == 1 and pub.client.retained["m/p"] == "3.0"


def test_a_value_read_while_the_broker_was_away_replaces_the_refused_one(monkeypatch, clock):
    pub = _throttled(monkeypatch)
    pub.client.up = False
    pub._publish_throttled("m/p", 1.0, "changed", 0, 5, 0)
    pub.connected = False
    reg = SimpleNamespace(name="p", mqtt_enabled=True, mqtt_topic=None)
    pub.publish_register_data("normal", {1: {"register": reg, "value": 9.0}}, topic_prefix="m")
    pub.client.up = pub.connected = True
    assert pub.flush_throttled() == 1 and pub.client.retained["m/p"] == "9.0"


def test_a_topic_that_can_never_be_sent_blocks_nothing(monkeypatch, clock):
    pub = _throttled(monkeypatch)
    real = pub.client.publish

    def strict(topic, payload, **kw):
        if "+" in topic:
            raise ValueError("Publish topic cannot contain wildcards.")
        return real(topic, payload, **kw)
    pub.client.publish = strict
    pub.clear_topics({"m/a +", "m/b"})
    assert not any(pub._owed.values())
    pub._publish_throttled("m/a +", 1.0, "changed", 0, 5, 0)
    assert not pub._throttle_pending


def test_asking_again_every_cycle_does_not_write_the_disk_every_cycle(tmp_path, monkeypatch):
    pub = _pub()
    pub.keep_owed_in(tmp_path / "owed.json")
    _away(pub)
    saves = []
    monkeypatch.setattr(mp.os, "fsync", lambda fd: saves.append(fd))
    for _ in range(5):
        pub.clear_topics({"m/soc"})
    assert len(saves) == 1


def test_a_live_value_that_waits_is_not_thrown_away_by_an_old_clear(monkeypatch, clock):
    pub = _throttled(monkeypatch)
    _away(pub)
    pub.clear_topics({"m/p"})
    pub._throttle_pending["m/p"] = 4.0
    _reconnect(pub)
    assert ("m/p", "") not in pub.client.sent and pub.flush_throttled() == 1


# ── CX-MQTT-03 ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("in_place", [False, True])
def test_a_move_to_another_broker_and_prefix_says_nothing_in_the_new_name_there(monkeypatch, in_place):
    pub = _pub(broker="a", topic_prefix="old")
    pub._status_topic, pub._client_broker = "old/status", "a:1883"
    old = pub.client
    old.retained["old/status"] = "online"
    monkeypatch.setattr(pub, "_setup_client", lambda: None)
    monkeypatch.setattr(pub, "_try_connect", lambda: True)
    if in_place:
        pub.config.broker, pub.config.topic_prefix = "b", "new"
        pub.reconnect()
        pub.disconnect()
    else:
        cfg = MQTTConfig(enabled=False, broker="b", topic_prefix="new")
        pub.update_config(cfg)
        pub.disconnect()
    assert not [t for t, _p in old.sent if t.startswith("new/")]
    assert "old/status" not in old.retained


def test_a_plain_stop_still_says_offline():
    pub = _pub(topic_prefix="gw")
    pub._status_topic = "gw/status"
    pub.disconnect()
    assert pub.client.retained["gw/status"] == "offline"


def test_the_flusher_lives_after_a_reconnect(monkeypatch):
    pub = _pub()
    pub.config.enabled = True
    monkeypatch.setattr(pub, "_setup_client", lambda: None)
    monkeypatch.setattr(pub, "_try_connect", lambda: True)
    assert pub.reconnect() and not pub._stop_reconnect.is_set()
    pub.config.enabled = False


@pytest.mark.parametrize('how', ['off', 'moved', 'away'])
def test_home_assistant_discovery_switched_off_takes_every_entity_back(how):
    """MQTT-HA-1: the entities of devices and virtual meters stayed in Home Assistant."""
    from multibus.config import SelectedRegister
    pub = _pub()
    on = MQTTConfig(enabled=False, retain=True, ha_discovery_enabled=True)
    pub.update_config(on)
    reg = SelectedRegister(address=1, name='power_active_total', label='Power', unit='W', data_type='float', poll_group='realtime')
    pub.publish_device_discovery('meter', 'Meter', 'm', [reg])
    pub.publish_vmeter_discovery([{'id': 'em24', 'name': 'EM24'}])
    announced = {t for t in pub.client.retained if t.startswith('homeassistant/')}
    assert len(announced) > 5
    if how == 'away':
        _away(pub)
    pub.update_config(MQTTConfig(enabled=False, retain=True, ha_discovery_enabled=how == 'moved', ha_discovery_prefix='ha' if how == 'moved' else 'homeassistant'))
    if how == 'away':
        assert announced <= set(pub.client.retained)
        _reconnect(pub)
    assert not announced & set(pub.client.retained)


def test_a_standby_takes_nothing_back_until_it_is_the_active_one(monkeypatch):
    pub = _pub()
    pub.publish("m/energy", 123)
    role = [False]
    monkeypatch.setattr(mp.gateway_role, "is_active", lambda: role[0])
    assert pub.clear_topics({"m/energy"}) == 0 and "m/energy" in pub.client.retained
    role[0] = True
    assert pub.settle_clears() == 1 and "m/energy" not in pub.client.retained


def test_only_the_discovery_switch_is_applied_from_the_primarys_page():
    pub = _pub()
    pub.switch_discovery(True)
    pub.publish_vmeter_discovery([{'id': 'em24', 'name': 'EM24'}])
    assert any(t.startswith('homeassistant/') for t in pub.client.retained)
    pub.switch_discovery(False)
    assert not any(t.startswith('homeassistant/') for t in pub.client.retained)
    assert pub.publish_vmeter_discovery([{'id': 'em24', 'name': 'EM24'}]) == 0


def test_a_topic_said_again_through_an_alias_is_not_cleared():
    pub = _pub(compat_aliases=[{'from': 'new/', 'to': 'old/'}])
    pub.client.retained['old/energy'] = '1'
    _away(pub)
    pub.clear_topics({'old/energy'})
    pub.client.up = pub.connected = True
    pub.publish('new/energy', 5)
    pub.settle_clears()
    assert pub.client.retained['old/energy'] == '5'
