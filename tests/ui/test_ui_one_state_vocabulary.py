# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0054 / DEV-STATE-1,2: one device state — level, shape, word — and one
place that decides it. Seven pages had their own health→colour map (none knew
``stale``); a new one must not grow back."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "ui" / "js"
# a device health word mapped to a colour (`down`, `stale` — `degraded` is also a bridge state)
_MAP = re.compile(r"\b(down|stale)\s*:\s*'var\(--(danger|warning)")


def test_no_page_maps_a_device_health_word_to_a_colour():
    offenders = [f"{p.name}:{n}" for p in sorted(JS.glob("*.js")) if p.name != "device-state.js"
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if _MAP.search(line)]
    assert offenders == [], offenders


def test_device_state_is_loaded_before_every_page_that_uses_it():
    html = (ROOT / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    order = re.findall(r'<script src="/static/js/([\w.-]+\.js)', html)
    at = order.index("device-state.js")
    users = [p.name for p in JS.glob("*.js") if p.name != "device-state.js"
             and "DeviceState" in p.read_text(encoding="utf-8")]
    assert users, "nothing uses the shared state"
    late = [u for u in users if u in order and order.index(u) < at]
    assert late == [], late
    assert all(u in order for u in users), [u for u in users if u not in order]


def test_every_state_has_its_word_in_both_languages():
    src = (JS / "device-state.js").read_text(encoding="utf-8")
    states = re.findall(r"^\s{8}(\w+):\s+\{ level:", src, re.M)
    assert "down" in states and "partial" in states and len(states) == 11, states
    for lang in ("en", "ro"):
        d = json.loads((ROOT / "ui" / "languages" / f"{lang}.json").read_text(encoding="utf-8"))
        missing = [s for s in states if not d.get(f"state.{s}")]
        assert missing == [], (lang, missing)
    ro = json.loads((ROOT / "ui" / "languages" / "ro.json").read_text(encoding="utf-8"))
    # the operator's words (2026-11-24)
    assert [ro[f"state.{k}"] for k in ("down", "partial", "slow", "reconnecting", "stale", "asleep")] == [
        "Nu răspunde", "Răspunde parțial", "Lent", "Reconectare", "Date vechi", "Adormit"]
