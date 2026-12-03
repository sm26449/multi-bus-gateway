# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Virtual BMS state files outlive a code change (ADR-0052): what an older gateway wrote
must be read the same way by a newer one.

* ``vbms_admission.json`` — each pack's recent drops and whether it is held (R2D-VBMS-3);
* ``vbms_retained.json`` — every topic an instance retained (R2D-TELE-1).

The goldens in ``tests/fixtures/vbms_state/`` were written by the code BEFORE the ADR-0052
package move — the tree of commit 5b7de85, where this writer still imported
``multibus.outputs.vbms_manager`` (regenerate only on a deliberate format change:
``MBG_WRITE_VBMS_STATE_GOLDEN=1``).
"""
import copy
import json
import os
import shutil
from pathlib import Path

import pytest

from tests.vbms.test_vbms_lifecycle import _Broker, _publisher
from tests.vbms.test_vbms_manager import CONFIG, STORE, _load
from tests.vbms.test_vbms_return import _flap_c, _pack, _persisted, _settle

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "vbms_state"
WRITE = os.environ.get("MBG_WRITE_VBMS_STATE_GOLDEN") == "1"
RECOVERY = {"recovery": {"return_after_s": 5}}


def _manager():
    from multibus.vbms.vbms_manager import VbmsManager
    return VbmsManager(copy.deepcopy(CONFIG), lambda d, f: STORE.get((d, f)), _load)


@pytest.mark.skipif(not WRITE, reason="writes the goldens (MBG_WRITE_VBMS_STATE_GOLDEN=1)")
def test_write_the_goldens(tmp_path):
    GOLDEN.mkdir(parents=True, exist_ok=True)
    m, inst, store, clock = _persisted(tmp_path, **RECOVERY)
    _flap_c(m, inst, store, clock)                       # pack c held, recent drops kept
    shutil.copy(tmp_path / "vbms_admission.json", GOLDEN / "vbms_admission.json")
    inv = tmp_path / "vbms_retained.json"
    _publisher(_manager(), _Broker(), inv).publish_once()
    shutil.copy(inv, GOLDEN / "vbms_retained.json")


def test_a_pack_held_by_the_older_gateway_is_still_held(tmp_path):
    saved = json.loads((GOLDEN / "vbms_admission.json").read_text())
    assert saved["deye-vbms"]["c"]["held"] is True
    shutil.copy(GOLDEN / "vbms_admission.json", tmp_path / "vbms_admission.json")
    m, inst, store, clock = _persisted(tmp_path, **RECOVERY)
    for dev in ("a", "b", "c"):
        _pack(store, dev)
    _settle(m, inst, clock, 100)
    assert m.state(inst)["admission"]["c"]["state"] == "held"
    assert m.state(inst)["packs_live"] == 2


def test_topics_retained_by_the_older_gateway_are_withdrawn_once_the_instance_is_gone(tmp_path):
    saved = json.loads((GOLDEN / "vbms_retained.json").read_text())
    topics = saved["retained"]["deye-vbms"]
    assert topics and all(t.startswith("mbg/devices/deye-vbms/") for t in topics)
    inv = tmp_path / "vbms_retained.json"
    shutil.copy(GOLDEN / "vbms_retained.json", inv)
    broker = _Broker()
    broker.retained = {t: "1" for t in topics}           # what the broker still holds
    m = _manager()
    m.remove("deye-vbms")                                # deleted while nothing ran
    _publisher(m, broker, inv).publish_once()            # the newer gateway's first cycle
    assert not [t for t in broker.retained if t.startswith("mbg/devices/deye-vbms/")]
    assert json.loads(inv.read_text())["retained"] == {}
