# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Undo of an installation's delete (live audit A, L15), as devices have."""
import copy

from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _app
from tests.devices.test_dependents import _units_stop  # noqa: F401 — the units' stand-in stops
from tests.endpoints.test_endpoints import needs_tc


@needs_tc
def test_a_deleted_installation_comes_back_locked_with_its_commands_off(tmp_path):
    cfg, _a, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    raw = copy.deepcopy(cfg.get_raw_endpoint("pv"))
    units = [d.id for d in cfg.endpoint_devices("pv")]
    on = {c["name"] for h in [raw, *(raw.get("groups") or [])] for c in h.get("commands") or [] if c.get("enabled") is not False}
    assert on, "the fixture enables a command"
    d = client.delete("/api/endpoints/pv")
    assert d.status_code == 200, d.text
    assert set(d.json()["restore_resets"]["commands"]) == on
    assert cfg.get_raw_endpoint("pv") is None
    r = client.post("/api/endpoints/pv/restore")
    assert r.status_code == 200, r.text
    assert set(r.json()["reset"]["commands"]) == on
    back = cfg.get_raw_endpoint("pv")
    assert back["write_locked"] is True
    assert all(c["enabled"] is False for h in [back, *(back.get("groups") or [])] for c in h.get("commands") or [])
    assert [x.id for x in cfg.endpoint_devices("pv")] == units
    assert {k: v for k, v in back.items() if k not in ("write_locked", "groups", "commands")} == \
           {k: v for k, v in raw.items() if k not in ("write_locked", "groups", "commands")}
    # once: it is there now, and there is nothing left to bring back
    assert client.post("/api/endpoints/pv/restore").status_code == 404
    assert client.post("/api/endpoints/never/restore").status_code == 404


@needs_tc
def test_a_unit_says_where_it_publishes_when_no_pattern_is_stored(tmp_path):
    cfg, _a, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    units = client.get("/api/endpoints/pv").json()["units"]
    want = {d.id: d.mqtt_topic_prefix for d in cfg.endpoint_devices("pv")}
    assert {u["device_id"]: u["topic_prefix"] for u in units} == want and all(want.values())


@needs_tc
def test_a_total_without_a_name_is_said_in_words(tmp_path):
    _cfg, _a, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    r = client.put("/api/endpoints/pv", json={"totals": {"": {"op": "sum", "from": ["x"]}}})
    assert r.status_code == 422 and r.json()["detail"]["errors"] == ["totals: a total needs a name"]


@needs_tc
def test_a_unit_taken_out_by_an_edit_takes_its_values_with_it(tmp_path):
    """MQTT-LEFT-1: only a delete of the whole installation did; the last values and "online" stayed retained."""
    from tests.commands.test_commands_api import _Mqtt
    mq, cleared = _Mqtt(), set()
    mq.clear_topics = cleared.update
    mq.register_topics = lambda regs, prefix: {f'{prefix}/{r.name}' for r in regs}
    cfg, _a, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mqtt=mq)
    units = {d.id: d.mqtt_topic_prefix for d in cfg.endpoint_devices("pv")}
    raw = copy.deepcopy(cfg.get_raw_endpoint("pv"))
    holder = raw if raw.get("units") else next(g for g in raw["groups"] if len(g.get("units") or []) > 1)
    assert len(holder["units"]) > 1
    holder["units"].pop()
    r = client.put("/api/endpoints/pv?force=true", json=raw)
    assert r.status_code == 200, r.text
    left = {d.id for d in cfg.endpoint_devices("pv")}
    gone, = set(units) - left
    assert cleared and all(t.startswith(units[gone] + '/') for t in cleared)
    assert units[gone] + '/availability' in cleared


@needs_tc
def test_a_unit_that_only_got_another_id_keeps_its_topics(tmp_path):
    from tests.commands.test_commands_api import _Mqtt
    mq, cleared = _Mqtt(), set()
    mq.clear_topics = cleared.update
    mq.register_topics = lambda regs, prefix: {f'{prefix}/{r.name}' for r in regs}
    cfg, _a, client = _app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mqtt=mq)
    raw = copy.deepcopy(cfg.get_raw_endpoint("pv"))
    raw["groups"][0]["units"] = [1, {"unit_id": 2, "id": "east"}]      # its topics are named by its number
    before = {d.id: d.mqtt_topic_prefix for d in cfg.endpoint_devices("pv")}
    r = client.put("/api/endpoints/pv?force=true", json=raw)
    assert r.status_code == 200, r.text
    after = {d.id: d.mqtt_topic_prefix for d in cfg.endpoint_devices("pv")}
    assert set(after) == {"pv-u1", "east"} and after["east"] == before["pv-u2"]
    assert not cleared
