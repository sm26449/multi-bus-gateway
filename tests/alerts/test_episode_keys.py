# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053: the episode key, the keyed Klopot bodies and the paired catalog."""
import re

import pytest

from multibus.outputs.alerting import alertd_catalog as C
from multibus.outputs.alerting.alertd_client import AlertdClient, type_for
from multibus.outputs.alerting.episodes import MAX_KEY_LEN, episode_key, family_of

KEY_RE = re.compile(r"^[A-Za-z0-9._:@/-]{1,128}$")


# ── the key ──────────────────────────────────────────────────────────────────
def test_a_valid_key_is_used_as_is():
    assert episode_key("mbg-a1b2c3", "dev:fronius-1") == "mbg:mbg-a1b2c3:dev:fronius-1"


@pytest.mark.parametrize("episode", [
    "alarm:hp:error code@E 12",                     # a space, from a template field/value
    "alarm:hp:fault/ä@5",                           # a non-ASCII field name
    "dev:" + "x" * 300,                             # device ids are unbounded
])
def test_an_odd_or_long_name_is_sanitised_deterministically_and_stays_valid(episode):
    k = episode_key("i-0123abcd", episode)
    assert KEY_RE.match(k) and len(k) <= MAX_KEY_LEN == 128
    assert k == episode_key("i-0123abcd", episode)          # deterministic
    assert re.search(r"-h[0-9a-f]{10}$", k)


def test_sanitising_never_merges_two_names():
    a = episode_key("s", "alarm:hp:fault a@1")
    b = episode_key("s", "alarm:hp:fault_a@1")              # what the first sanitises to
    assert a != b


def test_two_long_names_with_the_same_prefix_differ():
    assert episode_key("s", "dev:" + "x" * 200 + "1") != episode_key("s", "dev:" + "x" * 200 + "2")


def test_the_hash_covers_the_scope():
    long = "dev:" + "y" * 200
    assert episode_key("gw-a", long)[-12:] != episode_key("gw-b", long)[-12:]


@pytest.mark.parametrize("episode,family", [
    ("dev:x", "device"), ("sink:mqtt", "sink"), ("alarm:d:f@1", "alarm"),
    ("bridge:pi:7001:line", "bridge"), ("vmeter:em24:held", "vmeter"), ("rules:stalled", "rules"),
])
def test_family_of(episode, family):
    assert family_of(episode) == family


# ── the bodies ───────────────────────────────────────────────────────────────
ALERT = {"ts": 1.0, "severity": "error", "source": "Fronius", "message": "down — not responding",
         "key": "dev:fronius:down", "host": "df4b4b28f5ec", "device_id": "fronius"}


def test_an_unkeyed_body_is_exactly_todays():
    body = AlertdClient({"source": "multi-bus-gateway"}).build_payload(ALERT)
    assert set(body) == {"type", "context", "source"}


def test_an_opening_carries_the_key_and_the_resolved_type():
    body = AlertdClient({}).build_payload(ALERT, idempotency_key="mbg:s:dev:fronius",
                                          resolved_type="mbg_device_ok")
    assert body["type"] == "mbg_device"
    assert body["idempotency_key"] == "mbg:s:dev:fronius"
    assert body["resolved_type"] == "mbg_device_ok"
    assert "status" not in body                              # firing is Klopot's default


def test_a_recovery_is_resolved_with_the_failure_type_and_an_info_context():
    rec = dict(ALERT, severity="info", message="recovered — connected", key="dev:fronius:up")
    body = AlertdClient({}).build_payload(rec, idempotency_key="mbg:s:dev:fronius", status="resolved",
                                          type_override="mbg_device")
    assert body["status"] == "resolved" and body["type"] == "mbg_device"
    assert body["context"]["severity"] == "info"
    assert body["context"]["message"] == "recovered — connected"
    assert "resolved_type" not in body


def test_the_hostname_is_never_part_of_the_key():
    assert "df4b4b28f5ec" not in episode_key("i-0123abcd", "dev:fronius")


# ── the catalog ──────────────────────────────────────────────────────────────
PAIRED = ["mbg_device", "mbg_sink", "mbg_device_alarm", "mbg_bridge", "mbg_vmeter", "mbg_rules_engine"]


def test_rules_stalled_has_its_own_type_and_other_rules_keys_do_not():
    assert type_for("rules:stalled") == ("mbg_rules_engine", "fire")
    for k in ("rules:store", "rules:entry", "rules:r1:load", "rules:vanished"):
        assert type_for(k) == ("mbg_event", "fire")


def test_every_paired_type_has_an_info_resolution_without_cooldown():
    rows = {r["type"]: r for r in C.catalog()}
    assert set(C.PAIRS) == set(PAIRED)
    for fail, ok in C.PAIRS.items():
        assert ok == fail + "_ok"
        assert rows[ok]["severity"] == "info" and rows[ok]["min_repeat_min"] == 0
        assert rows[ok]["kind"] == "resolution"
        assert rows[fail]["min_repeat_min"] == 0             # no per-type cooldown (Q2)
    assert rows["mbg_rules_engine"]["severity"] == "critical"


def test_the_pack_has_21_templates_routed():
    pack = C.build_pack()
    types = {t["type"] for t in pack["templates"]}
    assert len(types) == 21
    assert {r["template"] for r in pack["routes"]} == types


def test_unpaired_types_keep_their_cooldown():
    rows = {r["type"]: r for r in C.catalog()}
    for t in ("mbg_config", "mbg_influx_auth", "mbg_influx_dropped", "mbg_gateway", "mbg_event"):
        assert rows[t]["min_repeat_min"] > 0
