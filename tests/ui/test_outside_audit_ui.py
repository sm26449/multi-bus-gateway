# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
"""The interface findings of the outside audit of 2027-01, held on the page's own scripts:
tools/e2e/outside_audit_model_test.mjs runs them in a sandbox (node)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_model():
    r = subprocess.run(["node", str(ROOT / "tools/e2e/outside_audit_model_test.mjs")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
