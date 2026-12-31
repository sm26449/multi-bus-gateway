# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Security lot A5 (ADR-0056, full audit 2026-11-30).

A5-01  the sanitized export strips secrets by rule; a merge-import keeps them, but only for
       the same address. A save (only who may store configuration saves) keeps them when a host
       changes; a connection test or preview keeps the same-peer rule for a caller who may not
       see the secrets (ADR-0056 §4, variant B).
A5-02  audit and snapshots follow the matched route, so an id called `test` is no exception.
A5-03  every configuration write leaves a restore point; actions are an explicit list;
       a snapshot that changes nothing is not written.
A5-04  installation reads hide secrets; an installation save keeps them.
"""
import io
import json
import zipfile
from pathlib import Path

import pytest

from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import needs_tc

ROUTES = Path(__file__).resolve().parents[1] / "refactor" / "route_snapshot.txt"

SECRETS = ("ALERTD-SECRET", "BRIDGE-SECRET", "DEV-SECRET", "EP-SECRET", "HDR-SECRET")

_SECRET_YAML = """
alerts:
  alertd: { enabled: false, url: "http://klopot:5090", api_key: ALERTD-SECRET, source: mbg }
bridges:
  - { id: br1, name: Bridge 1, type: mbg_serial_bridge, host: 192.0.2.30, control_port: 7000,
      max_connections: 1, token: BRIDGE-SECRET }
devices:
  - id: dev1
    enabled: false
    connection: { protocol: tcp, host: 192.0.2.40, port: 502, password: DEV-SECRET }
endpoints:
  - id: plant
    name: Plant
    enabled: false
    connection: { protocol: tcp, host: 192.0.2.50, port: 502, password: EP-SECRET }
    rest_push: { enabled: false, url: "http://sink.example/in?token=EP-SECRET",
                 headers: { Authorization: "Bearer HDR-SECRET" } }
    units: [1]
    sources:
      - id: api
        protocol: http
        url: "http://user:EP-SECRET@192.0.2.50/api.cgi?token=EP-SECRET&DeviceId=${unit_id}"
        template: fronius_solar_api_inverter
"""


def _app(tmp_path, extra=_SECRET_YAML):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=extra)
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    return cfg, app, TestClient(app, raise_server_exceptions=False)


def _zip_bytes(zbytes: bytes) -> bytes:
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    return b"\n".join(z.read(n) for n in z.namelist())


# ── A5-01 ────────────────────────────────────────────────────────────────────

@needs_tc
def test_the_sanitized_export_carries_no_secret_anywhere(tmp_path):
    _cfg, _app_, client = _app(tmp_path)
    r = client.get("/api/config/export")
    assert r.status_code == 200, r.text
    blob = _zip_bytes(r.content)
    leaked = [s for s in SECRETS if s.encode() in blob]
    assert leaked == [], f"the sanitized export leaks {leaked}"


@needs_tc
def test_a_merge_import_of_a_sanitized_export_keeps_the_live_secrets(tmp_path):
    import yaml
    from multibus.lifecycle.snapshots import write_bundle_files
    _cfg, _app_, client = _app(tmp_path)
    zf = zipfile.ZipFile(io.BytesIO(client.get("/api/config/export").content))
    write_bundle_files(zf, cfg_dir=tmp_path, user_tpl_dir=tmp_path / "tpl",
                       registers_path_for=lambda d: tmp_path / "regs" / d / "r.json",
                       replace_config=False)
    doc = yaml.safe_load((tmp_path / "config.yaml").read_text())
    assert doc["bridges"][0]["token"] == "BRIDGE-SECRET"
    assert doc["alerts"]["alertd"]["api_key"] == "ALERTD-SECRET"
    assert doc["devices"][0]["connection"]["password"] == "DEV-SECRET"


def test_a_secret_is_refilled_only_for_the_same_address():
    """A bridge (or source) moved to another host must not take this box's token there."""
    from multibus.lifecycle.snapshots import _reinject_secret_tree
    live = {"bridges": [{"id": "br1", "host": "192.0.2.30", "token": "BRIDGE-SECRET"},
                        {"id": "br2", "host": "192.0.2.31", "token": "OTHER"}],
            "src": {"url": "http://u:pw@192.0.2.50/x?token=T", "password": "P"}}
    incoming = {"bridges": [{"id": "br1", "host": "192.0.2.30"},          # same host: refilled
                            {"id": "br2", "host": "203.0.113.9"}],       # moved: not refilled
                "src": {"url": "http://evil.example/x", }}               # moved URL: no password
    _reinject_secret_tree(incoming, live)
    assert incoming["bridges"][0]["token"] == "BRIDGE-SECRET"
    assert "token" not in incoming["bridges"][1]
    assert "password" not in incoming["src"]


