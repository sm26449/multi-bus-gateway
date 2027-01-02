# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a page shows can be read, and what a finger aims at can be hit, in both themes.

The colours are computed from the stylesheets themselves: a token or a rule that drops under
4.5:1 for text or 3:1 for a control fails here. The same is measured on the drawn pages by
tools/e2e/legible_e2e.mjs."""
import re
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[2] / 'ui'
# in the order the page loads them: the last rule wins
SHEETS = re.findall(r'/static/css/([\w-]+\.css)', (UI / 'templates' / 'index.html').read_text(encoding='utf-8'))
CSS = '\n'.join(re.sub(r'/\*.*?\*/', '', (UI / 'css' / s).read_text(encoding='utf-8'), flags=re.S) for s in SHEETS)
THEMES = ('dark', 'light')


def _split(text, sep=','):
    out, depth, cur = [], 0, ''
    for ch in text:
        depth += (ch == '(') - (ch == ')')
        if ch == sep and not depth:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    return [*out, cur.strip()]


def _parse(text, media=''):
    """[(media, [selector, …], {property: value}), …] in source order."""
    rules, i = [], 0
    while (o := text.find('{', i)) >= 0:
        head, depth, j = text[i:o].strip(), 1, o + 1
        while depth:
            depth += (text[j] == '{') - (text[j] == '}')
            j += 1
        body, i = text[o + 1:j - 1], j
        if head.startswith('@media'):
            rules += _parse(body, head[6:].strip())
        elif not head.startswith('@'):
            decl = dict((k.strip(), v.replace('!important', '').strip())
                        for k, v in (d.split(':', 1) for d in _split(body, ';') if ':' in d))
            rules.append((media, _split(head), decl))
    return rules


RULES = _parse(CSS)


def _decl(selector, prop, media=''):
    """The last value the stylesheets give this exact selector, outside or inside a media query."""
    got = [d[prop] for m, sels, d in RULES if (media in m if media else not m) and selector in sels and prop in d]
    assert got, f'{selector} {{ {prop} }} is in no stylesheet'
    return got[-1]


def _tokens(theme):
    t = {}
    for m, sels, d in RULES:
        if not m and (':root' in sels or (theme == 'light' and ':root[data-theme="light"]' in sels)):
            t.update({k: v for k, v in d.items() if k.startswith('--')})
    return t


TOKENS = {t: _tokens(t) for t in THEMES}


def _rgba(value, theme):
    value = value.strip()
    if m := re.fullmatch(r'var\((--[\w-]+)(?:,\s*(.+))?\)', value):
        return _rgba(TOKENS[theme].get(m[1]) or m[2], theme)
    if re.fullmatch(r'#[0-9a-f]{6}', value, re.I):
        return [*(int(value[i:i + 2], 16) for i in (1, 3, 5)), 1.0]
    if value in ('white', '#fff'):
        return [255, 255, 255, 1.0]
    m = re.fullmatch(r'rgba?\(([^)]+)\)', value)
    assert m, f'not a colour this test can read: {value}'
    n = [float(x) for x in m[1].split(',')]
    return [*n[:3], n[3] if len(n) > 3 else 1.0]


def _over(top, ground):
    return [t * top[3] + g * (1 - top[3]) for t, g in zip(top[:3], ground[:3])] + [1.0]


def _lum(c):
    c = [x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in c[:3]]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(ink, theme, *grounds):
    """An ink over its grounds, the lowest one first."""
    base = [0, 0, 0, 1.0]
    for g in grounds:
        base = _over(_rgba(g, theme), base)
    a, b = sorted((_lum(_over(_rgba(ink, theme), base)), _lum(base)), reverse=True)
    return (a + 0.05) / (b + 0.05)


CARD, PAGE, RAISED = 'var(--bg-secondary)', 'var(--bg-primary)', 'var(--bg-tertiary)'


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('token', ['text-primary', 'text-secondary', 'text-tertiary', 'accent-text',
                                   'success-text', 'warning-text', 'danger-text'])
def test_every_ink_is_readable_on_the_page_and_on_a_card(theme, token):
    for ground in (CARD, PAGE):
        assert contrast(f'var(--{token})', theme, ground) >= 4.5, ground


@pytest.mark.parametrize('theme', THEMES)
def test_an_error_is_readable_on_the_status_bar_and_on_its_own_tint(theme):
    assert contrast('var(--danger-text)', theme, RAISED) >= 4.5
    assert contrast('var(--danger-text)', theme, CARD, 'var(--danger-tint)') >= 4.5
    assert contrast(_decl('.st-badge.st-error', 'color'), theme, CARD, _decl('.st-badge.st-error', 'background')) >= 4.5


@pytest.mark.parametrize('theme', THEMES)
def test_a_link_is_never_the_browsers_blue(theme):
    """#0000ee on the dark card is 1.47:1. No specificity, so a link with a colour of its own keeps it."""
    assert contrast(_decl(':where(a)', 'color'), theme, CARD) >= 4.5


