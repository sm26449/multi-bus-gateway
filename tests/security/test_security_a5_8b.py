# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A5-08b (ADR-0058): the stores that keep their own file beside config.yaml —
rules, sequences, virtual meters and their templates, user device templates,
passkeys, MQTT discovery, attributes — are refused while another thread
applies a bundle, like every Config save (ADR-0057)."""
import threading

import pytest

from tests.devices.test_devices_api import needs_tc
from tests.security.test_security_a5_2 import _cfg as _plain_cfg, _hold_apply, _save_in_thread


def _cfg(tmp_path):
    """A configuration whose directory is gated, as create_api registers it."""
    from multibus.core import write_gate
    cfg = _plain_cfg(tmp_path)
    write_gate.register(cfg)
    return cfg


def _blocked(out) -> bool:
    from multibus.core.config import ConfigSaveBlocked
    return isinstance(out.get("e"), ConfigSaveBlocked) and out["s"] < 1.0


def _template():
    from tests.devices.test_device_components import _tpl
    return _tpl()


def _writers(d):
    """(file the writer touches, a call that writes it) for every side store."""
    from multibus.catalog.device_template import TemplateRegistry
    from multibus.commissioning.mqtt_discovery import MqttDiscovery
    from multibus.control.rules_runtime import RuleStore
    from multibus.control.quick_actions import QuickActionStore
    from multibus.control.sequences import SequenceStore
    from multibus.core.config_store import FileStore
    from multibus.outputs.virtual_meter_manager import VirtualMeterManager
    from multibus.passkeys import PasskeyStore
    vm = VirtualMeterManager({}, config_path=str(d / "virtual_meters.yaml"),
                             templates_dir=str(d / "templates"))
    reg = TemplateRegistry(builtin_dir=d / "no-builtins", user_dir=d / "device_templates")
    vm_tpl = {"id": "m1", "name": "M1", "byte_order": "big", "port": 1700, "unit_id": 1,
              "registers": [{"addr": "0x0000", "type": "int32", "source_kind": "live",
                             "source": "p"}]}
    return {
        "rules": (d / "rules.yaml", lambda: RuleStore(d / "rules.yaml").save([])),
        "sequences": (d / "sequences.yaml", lambda: SequenceStore(d / "sequences.yaml").save([])),
        "quick actions": (d / "quick_actions.yaml", lambda: QuickActionStore(d / "quick_actions.yaml").save([])),
        "virtual meters": (d / "virtual_meters.yaml", lambda: vm._save_cfg({"instances": []})),
        "vm template": (d / "templates" / "m1.yaml", lambda: vm.save_template("m1", vm_tpl)),
        "device template": (d / "device_templates", lambda: reg.save_user(_template())),
        "passkeys": (d / "passkeys.json", lambda: PasskeyStore(str(d / "passkeys.json"))._save()),
        "discovery": (d / "mqtt_discovery.json",
                      lambda: MqttDiscovery(str(d / "mqtt_discovery.json"))._save()),
        "attributes": (d / "attributes.yaml",
                       lambda: FileStore(d / "attributes.yaml", {"schema": 1})._save({"schema": 1, "x": 1})),
    }


def _snapshot(p):
    if p.is_dir():
        return sorted(x.name for x in p.iterdir())
    return p.read_bytes() if p.exists() else None


@pytest.mark.parametrize("name", ["rules", "sequences", "quick actions", "virtual meters", "vm template",
                                  "device template", "passkeys", "discovery", "attributes"])
def test_a_side_store_is_refused_during_an_apply_and_writes_nothing(tmp_path, name):
    cfg = _cfg(tmp_path)
    path, write = _writers(cfg.config_path.parent)[name]
    before = _snapshot(path)
    with cfg.applying():
        assert _blocked(_save_in_thread(cfg, write)), name
        assert _snapshot(path) == before
    assert _save_in_thread(cfg, write).get("ok"), name       # after the apply, as before


def test_the_apply_thread_itself_writes_the_side_files(tmp_path):
    cfg = _cfg(tmp_path)
    with cfg.applying():
        for name, (_, write) in _writers(cfg.config_path.parent).items():
            write()


def test_a_store_outside_any_configuration_directory_is_not_gated(tmp_path):
    (tmp_path / "gw").mkdir()
    cfg = _cfg(tmp_path / "gw")
    other = tmp_path / "elsewhere"
    other.mkdir()
    with cfg.applying():
        for name, (_, write) in _writers(other).items():
            assert _save_in_thread(cfg, write).get("ok"), name


def test_an_apply_waits_for_a_side_write_already_under_way(tmp_path):
    from multibus.core import write_gate
    cfg = _cfg(tmp_path)
    started, inside, leave = threading.Event(), threading.Event(), threading.Event()

    def side():
        with write_gate.writing(cfg.config_path.parent / "rules.yaml"):
            inside.set()
            leave.wait(5)

    def apply():
        with cfg.applying():
            started.set()
    w = threading.Thread(target=side, daemon=True)
    w.start()
    assert inside.wait(5)
    t = threading.Thread(target=apply, daemon=True)
    t.start()
    assert not started.wait(0.3)                  # the apply does not begin under it
    leave.set()
    assert started.wait(5)
    t.join(5)
    w.join(5)


def test_a_partner_configuration_blocks_the_side_stores_too(tmp_path):
    cfg = _cfg(tmp_path)
    cfg.block_saves("the partner's configuration is being installed")
    _, write = _writers(cfg.config_path.parent)["rules"]
    assert _blocked(_save_in_thread(cfg, write))


@needs_tc
def test_a_rule_and_a_sequence_saved_during_an_apply_are_409_and_change_nothing(tmp_path):
    from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    cfg = app.state.ctx.config
    d = cfg.config_path.parent
    seq = {'id': 'boost', 'label': 'Run 30 Hz briefly',
           'steps': [{'command': {'device': 'vfd1', 'name': 'run_at', 'params': {'value': 30}}}]}
    before = {p: _snapshot(d / p) for p in ("rules.yaml", "sequences.yaml")}
    release, t = _hold_apply(cfg)
    try:
        r1 = client.post("/api/rules", json=_rule('day', 'schedule', ALWAYS, 25))
        r2 = client.post("/api/sequences", json=seq)
    finally:
        release.set()
        t.join(5)
    assert (r1.status_code, r2.status_code) == (409, 409), (r1.text, r2.text)
    assert {p: _snapshot(d / p) for p in before} == before


def test_a_new_configuration_on_the_same_directory_takes_the_gate_over(tmp_path):
    from multibus.core import write_gate
    old = _cfg(tmp_path)
    new = _cfg(tmp_path)                          # a reload builds a new Config, create_api registers it
    p = new.config_path.parent / "rules.yaml"
    old.block_saves("an old configuration")
    write_gate.check(p)                           # the old one no longer gates
    with new.applying():
        assert _blocked(_save_in_thread(new, lambda: write_gate.check(p)))


def test_a_read_before_a_restore_cannot_write_after_it(tmp_path):
    from multibus.control.rules_runtime import RuleStore
    from multibus.core import write_gate
    from multibus.core.config import ConfigSaveBlocked
    cfg = _cfg(tmp_path)
    p = cfg.config_path.parent / "rules.yaml"
    ep = write_gate.epoch(p)                    # an editor reads the file
    with cfg.applying():                          # a restore runs and ends
        pass
    with pytest.raises(ConfigSaveBlocked):
        RuleStore(p).save([], since=ep)           # its write would put the old file back
    RuleStore(p).save([], since=write_gate.epoch(p))


@needs_tc
def test_a_rule_is_disabled_in_memory_when_a_restore_refuses_its_save(tmp_path):
    """Leaving is never refused: the rule stops driving and an alert says the file
    was not written (A5-08b)."""
    from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post("/api/rules", json={**_rule('day', 'schedule', ALWAYS, 25), 'mode': 'armed'}).status_code == 200
    cfg = app.state.ctx.config
    release, t = _hold_apply(cfg)
    try:
        before = (cfg.config_path.parent / "rules.yaml").read_bytes()
        assert rt.set_enabled('day', False, who='ops', via='api') == []
        assert (cfg.config_path.parent / "rules.yaml").read_bytes() == before
    finally:
        release.set()
        t.join(5)
    assert rt.rules['day'].enabled is False


@needs_tc
def test_an_edit_that_disarms_a_rule_during_a_restore_still_stops_it(tmp_path):
    from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert client.post("/api/rules", json={**_rule('day', 'schedule', ALWAYS, 25), 'mode': 'armed'}).status_code == 200
    cfg = app.state.ctx.config
    p = cfg.config_path.parent / "rules.yaml"
    before = p.read_bytes()
    release, t = _hold_apply(cfg)
    try:
        r = client.put("/api/rules/day", json={**_rule('day', 'schedule', ALWAYS, 30), 'mode': 'shadow'})
        d = client.delete("/api/rules/day")
    finally:
        release.set()
        t.join(5)
    assert r.status_code == 409 and "stopped in memory" in r.text, r.text
    assert rt.rules['day'].mode == 'shadow'
    assert d.status_code == 409, d.text                  # a delete is refused, nothing released
    assert p.read_bytes() == before and 'day' in rt.rules


@needs_tc
def test_the_restore_reload_runs_the_rules_after_the_devices(tmp_path, monkeypatch):
    """The rules reload sees the registry the restore resynced, then the sequences and
    discovery follow (A5-08b review)."""
    from tests.rules.test_rules_arbiter import _drive_app
    app, client, rt, drive, ck = _drive_app(tmp_path)
    order = []
    reg = app.state.registry
    real_resync = reg.resync
    monkeypatch.setattr(reg, "resync", lambda *a, **k: (order.append("devices"), real_resync(*a, **k))[1])
    for name in ("rules_reload", "sequences_sync_mqtt"):
        fn = getattr(app.state, name)
        monkeypatch.setattr(app.state, name, lambda fn=fn, name=name: (order.append(name), fn())[1], raising=False)
    disc = app.state.mqtt_discovery
    real_reload = disc.reload
    monkeypatch.setattr(disc, "reload", lambda: (order.append("discovery"), real_reload())[1])
    app.state.ctx.reload_from_disk(apply=False)
    assert order == ["devices", "rules_reload", "sequences_sync_mqtt", "discovery"], order
