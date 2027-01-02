// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The layout holds on every page, at every width, in both languages.
 *
 * Walks the pages at 390, 600, 820, 1024, 1280, 1440 and 1920 px in Romanian
 * and English, long device and rule names included, and fails on:
 *   page wider than the screen · a control off the screen · controls that cover
 *   each other · text squeezed or cut without a title · a row far taller than
 *   its text · buttons of one row with different heights · cards that touch ·
 *   text under 12 px · a frame drawn on a focused heading · the buttons of sequence
 *   and template cards in different places.
 * The header is measured apart, every 20 px from 600 to 1500.
 *
 *   MBG_URL=http://127.0.0.1:18881 CHROMIUM_PATH=<chrome> node layout_e2e.mjs
 *   LAYOUT_PAGES=devices,rules LAYOUT_LANGS=ro LAYOUT_WIDTHS=820   a part of it
 *   LAYOUT_SHOTS=1   a picture of every page into $SHOTS_DIR
 *   LAYOUT_SEED=0    adds nothing (a gateway that is not a throwaway)
 */
import { chromium } from 'playwright';
import fs from 'node:fs';
import { appReady } from './lib/nav.mjs';

const BASE = (process.env.MBG_URL || 'http://127.0.0.1:18881').replace(/\/$/, '');
const list = (k, d) => (process.env[k] ? process.env[k].split(',') : d);
const WIDTHS = list('LAYOUT_WIDTHS', ['390', '600', '820', '1024', '1280', '1440', '1920']).map(Number);
const LANGS = list('LAYOUT_LANGS', ['ro', 'en']);
const ONLY_PAGES = list('LAYOUT_PAGES', null);
const SHOTS = process.env.LAYOUT_SHOTS ? (process.env.SHOTS_DIR || process.env.OUT || '/tmp') : null;
const THEME = process.env.LAYOUT_THEME || 'light';
let bad = 0, good = 0;
const kinds = {};
const check = (n, ok, e) => { ok ? good++ : bad++; console.log((ok ? 'PASS ' : 'FAIL ') + n + (e && !ok ? ' — ' + JSON.stringify(e) : '')); };