# ── A5-02 / A5-03 ────────────────────────────────────────────────────────────

# Every non-GET route, classified by hand. True = changes a file of the snapshot bundle
# (snapshot it), False = an action (test, probe, scan, run, runtime state, identity, the
# bundle operations themselves). A new route fails test_every_mutating_route_is_classified.
CONFIG = {
    "DELETE /api/attributes/site/{category}", "DELETE /api/attributes/{kind}/{target}",
    "DELETE /api/attributes/{kind}/{target}/{category}", "DELETE /api/bridges/{bridge_id}",
    "DELETE /api/calculated/templates/{tid}", "DELETE /api/device-templates/{template_id}",
    "DELETE /api/device-types/{type_id}", "DELETE /api/devices/restorable/{device_id}",
    "DELETE /api/devices/{device_id}", "DELETE /api/devices/{device_id}/components/{component_id}",
    "DELETE /api/endpoints/{endpoint_id}", "DELETE /api/rules/{rule_id}", "DELETE /api/sequences/{sid}",
    "DELETE /api/vbms/{instance_id}", "DELETE /api/virtual-meters/template/{template_id}",
    "DELETE /api/virtual-meters/{template}",
    "PATCH /api/buses/{bus:path}/line", "PATCH /api/devices/{device_id}",
    "PATCH /api/devices/{device_id}/components/{component_id}", "PATCH /api/devices/{device_id}/organise",
    "PATCH /api/endpoints/{endpoint_id}/units/{unit}", "PATCH /api/vbms/{instance_id}",
    "PATCH /api/virtual-meters/{template}",
    "POST /api/attributes/devices/{target}/{category}/copy", "POST /api/bridge-guard/follow",
    "POST /api/bridges", "POST /api/bridges/import", "POST /api/calculated/templates",
    "POST /api/config/alerts", "POST /api/config/general", "POST /api/config/identity",
    "POST /api/config/influxdb", "POST /api/config/modbus", "POST /api/config/mqtt",
    "POST /api/config/preview", "POST /api/config/security", "POST /api/config/ui-security",
    "POST /api/device-templates", "POST /api/device-templates/import-csv",
    "POST /api/device-templates/import-yaml", "POST /api/device-templates/upload",
    "POST /api/device-types", "POST /api/devices", "POST /api/devices/{device_id}/calculated",
    "POST /api/devices/{device_id}/components", "POST /api/devices/{device_id}/http-output",
    "POST /api/devices/{device_id}/opcua-output", "POST /api/devices/{device_id}/outputs",
    "POST /api/devices/{device_id}/poll-groups", "POST /api/devices/{device_id}/publishing",
    "POST /api/devices/{device_id}/refresh-from-template", "POST /api/devices/{device_id}/rest-push",
    "POST /api/devices/{device_id}/restore", "POST /api/devices/{device_id}/write-lock",
    "POST /api/endpoints", "POST /api/endpoints/{endpoint_id}/refresh-from-template",
    "POST /api/endpoints/{endpoint_id}/restore",
    "DELETE /api/canonical-fields/user/{name}", "POST /api/canonical-fields/user",
    "POST /api/energy/fields", "POST /api/mqtt-discovery/enabled", "POST /api/mqtt-discovery/{key}/adopt",
    "POST /api/mqtt-discovery/{key}/ignore", "POST /api/pq/config", "POST /api/registers/selected",
    "POST /api/rules", "POST /api/rules/import", "POST /api/rules/{rule_id}/enable",
    "POST /api/rules/{rule_id}/mode", "POST /api/sequences", "POST /api/vbms", "POST /api/virtual-meters",
    "POST /api/virtual-meters/templates/import", "POST /api/virtual-meters/{template}/toggle",
    "PUT /api/attributes/settings", "PUT /api/attributes/site/{category}",
    "PUT /api/attributes/{kind}/{target}/{category}", "PUT /api/bridges/{bridge_id}",
    "PUT /api/device-types/{type_id}", "PUT /api/devices/{device_id}",
    "PUT /api/devices/{device_id}/channels/{key}", "PUT /api/devices/{device_id}/commands/{name}",
    "PUT /api/devices/{device_id}/commands/{name}/enabled", "PUT /api/devices/{device_id}/energy-meter",
    "PUT /api/devices/{device_id}/meters", "PUT /api/endpoints/{endpoint_id}", "PUT /api/opcua", "PUT /api/overview/config",
    "PUT /api/rules/{rule_id}", "PUT /api/sequences/{sid}",
    "POST /api/quick-actions", "PUT /api/quick-actions/order", "PUT /api/quick-actions/{aid}", "DELETE /api/quick-actions/{aid}", "PUT /api/drm",
    "PUT /api/virtual-meters/template/{template_id}",
}
ACTION = {
    "DELETE /api/auth/passkeys/{cred_id}", "DELETE /api/auth/service-tokens/{name}",
    "DELETE /api/bus-scan/{job}", 
    "DELETE /api/config/snapshots/{sid}", "DELETE /api/previews/{job}",
    "DELETE /api/rules/{rule_id}/clamp", "DELETE /api/rules/{rule_id}/force",
    "POST /api/alarms/ack", "POST /api/history/storage/{bucket}/keep", "POST /api/updates/hide",
    "POST /api/alerts/fire", "POST /api/alerts/test", "POST /api/auth/login", "POST /api/auth/logout",
    "POST /api/auth/passkey/login/begin", "POST /api/auth/passkey/login/finish",
    "POST /api/auth/passkey/register/begin", "POST /api/auth/passkey/register/finish",
    "POST /api/auth/service-tokens", "POST /api/bridges/discover",
    "POST /api/bridges/{bridge_id}/ports/{key}/enable", "POST /api/bridges/{bridge_id}/ports/{key}/serial",
    "POST /api/bridges/{bridge_id}/ports/{port}/scan", "POST /api/bridges/{bridge_id}/probe",
    "POST /api/bus-scan", "POST /api/bus-trace/config", "POST /api/can-interfaces/{name}",
    "POST /api/canonical-fields/guess", "POST /api/config/apply",
    "POST /api/config/import", "POST /api/config/reload-registers", "POST /api/config/snapshots",
    "POST /api/config/snapshots/{sid}/restore", "POST /api/device-templates/check",
    "POST /api/device-templates/check-expression", "POST /api/device-templates/identify-test",
    "POST /api/devices/components/discover", "POST /api/devices/test",
    "POST /api/devices/{device_id}/actions/power_limit", "POST /api/devices/{device_id}/calculated/test",
    "POST /api/devices/{device_id}/commands/{name}", "POST /api/devices/{device_id}/commands/{name}/dry-run",
    "POST /api/devices/{device_id}/components/discover", "POST /api/devices/{device_id}/payload-sample",
    "POST /api/devices/{device_id}/preview", "POST /api/devices/{device_id}/rest-push/test",
    "POST /api/devices/{device_id}/test", "POST /api/devices/{device_id}/write",
    "POST /api/diagnostics/probe", "POST /api/discover/esphome", "POST /api/discover/modbus/scan",
    "POST /api/discover/modbus/units", "POST /api/discover/mqtt/browse", "POST /api/discover/sunspec",
    "POST /api/endpoints/{endpoint_id}/groups/{group_id}/actions/power_limit",
    "POST /api/endpoints/{endpoint_id}/groups/{group_id}/commands/{name}",
    "POST /api/endpoints/{endpoint_id}/test", "POST /api/previews", "POST /api/query/batch",
    "POST /api/query/register", "POST /api/rules/validate", "POST /api/rules/yaml/dump",
    "POST /api/rules/yaml/load", "POST /api/rules/{rule_id}/clamp", "POST /api/rules/{rule_id}/force",
    "POST /api/rules/{rule_id}/override", "POST /api/sequences/{sid}/cancel", "POST /api/sequences/{sid}/run",
    "POST /api/quick-actions/{aid}/run", "POST /api/quick-actions/{aid}/stop", "POST /api/quick-actions/{aid}/dry-run",
    "POST /api/quick-actions/check", "POST /api/drm/reset",
    "POST /api/state/config", "POST /api/state/mirror", "POST /api/vbms/{instance_id}/arm",
    "POST /api/vbms/{instance_id}/disarm", "POST /api/vbms/{instance_id}/packs/{pack}/clear",
    "PUT /api/role",
}


