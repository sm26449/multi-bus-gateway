# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""New virtual meter template: a taken id is refused, an edit still overwrites."""
from tests.devices.test_devices_api import needs_tc
from tests.vmeters.test_vmeter_lifecycle import PORT_A, _save_template, app_with_mgr  # noqa: F401

BODY = {"name": "Second", "byte_order": "big", "port": PORT_A + 1, "unit_id": 2, "registers": [
    {"addr": "0x0000", "type": "uint16", "source_kind": "live", "source": "frequency", "scale": 100}]}


@needs_tc
def test_a_new_template_does_not_replace_one_with_its_id(app_with_mgr, tmp_path):  # noqa: F811
    client, _ = app_with_mgr
    assert _save_template(client).status_code == 200
    files = {p: p.read_bytes() for p in (tmp_path / "templates").rglob("*") if p.is_file()}
    assert files
    r = client.put("/api/virtual-meters/template/t_em", json={**BODY, "create": True})
    assert r.status_code == 409 and "t_em" in str(r.json()["detail"])
    assert {p: p.read_bytes() for p in files} == files


@needs_tc
def test_a_free_id_is_created_and_an_edit_still_writes(app_with_mgr):  # noqa: F811
    client, _ = app_with_mgr
    assert client.put("/api/virtual-meters/template/t_new", json={**BODY, "create": True}).status_code == 200
    assert client.put("/api/virtual-meters/template/t_new", json={**BODY, "name": "Renamed"}).status_code == 200
    got = client.get("/api/virtual-meters/template/t_new").json()
    assert got["name"] == "Renamed" and "create" not in got