/* runs in the page: every fault of what is shown now */
const audit = () => {
  const out = [], W = innerWidth, seen = new Set();
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && +s.opacity > 0.05 && !e.closest('.sr-only, [inert]')
      && e.checkVisibility(); };     // a closed <details> keeps the boxes of what it hides
  const name = e => (e.id ? '#' + e.id : e.tagName.toLowerCase() + [...e.classList].slice(0, 3).map(c => '.' + c).join(''));
  const say = (kind, e, extra) => { const k = kind + name(e) + (e.parentElement?.className || ''); if (seen.has(k)) return; seen.add(k);
    const r = e.getBoundingClientRect();
    out.push({ kind, el: name(e), text: (e.innerText || e.value || '').trim().replace(/\s+/g, ' ').slice(0, 50), box: [r.left, r.top, r.width, r.height].map(Math.round), extra }); };
  const root = document.querySelector('.window') || document.body, mc = document.getElementById('mainContent');
  const scroller = e => { for (let p = e.parentElement; p; p = p.parentElement) if (/(auto|scroll)/.test(getComputedStyle(p).overflowX) && p.scrollWidth > p.clientWidth + 1 && p !== mc) return p; return null; };
  if (document.documentElement.scrollWidth > W + 1) say('page wider than the screen', document.documentElement, document.documentElement.scrollWidth - W);
  if (document.documentElement.scrollHeight > innerHeight + 1) say('page taller than the screen: a second scrollbar', document.documentElement, document.documentElement.scrollHeight - innerHeight);
  const foot = document.querySelector('.statusbar')?.getBoundingClientRect();
  if (foot && (foot.bottom > innerHeight + 1 || foot.height < 10)) say('status line off the screen', document.querySelector('.statusbar'), Math.round(foot.bottom - innerHeight));
  if (mc.scrollWidth > mc.clientWidth + 1) say('content wider than the screen', mc, mc.scrollWidth - mc.clientWidth);
  const all = [...root.querySelectorAll('*')].filter(e => !e.closest('svg, canvas, .cbx-pop') && vis(e));
  for (const e of all) {
    const s = getComputedStyle(e), r = e.getBoundingClientRect();
    const own = [...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim());
    if (own) {
      const cutX = /hidden|clip/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 2;
      if (cutX && !e.closest('[title]')) say('text cut without a title', e, e.scrollWidth - e.clientWidth);
      if (s.overflowX === 'visible' && s.display !== 'inline' && e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 3) say('text out of its box', e, e.scrollWidth - e.clientWidth);
      const chars = e.innerText.trim().length;
      const lines = document.createRange(); lines.selectNodeContents(e);        // its own height: a cell is as tall as its row
      if (chars > 8 && r.width < 48 && lines.getBoundingClientRect().height > 70) say('text squeezed', e, chars);
      if (parseFloat(s.fontSize) > 0 && parseFloat(s.fontSize) < 11.9 && !/^(SUP|SUB)$/.test(e.tagName)) say('text under 12 px', e, s.fontSize);
    }
    if (e.tagName === 'INPUT' && /text|search/.test(e.type) && e.value && e.scrollWidth > e.clientWidth + 2 && !e.closest('[title]')) say('value cut without a title', e, e.scrollWidth - e.clientWidth);
    if (e.matches('tr, .device-row, .fleet-row, .fleet-attn-item, .st-issue, .hist-item')) {
      const txt = e.textContent.trim().replace(/\s+/g, ' ').length, lines = e.innerText.trim().split(/\n+/).length;
      const ideal = Math.max(Math.ceil(txt * 6.6 / r.width) * 18 + 40, lines * 9 + 20);
      if (r.height > 110 && r.height > 2.4 * ideal) say('row far taller than its text', e, Math.round(r.height) + ' px for ' + ideal);
    }
    if (/flex/.test(s.display) && s.flexDirection === 'row') {
      const c = [...e.children].map(x => (x.matches('.cbx') && x.querySelector('.cbx-input')) || x)      // a picker: its field
        .filter(x => vis(x) && x.matches('button, .btn, .input, .form-input, .form-select, select')), h = {};
      c.forEach(x => { const q = x.getBoundingClientRect(); (h[Math.round((q.top + q.height / 2) / 12)] ||= []).push(Math.round(q.height)); });
      for (const v of Object.values(h)) if (Math.max(...v) - Math.min(...v) > 3) { say('one row, different heights', e, v.join('/')); break; }
    }
    if (e.matches('.settings-card, .device-row') && e.nextElementSibling?.matches('.settings-card, .device-row') && vis(e.nextElementSibling)) {
      const n = e.nextElementSibling.getBoundingClientRect(), gap = n.top - r.bottom;
      if (n.left < r.right - 1 && gap > -1 && gap < 4) say('cards touch', e, Math.round(gap));
    }
  }
  const act = all.filter(e => e.matches('button, a[href], input, select, textarea, .logo'));
  for (const e of act) {
    const r = e.getBoundingClientRect();
    if ((r.right > W + 1 || r.left < -1) && !scroller(e) && getComputedStyle(e).position !== 'fixed') { say('control off the screen', e, Math.round(r.right - W)); continue; }
    if (e.disabled || getComputedStyle(e).pointerEvents === 'none') continue;
    // its centre and its two ends belong to it
    for (const k of e.matches('.logo') ? [0.1, 0.5, 0.9] : [0.15, 0.5, 0.85]) {
      const x = r.left + r.width * k, y = r.top + r.height / 2;
      if (x < 0 || x > W || y < 0 || y > innerHeight) continue;
      const at = document.elementFromPoint(x, y);
      if (!at || e.contains(at) || at.contains(e) || at.closest('label')?.contains(e) || e.closest('label')?.contains(at)) continue;
      const over = at.closest('button, a[href], input, select, .logo');
      if (over && !over.matches('.cbx-btn, .fleet-pin, .site-card-edit') && !scroller(e)) { say('controls cover each other', e, name(over)); break; }
    }
  }
  const spots = new Set([...root.querySelectorAll('.card-head, .tm-card, #tmDevMaps .settings-card-body')].filter(vis).map(h => {
    const a = h.querySelector('.header-actions, .tm-acts') || h.lastElementChild, t = h.firstElementChild; if (!a || a === t) return '';
    const hr = h.getBoundingClientRect(), ar = a.getBoundingClientRect(), tr = t.getBoundingClientRect();
    return ar.top >= tr.bottom - 2 ? 'under' : 'right ' + (hr.right - ar.right < 40); }).filter(Boolean));
  if (spots.size > 1) out.push({ kind: 'buttons not in one place', extra: [...spots] });
  const f = document.activeElement;
  if (f && /^H[1-6]$/.test(f.tagName) && getComputedStyle(f).outlineStyle !== 'none') say('a frame on a focused heading', f, getComputedStyle(f).outline);
  return out;
};

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
async function open(lang) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: THEME });
  await ctx.addInitScript(([l, t]) => { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', t); }, [lang, THEME]);
  if (process.env.MBG_PASS) await ctx.request.post(BASE + '/api/auth/login', { data: { username: process.env.MBG_USER || 'admin', password: process.env.MBG_PASS } });
  const page = await ctx.newPage(); page.setDefaultTimeout(30000);
  await page.goto(BASE + '/'); await appReady(page); await page.waitForTimeout(1500);
  return { ctx, page };
}

try {
  const { ctx: c0, page: p0 } = await open('en');
  const get = async u => { const r = await c0.request.get(BASE + u); return r.ok() ? r.json() : {}; };
  if (process.env.LAYOUT_SEED !== '0') {
    // names as long as people give them
    for (const [i, n] of ['Fronius Smart Meter 65A-3 (technical room, second floor, feeder 12)', 'Contor consum general tablou electric principal corp B',
      'Samsung DVM-S heat pump outdoor unit north facade'].entries()) {
      await c0.request.post(BASE + '/api/devices', { data: { id: 'layout-long-identifier-' + i, name: n, template: ['eastron_sdm630', 'eastron_sdm120', 'janitza_umg512_pro'][i], enabled: i === 2,
        connection: { protocol: 'tcp', host: '127.0.0.1', port: 15590 + i, unit_id: 1 } } });
    }
    const rule = ((await get('/api/rules')).rules || [])[0];
    const full = rule && await get('/api/rules/' + encodeURIComponent(rule.id));
    if (rule) {
      const r = await c0.request.put(BASE + '/api/rules/' + encodeURIComponent(rule.id),
        { data: { ...(full.rule || full.definition || full), label: 'Limit the feed-in of the inverters while the battery is full and the grid voltage rises above its band' } });
      if (!r.ok()) console.log('note: the rule keeps its short name (' + r.status() + ')');
    }
  }
  const devs = (await get('/api/devices')).devices || [], eps = (await get('/api/endpoints')).endpoints || [];
  check('there are devices to lay out', devs.length > 3, devs.length);
  const tabs = await p0.evaluate(() => [...new Set([...document.querySelectorAll('[data-cfgtab]')].map(x => x.dataset.cfgtab))]);

  const byTpl = new Map(); devs.forEach(d => { if (!byTpl.has(d.template)) byTpl.set(d.template, d.id); });
  const some = [...new Set([...devs.filter(d => d.id.startsWith('layout-')).slice(0, 1).map(d => d.id), ...byTpl.values()])].slice(0, 5);
  // the tabs of one with long names and of one that takes commands
  let cmd = null;
  for (const d of devs) if (!cmd && ((await get('/api/devices/' + encodeURIComponent(d.id) + '/commands')).commands || []).length) cmd = d.id;
  const withTabs = [...new Set([some[0], cmd].filter(Boolean))];
  let pages = ['dashboard', 'actions', 'devices', 'vmeters', 'vbms', 'drm', 'points', 'check', 'rules', 'templates', 'energy', 'history', 'alarms', 'diagnostics', 'status',
    ...tabs.map(t => 'config/' + t), ...eps.map(e => 'installations/' + encodeURIComponent(e.id)),
    ...some.map(d => 'devices/' + encodeURIComponent(d)), ...withTabs.flatMap(d => ['measurements', 'commands', 'logs', 'diagnostics'].map(t => 'devices/' + encodeURIComponent(d) + '/' + t))];
  // a rule's page has its address, one for each of its tabs (ADR-0088)
  const ruleIds = ((await get('/api/rules')).rules || []).slice(0, 1).map(r => encodeURIComponent(r.id));
  pages.push('sequences', ...ruleIds.flatMap(id => ['', '/history', '/logic', '/versions'].map(t => 'rules/' + id + t)));
  await c0.close();
  if (ONLY_PAGES) pages = pages.filter(p => ONLY_PAGES.some(o => p === o || (o.endsWith('*') && p.startsWith(o.slice(0, -1)))));

  for (const lang of LANGS) {
    const { ctx, page } = await open(lang);
    if (!ONLY_PAGES || ONLY_PAGES.includes('header')) {
      const broken = [];
      for (let w = 600; w <= 1500; w += 20) {
        await page.setViewportSize({ width: w, height: 900 }); await page.waitForTimeout(40);
        const h = await page.evaluate(() => {
          app._signSet({ errors: 120, warnings: 3, alarmsKnown: true }, true);           // the widest it gets: 99+
          const parts = [...document.querySelectorAll('.titlebar :is(.logo, .nav-disclosure, #mainNav > .nav-tab, .nav-submenu-btn, .status-sign, .lang-select, .theme-toggle, .logout-btn)')]
            .filter(e => e.offsetWidth).map(e => ({ n: e.id || e.className, r: e.getBoundingClientRect() }));
          const hit = [];
          parts.forEach((a, i) => { if (a.r.left < 0 || a.r.right > innerWidth) hit.push(a.n + ' off the screen');
            parts.slice(i + 1).forEach(b => { if (a.r.left < b.r.right - 1 && b.r.left < a.r.right - 1 && a.r.top < b.r.bottom - 1 && b.r.top < a.r.bottom - 1) hit.push(a.n + ' × ' + b.n); }); });
          return { hit, height: document.querySelector('.titlebar').offsetHeight };
        });
        if (h.hit.length || h.height > (w <= 768 ? 56 : 112)) broken.push([w, h.height, h.hit.slice(0, 2)]);
      }
      check(lang + ' the header: nothing over another, 600 to 1500 px', !broken.length, { widths: broken.map(b => b[0]).join(' '), first: broken[0] });
      await page.setViewportSize({ width: 390, height: 844 }); await page.waitForTimeout(100);
      const hh = await page.evaluate(() => document.querySelector('.titlebar').offsetHeight);
      check(lang + ' the header on a phone: one row', hh === 56, hh);
    }
    for (const p of pages) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.evaluate(h => { location.hash = h; }, '#/' + p);
      await page.waitForTimeout(1300);
      if (p === 'rules') for (const shut = page.locator('.rl-fold[aria-expanded="false"]'); await shut.count();) await shut.first().click();   // the folded ones too
      for (const w of WIDTHS) {
        await page.setViewportSize({ width: w, height: 900 }); await page.waitForTimeout(120);
        const H = await page.evaluate(() => { const m = document.getElementById('mainContent'); return Math.min(9000, Math.max(900, innerHeight - m.clientHeight + m.scrollHeight)); });
        await page.setViewportSize({ width: w, height: H }); await page.waitForTimeout(180);
        await page.evaluate(() => { document.getElementById('mainContent').scrollTop = 0; document.querySelectorAll('.toast').forEach(t => t.remove()); });
        const faults = await page.evaluate(audit);
        faults.forEach(f => { kinds[f.kind] = (kinds[f.kind] || 0) + 1; });
        if (SHOTS) await page.screenshot({ path: SHOTS + '/' + [String(w).padStart(4, '0'), THEME, lang, p.replace(/[^\w-]+/g, '-')].join('_') + '.png' });
        check([lang, w, p].join(' '), !faults.length, faults.slice(0, 6));
      }
    }
    await ctx.close();
  }
} catch (e) { check('ran to its end', false, String(e).slice(0, 300)); }
finally {
  await browser.close();
  if (SHOTS) fs.writeFileSync(SHOTS + '/faults.json', JSON.stringify(kinds, null, 1));
  console.log('\n' + good + '/' + (good + bad) + ' passed' + (bad ? ' · faults ' + JSON.stringify(kinds) : ''));
  process.exit(bad ? 1 : 0);
}
