# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A rule in a person's words and what they confirm (ADR-0087): tools/e2e/rules_words_test.mjs"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("script", ["rules_words_test", "rule_page_test", "conversion_test", "templates_find_test"])      # ADR-0087, ADR-0088, TPL-VIEW-1
def test_a_rule_is_said_as_it_is_and_the_draft_is_what_is_confirmed(script):
    r = subprocess.run(["node", str(ROOT / f"tools/e2e/{script}.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
