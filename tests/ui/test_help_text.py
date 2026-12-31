# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Help page's text (ADR-0090): what is shipped is what the manual says now, in both
languages, and everything it points to exists."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("build_help", ROOT / "tools" / "build_help.py")
build_help = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_help)

BOOKS = {lang: build_help.Help(lang) for lang in build_help.FILES}
DATA = {lang: h.build() for lang, h in BOOKS.items()}
JS = (ROOT / "ui" / "js" / "app-help.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("lang", DATA)
def test_the_shipped_text_is_what_the_docs_say(lang):
    shipped = json.loads((ROOT / "ui" / "help" / f"{lang}.json").read_text(encoding="utf-8"))
    assert shipped == DATA[lang], "a document changed: run python tools/build_help.py and commit ui/help/"


@pytest.mark.parametrize("lang", DATA)
def test_nothing_points_nowhere(lang):
    d = DATA[lang]
    secs, problems, guides = {s["id"] for s in d["secs"]}, {p["id"] for p in d["problems"]}, {g["id"] for g in d["guides"]}
    assert len(secs) == len(d["secs"]) and len(problems) == len(d["problems"])
    assert not BOOKS[lang].dead
    html = json.dumps(d, ensure_ascii=False).replace('\\"', '"')
    places = secs | {t[0] for s in d["secs"] for t in s.get("toc", [])}
    assert {x for x in re.findall(r'href="#/help/([^"]+)"', html)} <= places
    # a number that leads nowhere is not left in the text (an example's own comments aside)
    assert "§" not in re.sub(r"<pre>.*?</pre>", "", html, flags=re.S)
    assert not re.search(r"<a [^>]*>(?:(?!</a>).)*<a ", html)
    assert {i for a in d["areas"] for i in a["s"]} == {s["id"] for s in d["secs"] if "up" not in s and s["id"] != "s19"}
    assert set(d["common"]) <= problems
    for name, p in d["pages"].items():
        assert set(p["g"]) <= guides and set(p["s"]) <= secs and set(p["q"]) <= problems, name
    for g in d["guides"]:
        assert set(g["more"]) <= secs and {s["guide"] for s in g["steps"] if "guide" in s} <= guides, g["id"]
        assert {s["show"] for s in g["steps"] if "show" in s} <= set(d["shows"]), g["id"]


def test_a_guide_with_its_own_numbers_is_read_by_them():
    for d in DATA.values():
        g4 = next(s["h"] for s in d["secs"] if s["id"] == "g4")       # § 4 of the visual guide speaks of its § 18, not of the manual's
        assert 'href="#/help/g18"' in g4 and 'href="#/help/s18"' not in g4
        assert 'href="#/help/s11e"' in next(s["h"] for s in d["secs"] if s["id"] == "g24")


def test_the_two_languages_say_the_same_things():
    en, ro = DATA["en"], DATA["ro"]
    assert [s["id"] for s in en["secs"]] == [s["id"] for s in ro["secs"]]
    assert [p["id"] for p in en["problems"]] == [p["id"] for p in ro["problems"]]
    assert [a["s"] for a in en["areas"]] == [a["s"] for a in ro["areas"]]
    assert en["common"] == ro["common"] and set(en["shows"]) == set(ro["shows"])
    assert {k: (p["g"], p["s"], p["q"]) for k, p in en["pages"].items()} == {k: (p["g"], p["s"], p["q"]) for k, p in ro["pages"].items()}
    shape = [[(g["id"], g["icon"], g["more"], [(s.get("show"), s.get("guide"), "warn" in s) for s in g["steps"]]) for g in d["guides"]] for d in (en, ro)]
    assert shape[0] == shape[1]


def test_what_the_page_asks_for_is_in_the_text():
    show = set(re.findall(r"^        '([a-z]+:[a-z]+)': \['#/", JS, re.M))
    assert show and show == set(DATA["en"]["shows"])
    heads = JS.split("_HELP_HEADS: {")[1].split("// ── the text")[0]
    asked = set(re.findall(r"(?<![\w'])([a-z]+): '#", heads)) | {f"config/{x}" for x in re.findall(r"'([a-z]+)'", heads.split("fromEntries([")[1].split("]")[0])}
    for f in (ROOT / "ui" / "js").glob("*.js"):
        asked |= set(re.findall(r"_helpBtn\('([^']+)'\)", f.read_text(encoding="utf-8")))
    assert asked == set(DATA["en"]["pages"])


def test_the_text_carries_no_markup_that_acts():
    for d in DATA.values():
        html = "".join(s["h"] for s in d["secs"]) + "".join(p["q"] + p["a"] + p.get("m", "") for p in d["problems"])
        assert set(re.findall(r"<([a-z][a-z0-9]*)", html)) <= {"a", "aside", "code", "details", "em", "h3", "li", "ol", "p", "pre", "strong", "summary",
                                                              "table", "tbody", "td", "th", "thead", "tr", "ul"}
        assert not re.search(r"<[^>]+\son[a-z]+=|javascript:|⟦|⟧", html)
        assert set(re.findall(r'href="(\w+):', html)) <= {"http", "https"}


def test_a_line_is_read_as_it_is_written():
    h = build_help.Help("en")
    h.by_num = h.here = {"5": "s5", "5.2": "s5-2"}
    h.titles = {"s5": "Devices", "s5-2": "Add a device"}
    assert h.inline("see § 5.2 and **bold `a*b`**") == 'see <a href="#/help/s5-2">Add a device</a> and <strong>bold <code>a*b</code></strong>'
    assert h.inline("`one` [the `two` § 3](rules.md)") == ('<code>one</code> <a href="' + build_help.REPO + 'rules.md" target="_blank" rel="noopener">the <code>two</code> 3</a>')
    assert h.inline("<script>") == "&lt;script&gt;"
    assert h.blocks(["| A | B |", "|---|---|", "| x | y \\| z |"]).count("<td") == 2
