# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Two editors of one rule (live audit A, M3): the second save is refused with
what is stored now, never silently put over the first. A stop is never held."""
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules import OV
from tests.rules.test_rules_api import _rule_app


@needs_tc
def test_a_stale_rule_save_is_refused_and_says_what_is_stored(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    r = client.get("/api/rules/ov-inv1")
    tag = r.headers["ETag"]
    assert client.get("/api/rules").json()["rules"][0]["etag"] == tag
    mine = {**OV, "label": "first"}
    first = client.put("/api/rules/ov-inv1", json=mine, headers={"If-Match": tag})
    assert first.status_code == 200, first.text
    assert first.headers["ETag"] != tag
    second = client.put("/api/rules/ov-inv1", json={**OV, "label": "second"}, headers={"If-Match": tag})
    assert second.status_code == 412
    d = second.json()["detail"]
    assert d["errors"] and d["current"]["label"] == "first" and d["etag"] == first.headers["ETag"]
    assert rt.raw["ov-inv1"]["label"] == "first"
    # over it, said: the tag now
    assert client.put("/api/rules/ov-inv1", json={**OV, "label": "second"}, headers={"If-Match": d["etag"]}).status_code == 200
    # without the header, as before
    assert client.put("/api/rules/ov-inv1", json={**OV, "label": "third"}).status_code == 200


@needs_tc
def test_arming_changes_the_revision_and_a_stop_is_never_held_back(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    tag = client.get("/api/rules/ov-inv1").headers["ETag"]
    assert client.post("/api/rules/ov-inv1/mode", json={"mode": "armed"}, headers={"If-Match": tag}).status_code == 200
    # an editor opened while it was in shadow does not know it drives a target now
    assert client.put("/api/rules/ov-inv1", json=OV, headers={"If-Match": tag}).status_code == 412
    r = client.post("/api/rules/ov-inv1/mode", json={"mode": "shadow"}, headers={"If-Match": '"stale"'})
    assert r.status_code == 200 and rt.rules["ov-inv1"].mode == "shadow"
    assert client.delete("/api/rules/ov-inv1", headers={"If-Match": '"stale"'}).status_code == 412
    assert client.delete("/api/rules/ov-inv1").status_code == 200
