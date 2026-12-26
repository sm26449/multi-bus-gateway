# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Security lot A5, part 2 (ADR-0057, full audit 2026-11-30).

A5-05  the `ha` role is said to be admin-equivalent wherever it is described; the HA bundle route
       has the import route's expanded-size guard.
A5-06  a service token not used for 30 days is said (not only one never used).
A5-07  machine traffic (commands, companion alerts) has its own audit stream: people's entries
       are not rotated out by it.
A5-08  a bundle apply (import, restore, partner configuration) is serialized with saves.
"""
import base64
import io
import json
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import pytest
import yaml

from tests.devices.test_devices_api import needs_tc

ROOT = Path(__file__).resolve().parents[2]


# ── A5-05 ────────────────────────────────────────────────────────────────────

def test_the_ha_role_is_described_as_admin_equivalent_everywhere():
    en = json.loads((ROOT / "ui/languages/en.json").read_text())
    ro = json.loads((ROOT / "ui/languages/ro.json").read_text())
    assert "admin-equivalent" in (ROOT / "multibus/service_tokens.py").read_text()
    assert "admin-equivalent" in (ROOT / "docs/API.md").read_text()
    assert "admin-equivalent" in en["tokens.roleHa"]
    assert "echivalent cu admin" in ro["tokens.roleHa"]
    assert "admin-equivalent" in (ROOT / "ui/templates/index.html").read_text()
    api = (ROOT / "docs/API.md").read_text()
    for route in ("/api/state/config", "/api/state/mirror", "/api/alerts/fire"):
        assert any(route in line and "`ha`" in line for line in api.splitlines() if line.startswith("|")), route


def _bomb(n_bytes: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("config.yaml", "devices: []\n")
        z.writestr("device_templates/big.json", b"\0" * n_bytes)
    return buf.getvalue()


@needs_tc
def test_a_partner_bundle_that_expands_past_the_limit_is_refused_before_any_write(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from multibus.routes import role_routes
    from tests.security.test_operator_role import _build_clients
    monkeypatch.setattr(role_routes.threading, "Timer",
                        lambda s, fn: type("T", (), {"start": lambda self: None})())
    b = _build_clients(tmp_path)
    tok = {"Authorization": "Bearer " + b.admin.post(
        "/api/auth/service-tokens", json={"name": "mbg-ha", "role": "ha"}).json()["token"]}
    sb = TestClient(b.app, raise_server_exceptions=False)
    sb.put("/api/role", json={"role": "standby", "epoch": 1}, headers=tok)
    before = (tmp_path / "config.yaml").read_bytes()
    r = sb.post("/api/state/config", headers=tok,
                json={"bundle": base64.b64encode(_bomb(51 * 1024 * 1024)).decode(), "from": "A"})
    assert r.status_code == 413, r.text
    assert (tmp_path / "config.yaml").read_bytes() == before
    assert not (tmp_path / "config_mirror.json").exists()


# ── A5-06 ────────────────────────────────────────────────────────────────────

@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_security_model_says_tokens_unused_for_30_days():
    r = subprocess.run(["node", str(ROOT / "tools/e2e/security_model_test.mjs")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "a token last used over 30 days ago warns" in r.stdout


# ── A5-07 ────────────────────────────────────────────────────────────────────

def test_machine_traffic_does_not_rotate_people_out_of_the_audit(tmp_path):
    from multibus.core.audit import AuditLog
    log = AuditLog(str(tmp_path / "audit.jsonl"), rotate_bytes=4096, keep=2)
    log.append(user="stefan", ip="10.0.0.2", action="PUT /api/rules/hp-return-room", target="hp-return-room")
    for i in range(2000):
        log.append(user="token:ems", ip="10.0.0.9", action="command", target=f"gx setpoint {i}",
                   detail={"value": i})
        log.append(user="token:mbg-ha", ip="10.0.0.8", action="POST /api/alerts/fire", target="")
    people = [e for e in log.recent(limit=10_000) if e["user"] == "stefan"]
    assert people and people[0]["action"] == "PUT /api/rules/hp-return-room"
    assert (tmp_path / "audit-machine.jsonl").exists()
    assert "command" not in (tmp_path / "audit.jsonl").read_text()


def test_the_audit_reads_both_streams_newest_first(tmp_path):
    from multibus.core.audit import AuditLog
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.append(user="a", ip="-", action="PUT /api/settings")
    time.sleep(0.01)
    log.append(user="b", ip="-", action="command", target="gx x")
    time.sleep(0.01)
    log.append(user="c", ip="-", action="POST /api/devices")
    got = log.recent(limit=10)
    assert [e["user"] for e in got] == ["c", "b", "a"]
    assert [e["user"] for e in log.recent(limit=10, user="b")] == ["b"]
    assert [e["user"] for e in log.recent(limit=10, q="settings")] == ["a"]


def test_writes_and_command_routes_are_machine_traffic(tmp_path):
    from multibus.core.audit import AuditLog, is_machine
    assert is_machine("modbus write") and is_machine("command")
    assert is_machine("POST /api/devices/gx/commands/set_power")
    assert is_machine("POST /api/devices/gx/write") and is_machine("POST /api/alerts/fire")
    assert is_machine("POST /api/endpoints/plant/groups/inv/actions/power_limit")
    assert not is_machine("PUT /api/devices/gx") and not is_machine("login")
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.append(user="a", ip="-", action="PUT /api/devices/gx")
    log.append(user="b", ip="-", action="modbus write", target="gx holding@1")
    assert [e["user"] for e in log.recent(10, stream="people")] == ["a"]
    assert [e["user"] for e in log.recent(10, stream="machine")] == ["b"]
    assert {e["user"] for e in log.recent(10, stream="all")} == {"a", "b"}
    log.append(user="x", ip="-", action="POST /api/devices/gx/write", status="denied (403)")
    assert log.recent(1, stream="people")[0]["user"] == "x"        # probing is people's business
    with open(tmp_path / "audit.jsonl", "a") as f:
        f.write('[1, 2]\n{"ts": "x"}\n')
    assert log.recent(10, stream="all")                              # a damaged line is skipped


@needs_tc
def test_the_audit_page_shows_people_by_default(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path, extra_yaml="")
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    app.state.audit_log.append(user="ems", ip="-", action="command", target="gx x")
    app.state.audit_log.append(user="stefan", ip="-", action="PUT /api/settings")
    c = TestClient(app, raise_server_exceptions=False)
    users = [e["user"] for e in c.get("/api/audit").json()["entries"]]
    assert "stefan" in users and "ems" not in users
    users = [e["user"] for e in c.get("/api/audit?stream=all").json()["entries"]]
    assert "stefan" in users and "ems" in users
    assert "ems" not in c.get("/api/audit/export.csv").text
    assert "ems" in c.get("/api/audit/export.csv?stream=all").text


def test_both_audit_streams_are_private(tmp_path):
    import os
    import stat
    from multibus.core.audit import AuditLog
    log = AuditLog(str(tmp_path / "audit.jsonl"))
    log.append(user="b", ip="-", action="command", target="gx x")
    assert stat.S_IMODE(os.stat(tmp_path / "audit-machine.jsonl").st_mode) == 0o600


# ── A5-08 ────────────────────────────────────────────────────────────────────

def _cfg(tmp_path):
    from tests.devices.test_devices import write_config
    return write_config(tmp_path, extra_yaml="")


def _save_in_thread(cfg, fn=None):
    out = {}

    def run():
        try:
            (fn or cfg.save_yaml_config)()
            out["ok"] = True
        except Exception as e:  # noqa: BLE001
            out["e"] = e
    t = threading.Thread(target=run)
    t0 = time.monotonic()
    t.start()
    t.join(5)
    out["s"] = time.monotonic() - t0
    return out


def test_a_save_from_another_thread_during_an_apply_fails_at_once(tmp_path):
    from multibus.core.config import ConfigSaveBlocked
    cfg = _cfg(tmp_path)
    with cfg.applying():
        out = _save_in_thread(cfg)
        assert isinstance(out.get("e"), ConfigSaveBlocked) and out["s"] < 1.0
        out = _save_in_thread(cfg, lambda: cfg.save_device_registers(cfg.devices[0].id, []))
        assert isinstance(out.get("e"), ConfigSaveBlocked)
        cfg.save_yaml_config()                    # the apply's own thread saves
    assert _save_in_thread(cfg).get("ok")         # and after it, everyone again


def test_a_partner_configuration_blocks_saves_until_the_restart(tmp_path):
    from multibus.core.config import ConfigSaveBlocked
    cfg = _cfg(tmp_path)
    cfg.block_saves("the partner's configuration is being installed")
    assert isinstance(_save_in_thread(cfg).get("e"), ConfigSaveBlocked)
    with pytest.raises(ConfigSaveBlocked):
        cfg.save_yaml_config()


def test_apply_bundle_blocks_other_savers_from_snapshot_to_reload(tmp_path):
    from multibus.core.config import ConfigSaveBlocked
    from multibus.lifecycle.snapshots import SnapshotStore, apply_bundle
    cfg = _cfg(tmp_path)
    store = SnapshotStore(tmp_path, tmp_path / "tpl")
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        z.writestr("config.yaml", (tmp_path / "config.yaml").read_text())
    seen = {}

    def reload_from_disk(apply, restore_identity=False):
        seen["other"] = _save_in_thread(cfg).get("e")
        cfg.save_yaml_config()                    # the reload's own save-back
        return False
    with zipfile.ZipFile(io.BytesIO(bundle.getvalue())) as zf:
        apply_bundle(zf, cfg_dir=tmp_path, user_tpl_dir=tmp_path / "tpl",
                     registers_path_for=cfg.device_registers_path, replace_config=True,
                     allow_nonlan=False, snapshot_store=store, pre_label="pre-restore", user="t",
                     reload_from_disk=reload_from_disk, apply=True, restore_identity=False,
                     guard=cfg.applying)
    assert isinstance(seen["other"], ConfigSaveBlocked)
    assert _save_in_thread(cfg).get("ok")


def test_a_rollback_never_crosses_a_reload(tmp_path):
    from multibus.core.config import ConfigSaveBlocked
    cfg = _cfg(tmp_path)
    reloaded = [dict(d) for d in cfg._raw_devices] + [{"id": "from-the-restore", "enabled": False,
                                                        "connection": {"protocol": "tcp", "host": "192.0.2.9"}}]

    def save_during_a_reload():
        cfg._raw_devices = [dict(d) for d in reloaded]     # what load() published meanwhile
        cfg._generation += 1
        raise ConfigSaveBlocked("a restore or import is running")
    cfg.save_yaml_config = save_during_a_reload
    with pytest.raises(ConfigSaveBlocked):
        cfg.upsert_raw_device({"id": "mine", "enabled": False,
                               "connection": {"protocol": "tcp", "host": "192.0.2.8"}})
    assert [d["id"] for d in cfg._raw_devices] == [d["id"] for d in reloaded]


def test_the_bundle_writer_stages_beside_a_save_not_on_its_tmp(tmp_path, monkeypatch):
    import os
    from multibus.lifecycle import snapshots
    seen = []
    real = os.replace
    monkeypatch.setattr(snapshots.os, "replace", lambda a, b: (seen.append(str(a)), real(a, b))[1])
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        z.writestr("config.yaml", "devices: []\n")
    with zipfile.ZipFile(io.BytesIO(bundle.getvalue())) as zf:
        snapshots.write_bundle_files(zf, cfg_dir=tmp_path, user_tpl_dir=tmp_path / "tpl",
                                     registers_path_for=lambda d: tmp_path / d / "r.json",
                                     replace_config=True)
    # (the journal of the swap is the only other file it moves into place)
    assert seen and all(s.endswith((".bundle-tmp", ".restore-journal.tmp")) for s in seen)
    assert yaml.safe_load((tmp_path / "config.yaml").read_text()) == {"devices": []}


# ── second review (implementation) ───────────────────────────────────────────

def _hold_apply(cfg):
    """Another thread runs an apply until the returned event is set."""
    entered, release = threading.Event(), threading.Event()

    def run():
        with cfg.applying():
            entered.set()
            release.wait(10)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert entered.wait(5)
    return release, t


def test_an_apply_waits_for_a_write_already_under_way(tmp_path):
    cfg = _cfg(tmp_path)
    started = threading.Event()

    def apply():
        with cfg.applying():
            started.set()
    with cfg._file_lock:                          # a save in the middle of its write
        t = threading.Thread(target=apply, daemon=True)
        t.start()
        assert not started.wait(0.3)              # the apply does not begin under it
    assert started.wait(5)
    t.join(5)


@needs_tc
def test_a_settings_save_during_an_apply_is_a_409_and_changes_nothing(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path, extra_yaml="")
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    c = TestClient(app, raise_server_exceptions=False)
    body = {"broker": "192.0.2.77", "port": 1883}
    before = cfg.mqtt.broker
    release, t = _hold_apply(cfg)
    try:
        r = c.post("/api/config/mqtt", json=body)
    finally:
        release.set()
        t.join(5)
    assert r.status_code == 409, r.text
    assert cfg.mqtt.broker == before
