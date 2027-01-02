# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""QA-S-22: on a Romanian page the names, words and sentences of the built-in templates are Romanian
too. How many of them are is counted here, and may only grow; what the page does with them is in
tools/e2e/known_ui_test.mjs."""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from multibus.api import create_api
from multibus.api.ui_assets import ui_build
from multibus.catalog.canonical_fields import CANONICAL_FIELDS, USER_FIELDS
from multibus.core import expressions
from multibus.core.config import Config

ROOT = Path(__file__).resolve().parents[2]
TERMS = ROOT / "ui/languages/terms/ro.json"
# of the bundled templates' names, the share with a Romanian one (2027-01: 0.985; before: 0.18). The
# rest are register names of a maker (_FLI_LT_AVG[0]).
NAMES_AT_LEAST = 0.98


def _json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _templates():
    return [_json(p.relative_to(ROOT))["device_template"] for p in sorted((ROOT / "multibus/device_templates").glob("*.json"))]


def _names(node, out):
    """Every name a page shows: the label, or a row's description where it has none."""
    if isinstance(node, list):
        for x in node:
            _names(x, out)
    elif isinstance(node, dict):
        if node.get("label"):
            out.add(str(node["label"]))
        elif node.get("name") and node.get("description") and {"address", "register", "data_type"} & set(node):
            out.add(str(node["description"]))
        for k, v in node.items():
            if k != "notes":
                _names(v, out)
    return out


def _known():
    """label -> does the page have a Romanian name for it (or the same one)."""
    terms, hand = json.loads(TERMS.read_text(encoding="utf-8")) if TERMS.exists() else {"labels": {}}, {}
    source = ROOT / "tools/e2e/labels/ro.json"
    if source.exists():
        hand = {k for k, v in _json("tools/e2e/labels/ro.json")["labels"].items() if k == v}
    table = (ROOT / "ui/js/template-labels.js").read_text(encoding="utf-8")
    hand |= {t["categories"][k]["label"] for t in _templates() for k in t.get("categories") or {}
             if "cat.given." + k in _json("ui/languages/ro.json")}
    old = set(json.loads("{" + table.split("{", 1)[1].rsplit("}", 1)[0].rstrip().rstrip(",") + "}"))

    def fold(s):
        return re.sub(r"\d+", "#", s)
    return lambda s: s in old or any(x in terms["labels"] or x in hand for x in (s, fold(s)))


def test_nearly_every_name_of_a_bundled_template_is_romanian():
    names, known = set(), _known()
    for t in _templates():
        _names(t, names)
    left = sorted(n for n in names if not known(n))
    assert len(names) > 3500
    share = 1 - len(left) / len(names)
    assert share >= NAMES_AT_LEAST, f"{share:.3f}: {left[:40]} — add them to tools/e2e/labels/ro.json, then " \
                                    "node tools/e2e/template_labels.mjs --write"
    assert [n for n in left if not n.startswith("_")] == []


def _text_key(s):
    """textKey of tools/e2e/label_terms.mjs"""
    h = 0x811C9DC5
    for c in s:
        h = ((h ^ ord(c)) * 0x01000193) & 0xFFFFFFFF
    out = ""
    while h:
        h, d = divmod(h, 36)
        out = "0123456789abcdefghijklmnopqrstuvwxyz"[d] + out
    return out


def test_every_note_and_hint_and_every_standard_field_is_romanian(tmp_path):
    texts = json.loads(TERMS.read_text(encoding="utf-8"))["texts"]
    said = {n["text"] for t in _templates() for n in t.get("notes") or []}
    said |= {g["description"] for t in _templates() for g in (t.get("poll_groups") or {}).values() if g.get("description")}
    said |= {x for p in expressions.PRESETS for x in [p["label"], p["hint"], *(i["label"] for i in p["inputs"])]}
    said |= {g.description for g in Config(str(tmp_path / "config.yaml")).default_poll_groups.values()}
    said |= {t["description"] for t in _templates() if t.get("description")}
    said |= {r["description"] for t in _templates() for r in t.get("rules") or [] if r.get("description")}
    said -= {"model"}                                         # the same in both languages
    assert len(said) > 300 and [s for s in said if _text_key(s) not in texts] == []
    known = _known()
    assert [n for n, row in CANONICAL_FIELDS.items() if n not in USER_FIELDS and not known(row[3])] == []


def test_the_words_are_sent_to_that_language_only_and_the_rest_is_as_it_was(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("mqtt:\n  enabled: false\ninfluxdb:\n  enabled: false\n")
    cfg = Config(str(p))
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    c = TestClient(app)
    whole = c.get("/api/languages/ro?whole=1").json()
    assert whole["_hasTerms"] is True and "_terms" not in whole            # an answer of its own, after the first numbers
    r = c.get("/api/languages/ro/terms")
    assert r.json() == json.loads(TERMS.read_text(encoding="utf-8")) and "cache-control" not in r.headers
    assert "immutable" in c.get("/api/languages/ro/terms?v=" + ui_build()).headers["cache-control"]
    assert [c.get(f"/api/languages/{x}/terms").status_code for x in ("en", "xx", "E1")] == [404, 404, 400]
    assert c.get("/api/languages/en?whole=1").json() == _json("ui/languages/en.json")
    assert c.get("/api/languages/ro").json() == _json("ui/languages/ro.json")
    assert [x["code"] for x in c.get("/api/languages").json()["languages"]] == ["en", "ro"]
    # display only: the API says what the dictionary says
    assert c.get("/api/canonical-fields").json()["fields"]["voltage_l1_n"]["description"] == "L1–N RMS voltage"


def test_a_change_of_these_words_alone_makes_a_new_build(monkeypatch, tmp_path):
    import os

    from multibus.api import ui_assets
    (tmp_path / "terms").mkdir()
    f = tmp_path / "terms" / "ro.json"
    f.write_text("{}")
    os.utime(f, (1, 1))
    was = ui_assets._lang_stamps(str(tmp_path))
    os.utime(f, (9, 9))
    assert ui_assets._lang_stamps(str(tmp_path)) != was


def test_the_measurements_a_new_gateway_starts_with_are_named_in_english():
    """The page translates them; the file is the same for everybody."""
    text = (ROOT / "config/selected_registers.example.json").read_text(encoding="utf-8")
    assert '"Phase sequence"' in text and "Secven" not in text
