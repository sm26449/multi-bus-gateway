# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Codex lot L06: a template refresh and a template save lose nothing."""
import json
import os
import threading
from types import SimpleNamespace

import pytest

from multibus.catalog import device_template as dt
from multibus.catalog.template_refresh import plan_file, refresh_file


def _row(name, address=1, **kw):
    base = dict(name=name, address=address, label="", unit="V", description="", category="",
                enum=None, bits=None, mask=None, shift=None, nan=None, scale=1, offset=0,
                aggregates=None, register_type="holding")
    return SimpleNamespace(**{**base, **kw})


def _tpl(*rows):
    return SimpleNamespace(registers=list(rows), calculated=[], version="1")


def _file(tmp_path, *rows):
    p = tmp_path / "selected_registers.json"
    p.write_text(json.dumps({"registers": list(rows)}))
    return p


def test_a_selection_saved_while_a_refresh_waits_is_kept(tmp_path):
    p = _file(tmp_path, {"name": "u", "address": 1, "label": "old"})
    lock = threading.Lock()
    lock.acquire()                                  # a selection save is under way
    t = threading.Thread(target=refresh_file, args=(p, _tpl(_row("u", label="new")), lock))
    t.start()
    t.join(0.3)
    p.write_text(json.dumps({"registers": [{"name": "u", "address": 1, "label": "old", "valid_max": 10}]}))
    lock.release()
    t.join(5)
    row = json.loads(p.read_text())["registers"][0]
    assert row["label"] == "new" and row["valid_max"] == 10


def test_a_refresh_is_refused_while_a_bundle_is_applied(tmp_path):
    p = _file(tmp_path, {"name": "u", "address": 1, "label": "old"})

    def guard():
        raise RuntimeError("busy")
    with pytest.raises(RuntimeError):
        refresh_file(p, _tpl(_row("u", label="new")), threading.Lock(), guard=guard)
    assert json.loads(p.read_text())["registers"][0]["label"] == "old"


def test_a_name_used_twice_is_told_apart_by_its_address(tmp_path):
    tpl = _tpl(_row("T", 6108, label="THD"), _row("T", 6158, label="harmonics"))
    p = _file(tmp_path, {"name": "T", "address": 6108, "label": "x"})
    assert [c["after"] for c in plan_file(p, tpl)["changes"] if c["key"] == "label"] == ["THD"]
    refresh_file(p, tpl)
    assert json.loads(p.read_text())["registers"][0]["label"] == "THD"


def test_a_name_used_twice_and_no_such_address_is_left_alone(tmp_path):
    tpl = _tpl(_row("T", 6108, label="THD"), _row("T", 6158, label="harmonics"))
    p = _file(tmp_path, {"name": "T", "address": 7000, "label": "mine"})
    assert plan_file(p, tpl)["changes"] == []
    assert refresh_file(p, tpl)["registers"] == 0


def test_the_janitza_map_keeps_the_meaning_of_an_address(tmp_path):
    tpl = dt.load_template(str(dt.BUILTIN_DIR / "janitza_umg512_pro.json"), builtin=True)
    want = next(r for r in tpl.registers if r.address == 6108)
    p = _file(tmp_path, {"name": want.name, "address": 6108, "label": "x", "description": "x"})
    refresh_file(p, tpl)
    assert json.loads(p.read_text())["registers"][0]["description"] == want.description


# ── how a value is read: told, and changed only when asked ─────────────────────

def test_a_scale_corrected_in_the_template_is_told_and_left_alone(tmp_path):
    tpl = _tpl(_row("u", unit="V", scale=10, data_type="uint16"))
    p = _file(tmp_path, {"name": "u", "address": 1, "unit": "mV", "scale": 100, "data_type": "u16"})
    plan = plan_file(p, tpl)
    assert plan["changes"] == []                                   # nothing to apply by itself
    assert [(c["key"], c["before"], c["after"]) for c in plan["reading"]] == [("scale", 100, 10), ("unit", "mV", "V")]
    refresh_file(p, tpl)
    assert json.loads(p.read_text())["registers"][0]["scale"] == 100
    assert refresh_file(p, tpl, read=["u"])["registers"] == 1
    row = json.loads(p.read_text())["registers"][0]
    assert (row["scale"], row["unit"]) == (10, "V") and plan_file(p, tpl)["reading"] == []


