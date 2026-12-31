# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The named colours of a quick action are readable in both themes, and every one the gateway
accepts is one the page can draw (ADR-0080 B)."""
import re
from pathlib import Path

import pytest

from multibus.control.quick_actions import COLORS

UI = Path(__file__).resolve().parents[2] / 'ui'
CSS = (UI / 'css' / 'dashboard.css').read_text()
BASE = (UI / 'css' / 'base.css').read_text()
JS = (UI / 'js' / 'app-quick.js').read_text()


def _block(css, head):
    return css[css.index(head):].split('}', 1)[0]


def _hexes(block):
    return dict(re.findall(r'--([\w-]+):\s*(#[0-9a-f]{6})', block))


THEMES = {'dark': (_hexes(_block(CSS, '.quick-actions, #quickModal {')), _hexes(_block(BASE, ':root {'))),
          'light': (_hexes(_block(CSS, ':root[data-theme="light"] :is(.quick-actions')), _hexes(_block(BASE, ':root[data-theme="light"] {')))}


def _rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def _lum(rgb):
    c = [x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in rgb]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('color', COLORS)
def test_an_icon_is_readable_on_its_tile_and_on_its_own_colour(theme, color):
    qa, base = THEMES[theme]
    ink, tile = _rgb(qa[f'qa-{color}']), _rgb(base['bg-secondary'])
    tint = [i * 0.14 + t * 0.86 for i, t in zip(ink, tile)]          # .qa-chip: 14 % over the tile
    assert _contrast(ink, tint) >= 3.5
    assert _contrast(ink, _rgb(qa['qa-ink'])) >= 4.5                 # an active chip


def test_the_page_draws_every_colour_the_gateway_accepts():
    listed = re.search(r"_QA_COLORS: \[([^\]]*)\]", JS).group(1)
    assert tuple(re.findall(r"'(\w+)'", listed)) == COLORS
    assert all(f'.qa-c-{c} {{ --qa: var(--qa-{c}); }}' in CSS for c in COLORS)


def test_the_icons_offered_first_are_in_the_bundled_set():
    sheet = (UI / 'vendor' / 'bootstrap-icons' / 'bootstrap-icons.css').read_text()
    names = set(re.findall(r'\.bi-([a-z0-9-]+)::before', sheet))
    offered = re.findall(r"'([a-z0-9-]+)'", JS.split('_QA_ICONS: [', 1)[1].split(']', 1)[0])
    assert len(offered) >= 40 and not set(offered) - names


def test_every_reason_code_is_said_by_the_page():
    from multibus.control.quick_actions import _CAUSES
    codes = {c for _w, c in _CAUSES} | {'hold', 'unsure', 'mismatch', 'other', 'sequence', 'busy', 'changed', 'changing', 'gone', 'mixed'}
    said = set(re.findall(r'(\w+): this\.t\(', JS.split('_qaWhy(l) {', 1)[1].split('return l.of', 1)[0])) | {'other'}
    assert said == codes


def test_every_problem_of_an_action_is_said_by_the_page():
    src = (UI.parent / 'multibus' / 'control' / 'quick_actions.py').read_text()
    codes = set(re.findall(r"Gone\('(\w+)'", src)) | set(re.findall(r"said = \('(\w+)'", src))
    said = set(re.findall(r'(\w+): this\.t\(', JS.split('_qaProblem(p) {', 1)[1].split('[p.code]', 1)[0]))
    assert len(codes) >= 11 and said == codes


def test_actions_are_a_page_of_their_own_one_click_away():
    page = (UI / 'templates' / 'index.html').read_text()
    menu = page.split('id="mainNav"', 1)[1].split('</nav>', 1)[0]
    assert 'mbg-menu-wrap' not in menu.split('href="#/actions" data-page="actions"')[0]      # before any submenu
    routes = (UI / 'js' / 'app-router.js').read_text().split('_ROUTE_PAGES: [', 1)[1].split(']', 1)[0]
    assert "'actions'" in routes and 'id="actionsPage"' in page
    # what it came to is announced on every page: a live region in a hidden page is silent
    assert page.index('id="quickLive"') < page.index('id="dashboardPage"')


def test_a_tile_has_no_style_of_its_own():
    """A colour is a name, never CSS that came from the store."""
    assert 'style=' not in JS
