# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Codex lot L07: a restore point is not lost and holds every selection (ADR-0065)."""
import io
import json
import time
import zipfile

import pytest

from multibus.lifecycle import snapshots as sn
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import needs_tc


def _store(cfg, ids=("meter",)):
    cfg.mkdir(parents=True, exist_ok=True)
    if not (cfg / "config.yaml").exists():
        (cfg / "config.yaml").write_text("a: 1\n")
    return sn.SnapshotStore(cfg, cfg / "device_templates", device_ids=lambda: list(ids))


def _put(cfg, rel, text):
    p = cfg / "devices" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def _restore(data, cfg):
    cfg.mkdir()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return sn.write_bundle_files(
            z, cfg_dir=cfg, user_tpl_dir=cfg / "device_templates", replace_config=True,
            registers_path_for=lambda d: cfg / "devices" / d / "selected_registers.json")


def test_two_boots_in_the_same_second_keep_both_restore_points(tmp_path, monkeypatch):
    monkeypatch.setattr(sn.time, "time", lambda: 1_800_000_000.0)
    cfg = tmp_path / "c"
    a = _store(cfg).create("one")
    (cfg / "config.yaml").write_text("a: 2\n")
    second = _store(cfg)
    b = second.create("two")
    assert a["id"] != b["id"] and len(second.list()) == 2
    with zipfile.ZipFile(second.get_path(a["id"])) as z:
        assert z.read("config.yaml") == b"a: 1\n"


def test_every_source_selection_travels_and_none_overwrites_another(tmp_path):
    cfg = tmp_path / "c"
    st = _store(cfg)
    for rel, text in (("meter/selected_registers.json", "D"),
                      ("meter/sources/fast/selected_registers.json", "F"),
                      ("meter/sources/slow/selected_registers.json", "S")):
        _put(cfg, rel, text)
    out = tmp_path / "new"
    summary = _restore(st.build_bundle_bytes(), out)
    assert summary["source_registers"] == 2 and summary["device_registers"] == 1
    base = out / "devices" / "meter"
    assert (base / "selected_registers.json").read_text() == "D"
    assert (base / "sources/fast/selected_registers.json").read_text() == "F"
    assert (base / "sources/slow/selected_registers.json").read_text() == "S"


def test_a_version_before_this_one_does_not_take_a_source_for_the_device(tmp_path):
    """It writes every devices/…selected_registers.json over the device's file."""
    cfg = tmp_path / "c"
    st = _store(cfg)
    _put(cfg, "meter/sources/fast/selected_registers.json", "F")
    names = zipfile.ZipFile(io.BytesIO(st.build_bundle_bytes())).namelist()
    assert "source_registers/meter/fast.json" in names
    assert not [n for n in names if n.startswith("devices/")]


def test_an_archive_packed_by_hand_is_understood(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("devices/meter/sources/fast/selected_registers.json", "F")
    _restore(buf.getvalue(), tmp_path / "n")
    assert (tmp_path / "n/devices/meter/sources/fast/selected_registers.json").read_text() == "F"
    assert not (tmp_path / "n/devices/meter/selected_registers.json").exists()


@pytest.mark.parametrize("name", ["source_registers/a b/x.json", "source_registers/m/.hid.json"])
def test_a_bad_id_refuses_the_whole_bundle(tmp_path, name):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("config.yaml", "a: 9\n")
        z.writestr(name, "x")
    with pytest.raises(ValueError, match="unsafe path"):
        _restore(buf.getvalue(), tmp_path / "n")
    assert list((tmp_path / "n").iterdir()) == []
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
        assert "unsafe path" in sn.validate_bundle(z)[0]


def test_a_deleted_device_keeps_its_selections_in_the_snapshot(tmp_path):
    cfg = tmp_path / "c"
    st = _store(cfg, ids=())
    _put(cfg, "gone/device.json", "{}")
    _put(cfg, "gone/selected_registers.json", "R")
    _put(cfg, "gone/sources/fast/selected_registers.json", "F")
    _put(cfg, "unit-of-a-deleted-installation/selected_registers.json", "U")
    _put(cfg, "gone (copy)/selected_registers.json", "no id: a restore would refuse the bundle")
    _put(cfg, "gone/sources/fast (copy)/selected_registers.json", "the same")
    _restore(st.build_bundle_bytes(), tmp_path / "n")
    d = tmp_path / "n/devices"
    assert (d / "gone/device.json").exists()
    assert (d / "gone/selected_registers.json").read_text() == "R"
    assert (d / "gone/sources/fast/selected_registers.json").read_text() == "F"
    assert (d / "unit-of-a-deleted-installation/selected_registers.json").read_text() == "U"
    assert not [x for x in d.rglob("*") if "copy" in x.name]


def test_the_snapshot_just_taken_is_never_the_one_pruned(tmp_path, monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(sn.time, "time", lambda: now[0])
    st = _store(tmp_path / "c")
    st.keep = 2
    st.create("a")
    st.create("b")
    now[0] -= 86400                                  # the clock was set back
    c = st.create("pre-restore")
    assert st.get_path(c["id"]) and len(st.list()) == 2


@pytest.mark.parametrize("damage", ['[{"id": "2026', "{}", None])
def test_a_damaged_index_does_not_hide_the_archives(tmp_path, damage):
    cfg = tmp_path / "c"
    st = _store(cfg)
    a = st.create("one")
    (cfg / "config.yaml").write_text("a: 2\n")
    b = st.create("two")
    st.mark_lkg()
    (st.dir / "20270101-000000-0001.zip").write_bytes(b"torn")
    idx = st.dir / "index.json"
    idx.unlink() if damage is None else idx.write_text(damage)
    st = _store(cfg)
    rows = [e for e in st.list() if not e.get("lkg")]
    assert {e["id"] for e in rows} == {a["id"], b["id"]}
    assert all(e["recovered"] and abs(e["ts"] - time.time()) < 60 for e in rows)
    assert st.get_path(a["id"]) and not st.get_path("20270101-000000-0001")
    c = st.create("three")
    assert {e["id"] for e in json.loads(idx.read_text())} == {a["id"], b["id"], c["id"]}
    assert (st.dir / "index.json.damaged").exists() == (damage is not None)


def test_the_entries_a_damaged_index_still_holds_keep_their_words(tmp_path):
    cfg = tmp_path / "c"
    st = _store(cfg)
    a = st.create("one", note="before the move")
    (st.dir / "index.json").write_text(json.dumps([a, "junk"]))
    row = next(e for e in _store(cfg).list() if e["id"] == a["id"])
    assert row["note"] == "before the move" and "recovered" not in row


@needs_tc
def test_the_download_backup_carries_the_source_selections(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path)
    did = cfg.devices[0].id
    src = cfg.source_registers_path(did, "fast")
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("F")
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    z = zipfile.ZipFile(io.BytesIO(TestClient(app).get("/api/config/export").content))
    assert z.read(f"source_registers/{did}/fast.json") == b"F"