def test_only_the_field_asked_for_is_read_the_new_way(tmp_path):
    tpl = _tpl(_row("a", 1, offset=5), _row("b", 2, offset=5))
    p = _file(tmp_path, {"name": "a", "address": 1, "unit": "V"}, {"name": "b", "address": 2, "unit": "V"})
    refresh_file(p, tpl, read=["b"])
    assert [r.get("offset") for r in json.loads(p.read_text())["registers"]] == [None, 5]


def test_an_address_taken_by_another_field_is_refused_and_nothing_is_written(tmp_path):
    tpl = _tpl(_row("a", 7))
    p = _file(tmp_path, {"name": "a", "address": 1, "unit": "V"}, {"name": "mine", "address": 7})
    was = p.read_text()
    with pytest.raises(ValueError):
        refresh_file(p, tpl, read=["a"])
    assert p.read_text() == was


def test_a_value_read_by_topic_has_no_address_to_correct(tmp_path):
    tpl = _tpl(_row("soc", 3, topic="~/soc", json_path="value"))
    p = _file(tmp_path, {"name": "soc", "address": 9, "unit": "V", "topic": "~/soc", "json_path": "value"})
    assert plan_file(p, tpl)["reading"] == []


@pytest.mark.parametrize("mode", [0o600, 0o640])
def test_a_refresh_and_a_save_keep_the_mode_of_the_file(tmp_path, mode):
    from multibus.core.config.util import open_like
    p = _file(tmp_path, {"name": "u", "address": 1, "label": "old"})
    os.chmod(p, mode)
    refresh_file(p, _tpl(_row("u", label="new")))
    assert p.stat().st_mode & 0o777 == mode
    tmp = tmp_path / "x.tmp"
    tmp.write_text("left by a crash")
    os.chmod(tmp, 0o600)
    with open_like(tmp, p) as f:
        f.write("{}")
    assert tmp.stat().st_mode & 0o777 == mode and tmp.read_text() == "{}"


def _user_tpl(name):
    return {"device_template": {"id": "synthetic", "name": name, "vendor": "v", "model": "m",
                                "version": "1.0", "protocol": {"type": "modbus_tcp"},
                                "registers": [{"address": 1, "name": "u", "label": "u",
                                               "data_type": "uint16"}]}}


def _registry(tmp_path):
    (tmp_path / "b").mkdir(exist_ok=True)
    return dt.TemplateRegistry(builtin_dir=tmp_path / "b", user_dir=tmp_path / "u")


def test_a_failed_save_leaves_the_template_that_worked(tmp_path, monkeypatch):
    (tmp_path / "u").mkdir()
    (tmp_path / "u" / "old-name.json").write_text(json.dumps(_user_tpl("before")))
    reg = _registry(tmp_path)
    assert reg.get("synthetic").name == "before"
    real = os.replace

    def fail(a, b):
        raise OSError("disk full")
    monkeypatch.setattr(dt.os, "replace", fail)
    with pytest.raises(OSError):
        reg.save_user(_user_tpl("after"))
    monkeypatch.setattr(dt.os, "replace", real)
    assert _registry(tmp_path).get("synthetic").name == "before"
    reg.save_user(_user_tpl("after"))
    assert [f.name for f in (tmp_path / "u").iterdir() if f.suffix == ".json"] == ["synthetic.json"]


def test_a_save_stopped_before_the_cleanup_still_wins(tmp_path):
    (tmp_path / "u").mkdir()
    (tmp_path / "u" / "a-copy.json").write_text(json.dumps(_user_tpl("before")))
    (tmp_path / "u" / "synthetic.json").write_text(json.dumps(_user_tpl("after")))
    (tmp_path / "u" / "z-copy.json").write_text(json.dumps(_user_tpl("before")))
    reg = _registry(tmp_path)
    assert reg.get("synthetic").name == "after"
    assert set(reg.load_errors) == {"a-copy.json", "z-copy.json"}


def test_the_primary_selection_saves_and_keeps_its_mode(tmp_path):
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    cfg.registers_path.write_text('{"version": "1.0", "registers": [], "poll_groups": {}}')
    os.chmod(cfg.registers_path, 0o600)
    cfg.save_selected_registers([])
    assert cfg.registers_path.stat().st_mode & 0o777 == 0o600
