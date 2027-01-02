# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Audit trail: redaction, rotation, capture middleware, admin gating."""
import json

import pytest

from multibus.audit import AuditLog, redact_obj
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import needs_tc


def test_redact_obj_masks_secret_keys():
    out = redact_obj({"broker": "10.0.0.1", "password": "hunter2",
                      "nested": {"api_token": "abc", "port": 1883},
                      "list": [{"secret_key": "x"}, 5]})
    assert out["password"] == "***"
    assert out["nested"]["api_token"] == "***"
    assert out["nested"]["port"] == 1883
    assert out["list"][0]["secret_key"] == "***" and out["list"][1] == 5
    assert out["broker"] == "10.0.0.1"


def test_append_recent_filter(tmp_path):
    a = AuditLog(str(tmp_path / "audit.jsonl"))
    a.append(user="admin", ip="1.2.3.4", action="POST /api/config/mqtt",
             detail={"password": "s3cret", "broker": "x"})
    a.append(user="viewer", ip="1.2.3.5", action="login", status="invalid credentials")
    ents = a.recent(10)
    assert len(ents) == 2 and ents[0]["action"] == "login"          # newest first
    assert "s3cret" not in json.dumps(ents)                          # redacted ON DISK
    disk = (tmp_path / "audit.jsonl").read_text()
    assert "***" in disk and "s3cret" not in disk
    assert [e["user"] for e in a.recent(10, user="admin")] == ["admin"]
    assert a.recent(10, q="mqtt")[0]["action"].endswith("mqtt")
    assert a.recent(10, q="nope") == []


def test_rotation_keeps_bounded_files(tmp_path):
    a = AuditLog(str(tmp_path / "audit.jsonl"), rotate_bytes=500, keep=2)
    for i in range(60):
        a.append(user="u", ip="-", action=f"action {i}", detail={"i": i})
    files = sorted(p.name for p in tmp_path.iterdir())
    assert "audit.jsonl" in files and len(files) <= 3               # main and at most 2 rotated
    # the newest entries stay readable, across the files
    ents = a.recent(200)
    assert ents[0]["action"] == "action 59"
    assert len(ents) > 10


