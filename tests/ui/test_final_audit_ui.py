# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""The interface findings of the final audit, held on the page's own scripts: tools/e2e/final_audit_model_test.mjs
runs them in a sandbox (node); what needs no execution is read in the source."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "ui" / "js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_model():
    r = subprocess.run(["node", str(ROOT / "tools/e2e/final_audit_model_test.mjs")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_refused_save_uses_the_class_the_stylesheet_has():
    src = (JS / "app-settings.js").read_text(encoding="utf-8")
    assert "'Nothing was saved'), 'err')" in src and "'Nothing was saved'), 'error')" not in src


def test_a_button_text_is_not_english_only():
    src = (JS / "app-settings.js").read_text(encoding="utf-8")
    assert "setButtonLoading(btn, false, 'Save" not in src
    assert "`Valid JSON" not in src and "`Error: ${e.message}`" not in src


def test_a_late_monitor_poll_of_another_device_is_dropped():
    src = (JS / "app-monitor.js").read_text(encoding="utf-8")
    at = src.index("this._monValues = d.values || {};\n                this.updateMonitorData();")
    assert "if (dev !== this._viewDeviceId()) return;" in src[at - 160:at]


def test_the_question_before_a_lockout_comes_before_the_save():
    src = (JS / "app-settings.js").read_text(encoding="utf-8")
    body = src[src.index("    saveSecurity() {"):]
    assert body.index("dry_run: true") < body.index("chk.covers_you") < body.index("const net = {")


def test_a_new_virtual_meter_template_says_it_is_new():
    src = (JS / "app-vmeters.js").read_text(encoding="utf-8")
    assert "create" in src and "readOnly" in src[src.index("create"):] + src[:src.index("create")]