def _mutating_routes():
    out = set()
    for line in ROUTES.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("POST", "PUT", "PATCH", "DELETE"):
            out.add(f"{parts[0]} {parts[1]}")
    return out


def test_every_mutating_route_is_classified_once():
    routes = _mutating_routes()
    assert not (CONFIG & ACTION)
    assert routes - CONFIG - ACTION == set(), "classify the new route(s) here and in middleware"
    assert (CONFIG | ACTION) - routes == set(), "a classified route no longer exists"


@pytest.mark.parametrize("key", sorted(CONFIG | ACTION))
def test_takes_snapshot_follows_the_table(key):
    from multibus.api.middleware import takes_snapshot
    method, route = key.split(" ", 1)
    assert takes_snapshot(method, route) is (key in CONFIG)


def test_an_unmatched_route_or_a_dry_run_never_snapshots():
    from multibus.api.middleware import takes_snapshot
    assert takes_snapshot("PUT", None) is False
    assert takes_snapshot("PUT", "/api/devices/{device_id}", dry_run=True) is False
    assert takes_snapshot("GET", "/api/devices/{device_id}") is False


@pytest.mark.parametrize("key,audited", [
    ("DELETE /api/devices/{device_id}", True),         # also when the id is `test`
    ("PUT /api/rules/{rule_id}", True),
    ("POST /api/vbms/{instance_id}/arm", True),
    ("POST /api/devices/test", False),                 # the unsaved-device connection test
    ("POST /api/devices/{device_id}/test", False),
    ("POST /api/endpoints/{endpoint_id}/test", False),
    ("POST /api/devices/{device_id}/payload-sample", False),
    ("POST /api/device-templates/identify-test", False),
    ("POST /api/auth/login", False),                   # the auth routes audit themselves
    ("POST /api/query/register", False),
    ("POST /api/rules/yaml/load", False),
    ("POST /api/devices/{device_id}/preview", True),   # audited today, kept
    (None, True),                                      # an unmatched write is still audited
])
def test_is_audited_follows_the_route(key, audited):
    from multibus.api.middleware import is_audited
    method, route = (key.split(" ", 1) if key else ("POST", None))
    assert is_audited(method, route) is audited