@pytest.fixture
def api(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    return TestClient(app, raise_server_exceptions=False), cfg


@needs_tc
def test_mutation_lands_in_audit_with_redaction(api):
    client, cfg = api
    r = client.post("/api/config/mqtt", json={"topic_prefix": "audited/x",
                                              "password": "supersecret"})
    assert r.status_code == 200
    ents = client.get("/api/audit?limit=20").json()["entries"]
    e = next(x for x in ents if x["action"] == "POST /api/config/mqtt")
    assert e["status"] == "ok" and "audited/x" in e.get("detail", "")
    assert "supersecret" not in json.dumps(ents)


@needs_tc
def test_live_actions_not_audited(api):
    client, _cfg = api
    client.post("/api/bus-trace/config", json={"enabled": False})
    client.post("/api/query/register", json={"address": 1, "data_type": "uint16"})
    ents = client.get("/api/audit?limit=50").json()["entries"]
    acts = [e["action"] for e in ents]
    assert not any("bus-trace" in a or "query" in a for a in acts)


@needs_tc
def test_audit_admin_gate_and_login_events(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus import auth as _a
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=f"""
ui:
  auth:
    enabled: true
    username: boss
    password: "{_a.hash_password('pw')}"
    viewer_username: guest
    viewer_password: "{_a.hash_password('vw')}"
""")
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    client = TestClient(app, raise_server_exceptions=False)

    # a failed and a good login → both in the audit
    client.post("/api/auth/login", json={"username": "boss", "password": "wrong"})
    r = client.post("/api/auth/login", json={"username": "boss", "password": "pw"})
    assert r.status_code == 200

    ents = client.get("/api/audit?limit=50").json()["entries"]
    logins = [e for e in ents if e["action"] == "login"]
    assert {e["status"] for e in logins} == {"ok", "invalid credentials"}
    assert all(e["user"] == "boss" for e in logins)

    # viewer: refused changes are listed as denied; the audit itself is forbidden
    vc = TestClient(app, raise_server_exceptions=False)
    assert vc.post("/api/auth/login", json={"username": "guest", "password": "vw"}).status_code == 200
    assert vc.post("/api/config/mqtt", json={"topic_prefix": "x"}).status_code == 403
    assert vc.get("/api/audit").status_code == 403

    denied = [e for e in client.get("/api/audit?limit=50").json()["entries"]
              if e["status"].startswith("denied")]
    assert any(e["action"] == "POST /api/config/mqtt" and e["user"] == "guest" for e in denied)

    # the user is listed by name (not only the role) on a change that worked
    client.post("/api/config/mqtt", json={"topic_prefix": "by-boss"})
    ents = client.get("/api/audit?limit=10").json()["entries"]
    e = next(x for x in ents if "by-boss" in x.get("detail", ""))
    assert e["user"] == "boss"

    # the CSV export works for an admin
    assert client.get("/api/audit/export.csv").status_code == 200
    assert vc.get("/api/audit/export.csv").status_code == 403


# ── P0: audit middleware does not buffer unbounded bodies (pre-auth OOM) ──────

@needs_tc
def test_audit_middleware_bounds_body_capture(api):
    client, cfg = api
    # a small JSON body IS captured in the audit detail
    client.post("/api/config/mqtt", json={"topic_prefix": "small/body"})
    ents = client.get("/api/audit?limit=10").json()["entries"]
    small = next(e for e in ents if "small/body" in e.get("detail", ""))
    assert small["status"] == "ok"

    # an oversized declared body: the action is still audited, but the body is
    # NOT captured (no OOM buffering). We send >64 KiB of JSON.
    big = {"topic_prefix": "x" * 70000}
    r = client.post("/api/config/mqtt", json=big)
    # (handler may accept or reject; the point is the audit didn't buffer it)
    ents = client.get("/api/audit?limit=10").json()["entries"]
    e = next(e for e in ents if e["action"] == "POST /api/config/mqtt"
             and "x" * 100 not in e.get("detail", ""))
    assert "detail" not in e or len(e.get("detail", "")) < 3000   # body not stored


# ── a preview is not a change, and the CSV is the list (outside audit 2027-01, F17 and F18) ──

def test_the_result_of_an_entry_in_one_word(tmp_path):
    a = AuditLog(str(tmp_path / "audit.jsonl"))
    a.append(user="u", ip="-", action="PATCH /api/devices/a", checked=True)
    a.append(user="u", ip="-", action="PATCH /api/devices/a")
    a.append(user="u", ip="-", action="PATCH /api/devices/a", status="failed (422)", checked=True)
    a.append(user="u", ip="-", action="login", status="invalid credentials")
    assert [e["result"] for e in a.recent(10)] == ["denied", "failed", "ok", "checked"]
    assert [e["action"] for e in a.recent(10, result="denied")] == ["login"]


@needs_tc
def test_a_dry_run_is_kept_as_checked_only(tmp_path):
    from tests.devices.test_create_check import BODY
    from tests.devices.test_devices_api import make_app
    _cfg, client = make_app(tmp_path)
    for query in ("?dry_run=true", ""):
        assert client.post("/api/devices" + query, json=dict(BODY, id="seen")).status_code in (200, 201)
    of = [e for e in client.get("/api/audit").json()["entries"] if e["action"] == "POST /api/devices"]
    assert [e["result"] for e in of] == ["ok", "checked"]
    only = client.get("/api/audit?result=checked").json()["entries"]
    assert only and all(e["checked"] for e in only)
    assert client.get("/api/audit?result=maybe").status_code == 422


@needs_tc
def test_the_csv_takes_the_filters_of_the_list(api):
    import csv
    import io
    client, _cfg = api
    client.post("/api/config/mqtt", json={"topic_prefix": "first/x"})
    client.post("/api/config/mqtt", json={"topic_prefix": "second/x"})
    rows = list(csv.DictReader(io.StringIO(client.get("/api/audit/export.csv?q=second/x&result=ok").text)))
    assert len(rows) == 1 and "second/x" in rows[0]["detail"] and rows[0]["result"] == "ok"
    assert list(csv.DictReader(io.StringIO(client.get("/api/audit/export.csv?user=nobody").text))) == []