@pytest.mark.parametrize('theme', THEMES)
def test_the_experimental_badge_is_readable(theme):
    assert contrast(_decl('.badge-exp', 'color'), theme, CARD) >= 4.5


def test_a_text_takes_the_ink_of_its_colour_not_the_fill():
    """--warning, --success, --danger and --accent are for edges and fills (3:1); a text has its -text ink."""
    fill = re.compile(r'(?<![-\w])color:\s*var\(--(?:warning|success|danger|accent)\s*[,)]')
    files = [*(UI / 'css').glob('*.css'), *(UI / 'js').glob('*.js'), *(UI / 'templates').glob('*.html')]
    assert [f'{f.name}:{n}' for f in files for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1)
            if fill.search(line)] == []


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('field', ['.input', '.form-input', '.form-select', '.find-search input', '.st-search'])
def test_the_edge_of_a_field_can_be_seen(theme, field):
    edge = _decl(field, 'border').removeprefix('1px solid ')
    for ground in (CARD, PAGE):
        assert contrast(edge, theme, ground) >= 3, ground


@pytest.mark.parametrize('theme', THEMES)
def test_a_switch_says_on_and_off(theme):
    rail, on = '.toggle-slider', '.toggle-switch input:checked + .toggle-slider'
    assert contrast(_decl(rail, 'border').removeprefix('1px solid '), theme, CARD) >= 3
    assert contrast(_decl(rail + ':before', 'background-color'), theme, _decl(rail, 'background-color')) >= 3
    assert contrast(_decl(on, 'background-color'), theme, CARD) >= 3
    assert contrast(_decl(on + ':before', 'background-color'), theme, _decl(on, 'background-color')) >= 3
    assert contrast(_decl('.wiz-switch::after', 'background'), theme, _decl('.wiz-switch', 'background')) >= 3


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('level', ['ok', 'warn', 'error', 'off', 'info'])
def test_a_status_dot_can_be_seen(theme, level):
    assert contrast(_decl(f'.st-c-{level}', '--st-c'), theme, CARD) >= 3


LATE = ['.energy-overview.eo-late', 'body.ws-stale #dashboardGrid', 'body.ws-stale #deviceSections',
        'body.fleet-stale #fleetView', 'body.fleet-stale #siteStrip', 'body.ws-stale .dashboard-table-container',
        '.fleet-row[data-disabled="1"]', '.not-live']


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('where', LATE)
def test_a_value_that_is_not_live_stays_readable(theme, where):
    """Its ink goes one step down; the group is never faded (0.55 made a label 2.3:1)."""
    assert contrast(_decl(where, 'color'), theme, CARD) >= 4.5
    assert contrast(_decl(where, '--text-primary'), theme, CARD) >= 4.5
    faded = [s for _, sels, d in RULES for s in sels if s.startswith(where) and float(d.get('opacity', 1)) < 1]
    assert faded == []


def test_no_script_fades_a_text():
    faded = re.compile(r'style="[^"]*opacity:\s*0?\.\d')
    assert [f'{f.name}:{n}' for f in (UI / 'js').glob('*.js') if f.name != 'app-vmeters.js'      # its two are noted for that page's lot
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1) if faded.search(line)] == []


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('button', ['.site-card-edit', '.widget-edit-btn', '.fleet-pin'])
def test_the_buttons_of_a_card_are_seen_without_a_mouse(theme, button):
    assert contrast(_decl(button, 'color'), theme, CARD) >= 3
    assert [d['opacity'] for _, sels, d in RULES for s in sels if s.startswith(button) and 'opacity' in d] == []


def _px(value):
    return float(re.fullmatch(r'([\d.]+)px', TOKENS['dark'].get(value[4:-1], value) if value.startswith('var(') else value)[1])


TOUCH = '(max-width: 768px), (pointer: coarse)'


def _touch(prop):
    """{selector: px} of the one block that sizes what a finger aims at."""
    return {s: _px(d[prop]) for m, sels, d in RULES if m == TOUCH and prop in d for sel in sels
            for s in (_split(sel[4:-1]) if sel.startswith(':is(') and sel.endswith(')') else [sel])}


