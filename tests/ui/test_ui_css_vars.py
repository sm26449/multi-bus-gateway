# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""UI-TRUTH-2: the Energy and History charts asked for `--text-muted`, which no
stylesheet defines, and handed canvas a `var()` it cannot read: black text on
the dark theme. A variable the page uses without a fallback is defined, and no
canvas colour is a `var()`."""
import re
from pathlib import Path

UI = Path(__file__).resolve().parents[2] / "ui"
FILES = [*sorted((UI / "css").glob("*.css")), *sorted((UI / "js").glob("*.js")),
         *sorted((UI / "templates").glob("*.html"))]
# comments out; a line comment only where it starts the line (a URL is no comment)
TEXT = {f: re.sub(r"/\*[\s\S]*?\*/|^\s*//[^\n]*$", "", f.read_text(encoding="utf-8"), flags=re.M) for f in FILES}
DEFINED = {v for t in TEXT.values() for v in re.findall(r"(--[\w-]+)['\"`]?\s*:", t)}


def test_every_variable_used_without_a_fallback_is_defined():
    bad = []
    for f, t in TEXT.items():
        for v in re.findall(r"var\(\s*(--[\w-]+)\s*\)", t):
            if v not in DEFINED:
                bad.append(f"{f.name}: {v}")
        for v in re.findall(r"getPropertyValue\(\s*['\"](--[\w-]+)['\"]", t):
            if v not in DEFINED:
                bad.append(f"{f.name}: {v}")
    # set from script, one per phase: --phase-l${i + 1}
    assert [b for b in bad if "--phase-l" not in b] == []


def test_a_canvas_is_never_given_a_css_variable():
    # as a fallback of a computed value, or straight into the context
    pats = [re.compile(r"getPropertyValue\([^)]*\)[^;\n]*\|\|\s*['\"]var\("),
            re.compile(r"\.(?:fillStyle|strokeStyle|shadowColor)\s*=\s*[^;\n]*['\"`]var\(")]
    assert [f.name for f, t in TEXT.items() if any(p.search(t) for p in pats)] == []
    assert pats[1].search("ctx.fillStyle = 'var(--x)'")


def test_the_scan_sees_the_stylesheets():
    assert {"--text-primary", "--text-secondary", "--accent"} <= DEFINED
    # the comment strip leaves the scripts whole
    assert "drawEnergyBars" in TEXT[UI / "js" / "app-history.js"] and "_renderHistory" in TEXT[UI / "js" / "app-history.js"]