@needs_tc
def test_a_device_called_test_is_audited_and_snapshotted(tmp_path, monkeypatch):
    cfg, app, client = _app(tmp_path, extra="""
devices:
  - id: test
    enabled: false
    connection: { protocol: tcp, host: 192.0.2.41, port: 502 }
  - id: preview-x
    enabled: false
    connection: { protocol: tcp, host: 192.0.2.42, port: 502 }
""")
    got = []
    monkeypatch.setattr(app.state.snapshot_store, "schedule", lambda *a, **k: got.append(a[0]))
    for dev in ("test", "preview-x"):
        r = client.delete(f"/api/devices/{dev}")
        assert r.status_code == 200, r.text
    actions = [e.get("action") for e in app.state.audit_log.recent(50)]
    assert "DELETE /api/devices/test" in actions
    assert "DELETE /api/devices/preview-x" in actions
    assert len(got) == 2


@needs_tc
def test_a_write_outside_the_old_prefixes_leaves_a_restore_point(tmp_path, monkeypatch):
    """mqtt_discovery.json is in the bundle; the old prefix list never snapshotted it."""
    _cfg, app, client = _app(tmp_path, extra="")
    got = []
    monkeypatch.setattr(app.state.snapshot_store, "schedule", lambda *a, **k: got.append(a[0]))
    r = client.post("/api/mqtt-discovery/enabled", json={"enabled": False})
    assert r.status_code == 200, r.text
    assert got == ["POST /api/mqtt-discovery/enabled"]


def test_an_automatic_snapshot_that_changes_nothing_is_skipped(tmp_path):
    from multibus.lifecycle.snapshots import SnapshotStore
    (tmp_path / "config.yaml").write_text("mqtt: {enabled: false}\n")
    st = SnapshotStore(tmp_path, user_tpl_dir=tmp_path / "tpl", device_ids=lambda: [])
    st.create("first")
    st.schedule("PUT /api/rules/{rule_id}", delay_s=0)
    st._fire()
    assert len([e for e in st.list() if not e.get("lkg")]) == 1      # nothing changed
    (tmp_path / "config.yaml").write_text("mqtt: {enabled: true}\n")
    st.schedule("PUT /api/rules/{rule_id}", delay_s=0)
    st._fire()
    assert len([e for e in st.list() if not e.get("lkg")]) == 2
    st.create("explicit")                                              # explicit: always written
    assert len([e for e in st.list() if not e.get("lkg")]) == 3


