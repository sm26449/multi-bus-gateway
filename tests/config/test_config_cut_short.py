# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""RECON-TRUNC-1: config.yaml cut after its first sections still parses and still looks like one, with no
device in it. A saved file says at its start that it has an end mark, and ends with it."""
import pytest
import yaml

from multibus.core.config import Config
from multibus.core.config.models import ConfigSaveBlocked

BASE = """modbus: {host: 192.0.2.10}
mqtt: {enabled: false}
devices:
  - {id: inv1, name: Inverter, template: eastron_sdm630, enabled: false, connection: {protocol: tcp, host: 192.0.2.80, unit_id: 1}}
"""


@pytest.fixture
def saved(tmp_path):
    f = tmp_path / 'config.yaml'
    f.write_text(BASE)
    cfg = Config(str(f))
    cfg.save_yaml_config()
    return cfg, f


def _ids(cfg):
    return [d['id'] for d in cfg._raw_devices]


def test_the_marks_are_the_second_key_and_the_last(saved):
    keys = list(yaml.safe_load(saved[1].read_text()))
    assert keys[:2] == ['config_version', 'has_end_mark'] and keys[-1] == 'end_of_file'


def test_a_file_cut_at_any_line_is_never_read_as_one_with_fewer_devices(saved):
    _cfg, f = saved
    lines = f.read_text().splitlines(keepends=True)
    for n in range(2, len(lines)):
        f.write_text(''.join(lines[:n]))
        again = Config(str(f))
        assert again._load_failed and _ids(again) == ['inv1'], n        # the last good copy is used
    with pytest.raises(ConfigSaveBlocked):
        again.save_yaml_config()


def test_a_reload_of_a_cut_file_keeps_what_runs(saved):
    cfg, f = saved
    text = f.read_text()
    f.write_text(text[:text.index('\ndevices:') + 1])
    assert cfg.load() is False and _ids(cfg) == ['inv1']
    f.write_text(text)
    assert cfg.load() is not False and _ids(cfg) == ['inv1']


def test_a_file_without_the_first_mark_is_read_as_before(tmp_path):
    f = tmp_path / 'config.yaml'
    f.write_text(BASE)
    assert _ids(Config(str(f))) == ['inv1']


def test_a_device_added_by_hand_under_the_end_mark_is_read(saved):
    _cfg, f = saved
    f.write_text(f.read_text() + 'ntp: {server: 192.0.2.1}\n')
    again = Config(str(f))
    assert not again._load_failed and again.ntp.server == '192.0.2.1' and _ids(again) == ['inv1']
