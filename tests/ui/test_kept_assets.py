# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""LOOK-4: what a page asks for under its stamp is kept by the browser; anything else is asked again."""
import json
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from multibus.api import create_api
from multibus.api.kept_static import KeptStatic
from multibus.api.ui_assets import _render_index_html, ui_build
from multibus.core.config import Config


def _client():
    app = FastAPI()
    app.mount("/static", KeptStatic(directory="ui"))
    return TestClient(app)


def test_every_script_and_sheet_of_the_page_is_kept():
    c, urls = _client(), re.findall(r'/static/[^"]+\.(?:js|css)\?v=\d+', _render_index_html())
    assert len(urls) > 50
    for u in urls:
        r = c.get(u)
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"], u


def test_a_file_changed_in_place_has_a_new_stamp(monkeypatch):
    from multibus.api import ui_assets
    was = ui_build()
    monkeypatch.setattr(ui_assets, "_assets_changed", lambda: 1)
    monkeypatch.setattr(ui_assets, "_lang_stamps", lambda: "changed")
    assert ui_build() != was
    monkeypatch.undo()
    assert ui_build() == was


def test_a_wrong_or_absent_stamp_is_not_kept():
    c = _client()
    for u in ("/static/js/app-core.js", "/static/js/app-core.js?v=1", "/static/js/none.js?v=1"):
        assert "immutable" not in c.get(u).headers.get("cache-control", "")


def test_the_words_are_kept_for_this_build_only(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("mqtt:\n  enabled: false\ninfluxdb:\n  enabled: false\n")
    cfg = Config(str(p))
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])       # the gateway's own app
    c = TestClient(app)
    assert "immutable" in c.get("/api/languages/ro?v=" + ui_build()).headers["cache-control"]
    assert "cache-control" not in c.get("/api/languages/ro").headers
    assert "cache-control" not in c.get("/api/languages/ro?v=old").headers


def test_one_answer_has_the_chosen_words_and_english_under_them(tmp_path):
    """MF-7: the page asked for English and then for its own language, one after the other."""
    p = tmp_path / "config.yaml"
    p.write_text("mqtt:\n  enabled: false\ninfluxdb:\n  enabled: false\n")
    cfg = Config(str(p))
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    c = TestClient(app)
    en, ro = (json.loads(open(f"ui/languages/{x}.json", encoding="utf-8").read()) for x in ("en", "ro"))
    r = c.get("/api/languages/ro?whole=1&v=" + ui_build())
    got = r.json()
    assert "immutable" in r.headers["cache-control"]
    assert set(en) | set(ro) <= set(got) and got["common.save"] == ro["common.save"]
    assert got["_en"] and all(en[k] == v for k, v in got["_en"].items())
    assert c.get("/api/languages/ro").json() == ro                        # as it was, without the word
    assert c.get("/api/languages/xx?whole=1").status_code == 404


def test_a_home_screen_gets_its_name_and_icons_without_a_login(tmp_path):
    """MF-20: /manifest.json answered 200 with the page itself."""
    p = tmp_path / "config.yaml"
    p.write_text("mqtt:\n  enabled: false\ninfluxdb:\n  enabled: false\n"
                 "security:\n  auth_enabled: true\n  username: admin\n  password: long-enough-1\n")
    cfg = Config(str(p))
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    c, page = TestClient(app), _render_index_html()
    r = c.get(re.search(r'<link rel="manifest" href="([^"]+)"', page).group(1))
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert m["name"] == "Multi-Bus Gateway" and m["start_url"] == m["scope"] == "/"
    assert set(m) == {"id", "name", "short_name", "start_url", "scope", "display", "background_color", "theme_color", "icons"}
    touch = re.search(r'<link rel="apple-touch-icon" href="([^"]+)"', page).group(1)
    for url, side in [(touch, 180)] + [(i["src"], int(i["sizes"].split("x")[0])) for i in m["icons"]]:
        png = c.get(url)
        assert png.status_code == 200 and png.headers["content-type"] == "image/png", url
        assert int.from_bytes(png.content[16:20], "big") == int.from_bytes(png.content[20:24], "big") == side, url