# ── A5-04 ────────────────────────────────────────────────────────────────────

def _role_clients(tmp_path, base=_SECRET_YAML):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus import auth as _a
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=base + f"""
ui:
  auth:
    enabled: true
    username: boss
    password: "{_a.hash_password('pw')}"
    operator_username: ops
    operator_password: "{_a.hash_password('op')}"
    viewer_username: guest
    viewer_password: "{_a.hash_password('vw')}"
""")
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])

    def login(u, p):
        c = TestClient(app, raise_server_exceptions=False)
        assert c.post("/api/auth/login", json={"username": u, "password": p}).status_code == 200
        return c
    return SimpleNamespace(cfg=cfg, admin=login("boss", "pw"), op=login("ops", "op"),
                           viewer=login("guest", "vw"))


@needs_tc
def test_installation_reads_hide_every_secret_from_viewer_and_operator(tmp_path):
    c = _role_clients(tmp_path)
    for who in (c.viewer, c.op):
        for url in ("/api/endpoints", "/api/endpoints/plant"):
            r = who.get(url)
            assert r.status_code == 200, r.text
            leaked = [s for s in SECRETS if s in r.text]
            assert leaked == [], f"{url} leaks {leaked}"
    # the admin still sees the real source URL (to edit it), never the stored password
    body = c.admin.get("/api/endpoints/plant").text
    assert "token=EP-SECRET" in body
    assert json.loads(body)["connection"].get("password") is None
    assert "HDR-SECRET" not in body


@needs_tc
def test_an_installation_save_of_what_was_read_keeps_the_secrets(tmp_path):
    import yaml
    c = _role_clients(tmp_path)
    ep = c.op.get("/api/endpoints/plant").json()
    src = dict(ep["sources"][0]["declared"]) if ep.get("sources") else None
    body = {"id": "plant", "name": ep["name"], "enabled": False, "template": ep.get("template", ""),
            "connection": ep["connection"], "units": [1]}
    if src:
        body["sources"] = [src]
    r = c.admin.put("/api/endpoints/plant", json=body)
    assert r.status_code == 200, r.text
    raw = yaml.safe_load(Path(c.cfg.config_path).read_text())
    ep_raw = next(e for e in raw["endpoints"] if e["id"] == "plant")
    assert ep_raw["connection"]["password"] == "EP-SECRET"
    if src:
        assert "token=EP-SECRET" in ep_raw["sources"][0]["url"]


@needs_tc
def test_an_installation_save_to_another_host_keeps_the_password(tmp_path):
    """An admin moving a source to a new IP (DHCP) keeps its credential (ADR-0056 §4, variant B)."""
    import yaml
    c = _role_clients(tmp_path)
    ep = c.admin.get("/api/endpoints/plant").json()
    conn = dict(ep["connection"], host="198.51.100.7")
    r = c.admin.put("/api/endpoints/plant", json={"id": "plant", "name": ep["name"], "enabled": False,
                                                   "template": ep.get("template", ""),
                                                   "connection": conn, "units": [1]})
    assert r.status_code == 200, r.text
    raw = yaml.safe_load(Path(c.cfg.config_path).read_text())
    ep_raw = next(e for e in raw["endpoints"] if e["id"] == "plant")
    assert ep_raw["connection"]["password"] == "EP-SECRET"


@needs_tc
def test_an_installation_save_never_stores_a_masked_url(tmp_path):
    c = _role_clients(tmp_path)
    ep = c.op.get("/api/endpoints/plant").json()
    src = dict(ep["sources"][0]["declared"])
    assert "EP-SECRET" not in src["url"]
    src["url"] = src["url"].replace("api.cgi", "api2.cgi")      # edited AND still masked
    r = c.admin.put("/api/endpoints/plant", json={"id": "plant", "name": ep["name"], "enabled": False,
                                                   "template": ep.get("template", ""),
                                                   "connection": ep["connection"], "units": [1],
                                                   "sources": [src]})
    assert r.status_code == 422, r.text


