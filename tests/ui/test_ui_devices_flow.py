# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Devices pages (audit of the UI flows, 2026-12-25, D1–D20): what the
source has to keep. How it behaves is in tools/e2e/devices_flow_test.mjs (node,
no browser) and in the Playwright scripts."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "ui" / "js"
LANGS = {n: json.loads((ROOT / "ui" / "languages" / f"{n}.json").read_text(encoding="utf-8")) for n in ("en", "ro")}


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def _method(name, meth):
    m = re.search(r"\n    (?:async )?" + re.escape(meth) + r"\([^\n]*\)\s*\{\n(.*?)\n    \},", _src(name), re.S)
    assert m, f"{name}: {meth}"
    return m.group(1)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_shared_helpers_behave():
    r = subprocess.run(["node", str(ROOT / "tools/e2e/devices_flow_test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("name,meth", [
    ("app-devices.js", "_forgetDevice"), ("app-devices.js", "ddvSetEnabled"),
    ("app-device-view.js", "ddvReconnect"), ("app-device-view.js", "ddvSetWriteLock"),
    ("app-bridges.js", "bridgeGuardFollow"), ("app-bridges.js", "bridgeEnablePort"),
    ("app-bridges.js", "bridgesImportRun"), ("app-bridges.js", "deleteBridge"), ("app-bridges.js", "bridgeSetup"),
    ("app-bridges.js", "bridgeScan"), ("app-bridges.js", "bridgeSetSerial"), ("app-bridges.js", "bridgeProbe"),
    ("app-attributes.js", "attrDelete"), ("app-attributes.js", "attrCopyRun"), ("app-attributes.js", "attrPublishSet"),
    ("app-attributes.js", "attrSerialsSet"), ("app-attributes.js", "attrDropOrphan"),
])
def test_a_request_that_fails_is_said(name, meth):
    """Through _send: a refusal and a lost connection both speak (D10)."""
    body = _method(name, meth)
    assert "this._send(" in body
    assert not re.search(r"await (?:fetch|window\.DeviceStore\.devWrite)\(", body), "a request outside _send"


def test_one_scan_start_and_one_way_to_copy():
    """D4/D6/D11: the two questions a scan may ask live in one place. D5: so
    does the clipboard, which plain HTTP does not have."""
    for needle, want in (("confirm_slow = true", "app-bridges.js"), ("clipboard.writeText", "app-devices.js")):
        assert [p.name for p in sorted(JS.glob("*.js")) if needle in p.read_text(encoding="utf-8")] == [want], needle
    for name, meth in (("app-bridges.js", "busScan"), ("app-devices.js", "sweepModbusUnits"), ("app-add-many.js", "_amStart")):
        assert "this._scanStart(" in _method(name, meth)


def test_a_serial_line_and_a_served_port_are_asked_about():
    """D1: a bus with devices goes through the review of Edit bus line…;
    D2: Disable names who stops being read."""
    body = _method("app-bridges.js", "bridgeSetSerial")
    assert body.index("_busLineReview(") < body.index("/serial")
    assert "_busLineReview(" in _method("conn-step.js", "busLineOpen")
    assert "_bridgePortDevices(" in _method("app-bridges.js", "bridgeEnablePort")


def test_browse_asks_as_the_test_does():
    body = _method("app-connform.js", "_cfMqttBrowse")
    assert "tls_insecure:" in body and "device_id:" in body


def test_the_words_a_model_asks_for_are_in_both_dictionaries():
    """D15: adddev-model.js asks through ``tr(``, which the check now reads."""
    from tools.i18n_check import report
    out, used = report()
    for key in ("batch.idTaken", "batch.idTwice", "batch.needName", "batch.needModel"):
        assert key in used and key in LANGS["en"] and key in LANGS["ro"]
        assert LANGS["en"][key] != LANGS["ro"][key]


def test_no_english_left_in_the_code():
    dev, conn = _src("app-devices.js"), _src("app-connform.js")
    for text in ("'scan failed'", "'discovery failed'", "`Modbus device", "'Forget', this._errMsg", "' s ago'", "'s ago'"):
        assert text not in dev, text
    assert "'browse failed'" not in conn


def test_the_old_connection_form_is_gone():
    """D19: the forms nothing mounted; what the connection step uses stays."""
    everything = "\n".join(p.read_text(encoding="utf-8") for p in JS.glob("*.js"))
    for name in ("_cfMount", "_cfHtml", "_cfRtuHtml", "_cfLegacyHtml", "_cfScanBridge", "_adLaterHtml"):
        assert not re.search(r"\b" + name + r"\b", everything), name
    for name in set(re.findall(r"this\.(_cf\w+)\(", everything)):
        assert re.search(r"\n    (?:async )?" + name + r"\(", everything), f"{name} is called and defined nowhere"