@pytest.mark.parametrize('control', ['.btn', '.btn-sm', '.btn-action', '.input', '.form-input', '.form-select', '.modal-close',
                                     '.config-main-tab', '.config-tab', '.component-toggle', '.st-tab', '.seg-btn', '.st-seg button', '.st-search',
                                     '.find-search input', '.find-chip', '.nav-disclosure', '.lang-select', '.theme-toggle',
                                     '.logout-btn', '.monitor-item', '.monitor-category-header', '.hint-banner-dismiss',
                                     '.fleet-pin', '.site-card-edit', '.widget-edit-btn', 'summary',
                                     'label:has(> :is(input[type="checkbox"], input[type="radio"])):not(.toggle-switch, [class*="qe-"])'])
def test_a_finger_has_44_px(control):
    assert _touch('min-height')[control] >= 44


@pytest.mark.parametrize('icon', ['.btn', '.btn-action', '.modal-close', '.toast-close', '.lang-select', '.theme-toggle', '.logout-btn',
                                  '.hint-banner-dismiss', '.fleet-pin', '.site-card-edit', '.widget-edit-btn'])
def test_a_button_that_is_only_an_icon_is_as_wide(icon):
    assert _touch('min-width')[icon] >= 44


def test_the_touch_sizes_come_last_and_nobody_else_sets_a_smaller_one():
    assert SHEETS[-1] == 'touch.css'
    forty = [(s, d['min-height']) for m, sels, d in RULES if 'max-width' in m and m != TOUCH for s in sels
             if re.fullmatch(r'(3\d|4[0-3])px', d.get('min-height', '')) and not re.search(r'\.q[aem]-', s)]
    assert forty == [('.nav-disclosure', '36px')]         # a narrow desktop window; a finger's is 44


@pytest.mark.parametrize('strip', ['.config-main-tabs', '.st-tabs', '.outputs-nav'])
def test_a_strip_of_tabs_wraps_and_is_never_cut_off(strip):
    flow = [(m, d) for m, sels, d in RULES if strip in sels or any(re.search(r'\.dtabs$', s) for s in sels if strip == '.config-main-tabs')]
    assert any(d.get('flex-wrap') == 'wrap' for _, d in flow)
    assert not [d for _, d in flow if d.get('flex-wrap') == 'nowrap' or 'overflow-x' in d]


def test_the_folded_menu_starts_at_its_top():
    """Centred, a menu taller than its box hides its first entry above the scroll."""
    menu = '.nav-group .nav-tabs'
    assert _decl(menu, 'justify-content', 'max-width: 1279px') == 'flex-start'
    assert 'dvh' in _decl(menu, 'max-height', 'max-width: 1279px')


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('fill', ['--accent', '--accent-hover', '--success', '--warning', '--danger'])
def test_the_ink_on_a_fill_is_read(theme, fill):
    assert contrast('var(--on-accent)', theme, f'var({fill})') >= 4.5


@pytest.mark.parametrize('pill', ['.sink-pill.warn', '.sink-pill.bad'])
@pytest.mark.parametrize('theme', THEMES)
def test_a_filled_pill_is_read(theme, pill):
    assert contrast(_decl(pill, 'color'), theme, _decl(pill, 'background')) >= 4.5


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('ground', ['--bg-primary', '--bg-secondary', '--bg-tertiary'])
@pytest.mark.parametrize('ink', ['--text-primary', '--text-secondary', '--text-tertiary', '--accent-text', '--success-text', '--warning-text', '--danger-text'])
def test_every_ink_is_read_on_every_ground(theme, ground, ink):
    assert contrast(f'var({ink})', theme, f'var({ground})') >= 4.5


@pytest.mark.parametrize('theme, scheme', [('dark', 'dark'), ('light', 'light')])
def test_what_the_browser_draws_follows_the_theme(theme, scheme):
    """Without it the scrollbars, date pickers and open lists are drawn for a white page: a wide white
    bar beside every dark page (LOOK-1). Browser tests hide scrollbars, so no picture showed it."""
    assert _decl(':root' if theme == 'dark' else ':root[data-theme="light"]', 'color-scheme') == scheme
    assert contrast('var(--scroll-thumb)', theme, PAGE) >= 2
    assert _decl('*', 'scrollbar-width') == 'thin' and _decl('.content', 'scrollbar-gutter') == 'stable'


def test_the_icon_picker_fits_a_finger():
    for part in ('.qe-color', '.qe-icon'):
        for side in ('width', 'height'):
            assert _px(_decl(part, side, 'pointer: coarse')) >= 44


def test_a_table_loses_its_second_column_only_in_the_update_dialog():
    """UI-SCAN-UNIT-1: on a phone the scan's list lost its Unit, the units' list its name."""
    hid = [s for m, sels, d in RULES for s in sels if 'nth-child(2)' in s and 'tplu-table' in s and d.get('display') == 'none']
    assert hid and all(s.startswith('#tplUpdateModal ') for s in hid), hid


def test_an_action_nobody_can_press_does_not_look_live():
    assert 'dashed' in _decl('.qa-tile.qa-shut', 'border')