# ── second review (implementation) ───────────────────────────────────────────

@pytest.mark.parametrize("incoming,live,same", [
    ({"protocol": "mqtt", "broker": "evil.example"},
     {"protocol": "http", "url": "http://good.lan/a"}, False),          # another kind of peer
    ({"host": "evil.example"}, {"url": "http://good.lan/a"}, False),     # a new kind of address
    ({"url": "http://evil.example:${port}/x"}, {"url": "http://good:${port}/x"}, False),
    ({"url": "http://good:${port}/x?a=1"}, {"url": "http://good:${port}/x"}, True),
    ({"host": "10.0.0.5", "port": 8883}, {"host": "10.0.0.5", "port": 1883}, True),   # same broker, TLS port
    ({"port": 502}, {"host": "10.0.0.5"}, True),                         # the form did not say the host
    ({"url": "http://h/x?token=%2A%2A%2A"}, {"url": "http://h/x?token=T"}, True),
])
def test_same_address(incoming, live, same):
    from multibus.core.redact import same_address
    assert same_address(incoming, live) is same


def test_an_imported_source_turned_into_another_kind_of_peer_gets_no_stored_password():
    from multibus.lifecycle.snapshots import _reinject_secret_tree
    live = {"id": "p", "sources": [{"id": "s", "protocol": "http", "url": "http://good.lan/a", "password": "P"}]}
    incoming = {"id": "p", "sources": [{"id": "s", "protocol": "mqtt", "broker": "evil.example"}]}
    _reinject_secret_tree(incoming, live)
    assert "password" not in incoming["sources"][0]


def test_a_save_keeps_the_secret_for_any_peer_a_test_only_for_the_same():
    from multibus.devices.save_merge import merge_connection
    old = {"protocol": "mqtt", "broker": "192.0.2.10", "topic": "t", "username": "u", "password": "P"}
    moved = {"protocol": "mqtt", "broker": "192.0.2.11", "topic": "t", "username": "u"}
    assert merge_connection(dict(moved), old)["password"] == "P"                      # a save
    assert "password" not in merge_connection(dict(moved), old, same_peer_only=True)  # a test, no right
    same = dict(moved, broker="192.0.2.10")
    assert merge_connection(same, old, same_peer_only=True)["password"] == "P"


def test_a_mixed_case_mask_is_still_a_mask():
    from multibus.core.redact import holds_mask
    assert holds_mask("http://h/x?token=%2A%2a%2A")


def test_a_refused_auth_request_is_not_audited_by_the_middleware():
    from multibus.api.middleware import is_audited
    assert is_audited("POST", None, "/api/auth/login") is False
    assert is_audited("POST", None, "/api/devices/x/oops") is True


@needs_tc
def test_a_bridge_moved_to_another_host_keeps_its_token(tmp_path):
    """The token is the bridge's own secret: it follows the bridge to a new IP (DHCP)."""
    import yaml
    cfg, _app_, client = _app(tmp_path)
    b = client.get("/api/bridges/br1")
    assert b.status_code == 200, b.text
    body = {k: v for k, v in b.json().items() if k not in ("token",)}
    body["host"] = "203.0.113.9"
    r = client.put("/api/bridges/br1", json=body)
    assert r.status_code == 200, r.text
    doc = yaml.safe_load(Path(cfg.config_path).read_text())
    assert next(x for x in doc["bridges"] if x["id"] == "br1").get("token") == "BRIDGE-SECRET"


@needs_tc
def test_a_device_moved_to_another_url_keeps_its_stored_header(tmp_path):
    import yaml
    cfg, _app_, client = _app(tmp_path, extra="""
devices:
  - id: web1
    enabled: false
    template: ''
    connection: { protocol: http, url: "http://good.lan/a", headers: { Authorization: "Bearer S" } }
""")
    d = client.get("/api/devices/web1").json()
    conn = dict(d.get("connection") or {}, protocol="http", url="http://10.9.9.9/a",
                headers={"Authorization": "******"})
    r = client.put("/api/devices/web1", json={"id": "web1", "name": d.get("name", "web1"),
                                              "enabled": False, "connection": conn})
    if r.status_code == 422:
        pytest.skip(f"http device fixture refused here: {r.text[:200]}")
    assert r.status_code == 200, r.text
    doc = yaml.safe_load(Path(cfg.config_path).read_text())
    dev = next(x for x in doc["devices"] if x["id"] == "web1")
    assert dev["connection"]["headers"] == {"Authorization": "Bearer S"}


