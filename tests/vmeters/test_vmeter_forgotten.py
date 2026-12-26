# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A virtual meter that no longer serves leaves the broker, its Home Assistant entities with it."""
from types import SimpleNamespace

import pytest
import yaml

from multibus.virtual_meter_manager import VirtualMeterManager
from tests.outputs.test_mqtt_owed_clears import _away, _pub, _reconnect


def _mgr(tmp_path, pub):
    (tmp_path / "vm.yaml").write_text(yaml.safe_dump({"instances": [{"template": "em24", "port": 25560, "enabled": False}]}))
    return VirtualMeterManager({}, config_path=str(tmp_path / "vm.yaml"), templates_dir=str(tmp_path / "templates"),
                               mqtt_publisher=pub)


def _announced(pub):
    pub.config.ha_discovery_enabled = True
    pub.publish_vmeter_discovery([{"id": "em24", "name": "EM24", "port": 25560, "unit_id": 1}])
    pub.publish(f"{pub.config.topic_prefix}/vmeter/em24/state", "{}")
    mine = {t for t in pub.client.retained if 'em24' in t}
    assert len(mine) >= 9
    return mine


@pytest.mark.parametrize('away', [False, True])
def test_a_removed_meter_takes_its_state_and_its_entities_off_the_broker(tmp_path, away):
    pub = _pub()
    mgr = _mgr(tmp_path, pub)
    _announced(pub)
    pub.publish("other/state", "1")
    if away:
        _away(pub)
    assert mgr.remove_instance("em24").get("removed") is True
    if away:
        pub.config.ha_discovery_enabled = False
        _reconnect(pub)
    assert not [t for t in pub.client.retained if 'em24' in t] and pub.client.retained["other/state"] == "1"


def test_a_meter_switched_off_leaves_too(tmp_path):
    pub = _pub()
    mgr = _mgr(tmp_path, pub)
    _announced(pub)
    vm = SimpleNamespace(t=SimpleNamespace(id="em24"), stop=lambda: None)
    mgr.meters.append(vm)
    mgr.set_enabled("em24", False)
    assert not [t for t in pub.client.retained if 'em24' in t]