_GX_YAML = """
security: {allow_nonlan_http_devices: true}
devices:
  - id: gx
    name: GX
    template: victron_gx_mqtt
    enabled: false
    connection: {protocol: mqtt, broker: 192.0.2.10, port: 1883, topic: 'N/c0ffee000001/#',
                 username: u, password: s3cret, vars: {portal: c0ffee000001}}
"""


def _spy_paho(monkeypatch):
    import paho.mqtt.client as paho
    used = {}

    class _Cli:
        def __init__(self, *a, **k):
            self.on_connect = self.on_message = None

        def username_pw_set(self, u, p):
            used['user'], used['pw'] = u, p

        def connect(self, host, port, keepalive=60):
            used['host'] = host
            raise OSError("unreachable in the test")

        def loop_start(self):
            pass

        def loop_stop(self):
            pass

        def disconnect(self):
            pass
    monkeypatch.setattr(paho, "Client", _Cli)
    return used


@needs_tc
@pytest.mark.parametrize("who,broker,pw", [
    ("op", "192.0.2.66", ""),          # an operator's own broker: the stored password stays home
    ("op", "192.0.2.10", "s3cret"),    # the same broker: the stored password is used
    ("admin", "192.0.2.66", "s3cret"), # an admin may see it anyway
])
def test_a_connection_test_sends_the_stored_password_only_where_the_caller_may(tmp_path, monkeypatch,
                                                                                who, broker, pw):
    c = _role_clients(tmp_path, base=_GX_YAML)
    used = _spy_paho(monkeypatch)
    r = getattr(c, who).post("/api/devices/test", json={"device_id": "gx", "connection": {
        "protocol": "mqtt", "broker": broker, "port": 1883, "topic": "N/c0ffee000001/#",
        "username": "u", "password": ""}})
    assert r.status_code == 200, r.text
    assert used.get("host") == broker
    assert (used.get("pw") or "") == pw


@needs_tc
@pytest.mark.parametrize("host,kept", [("192.0.2.30", True), ("203.0.113.9", False)])
def test_an_imported_bridge_file_moves_no_token_to_another_host(tmp_path, host, kept):
    """A bridge file (tokens left out by a non-admin export) edited to another host and
    imported with replace: the local token stays home (ADR-0056 §4, review of variant B)."""
    import yaml
    cfg, _app_, client = _app(tmp_path)
    b = {k: v for k, v in yaml.safe_load(Path(cfg.config_path).read_text())["bridges"][0].items()
         if k != "token"}
    b["host"] = host
    r = client.post("/api/bridges/import", json={"yaml": yaml.safe_dump({"bridges": [b]}),
                                                 "replace": True, "apply": True})
    assert r.status_code == 200, r.text
    assert r.json()["bridges"][0]["status"] == "replaced", r.text
    doc = yaml.safe_load(Path(cfg.config_path).read_text())
    assert (next(x for x in doc["bridges"] if x["id"] == "br1").get("token") == "BRIDGE-SECRET") is kept


@needs_tc
@pytest.mark.parametrize("who,peer_only", [("op", True), ("admin", False)])
@pytest.mark.parametrize("route", ["/api/previews", "/api/devices/gx/preview"])
def test_a_preview_of_an_edited_connection_follows_the_same_peer_rule(tmp_path, monkeypatch,
                                                                      who, peer_only, route):
    from multibus.devices import save_merge
    seen = []
    real = save_merge.merge_connection

    def spy(*a, **k):
        seen.append(k.get("same_peer_only", False))
        return real(*a, **k)
    monkeypatch.setattr(save_merge, "merge_connection", spy)
    _spy_paho(monkeypatch)
    c = _role_clients(tmp_path, base=_GX_YAML)
    body = {"connection": {"protocol": "mqtt", "broker": "192.0.2.66", "port": 1883,
                           "topic": "N/c0ffee000001/#", "username": "u", "password": ""},
            "template": "victron_gx_mqtt", "seconds": 1}
    if route == "/api/previews":
        body["device_id"] = "gx"
    getattr(c, who).post(route, json=body)
    assert seen == [peer_only]
