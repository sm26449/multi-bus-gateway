// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The whole interface under the settings a Windows computer may have: animations off, a contrast theme,
 * zoom 125 % and 150 % on a 1366 px laptop, a touch screen; and a phone. Every page, every menu and the
 * usual dialogs: what is opened is on the screen, inside the window and takes a click; the main buttons too;
 * nothing makes the page scroll sideways. In high contrast: the open tab, a switch that is on and the
 * place of the keyboard can still be told.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 [ONLY=contrast] [SHOTS=dir] node tools/e2e/windows_settings_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18095', SHOTS = process.env.SHOTS, ONLY = (process.env.ONLY || '').split(',').filter(Boolean);
const SETTINGS = {
  motion: { viewport: { width: 1366, height: 768 }, reducedMotion: 'reduce' },
  contrast: { viewport: { width: 1366, height: 768 }, forcedColors: 'active' },
  zoom125: { viewport: { width: 1093, height: 614 }, deviceScaleFactor: 1.25 },
  zoom150: { viewport: { width: 911, height: 512 }, deviceScaleFactor: 1.5 },
  touch: { viewport: { width: 1366, height: 768 }, hasTouch: true },
  phone: { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce' },
};
const DIALOGS = {
  devices: ['openAddDevice()', 'openEndpointModal()', 'openBridgeModal()', 'openDiscoverModal()', 'openBridgesDiscover()'],
  rules: ["openRuleModal('')", "openSequenceModal('')", 'openRulesImport()'],
  templates: ['openTplEditor()', 'openTemplateEditor(null)', 'openCsvImport(true)'],
  vmeters: ['openAddInstanceModal()'],
  vbms: ['openVbmsModal()'],
  dashboard: ['openCustomizeDashModal()', 'openOverviewSetup()', 'openPlantWizard()'],
  actions: ['openQuickActions(true)'],
  config: ['openRestoreDialog()', 'openRawConfigModal()'],
};
let ok = 0, bad = 0;
const check = (name, cond, extra = '') => { if (cond) ok++; else { bad++; console.log(`FAIL ${name}${extra ? ' — ' + extra : ''}`); } };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

for (const [name, opts] of Object.entries(SETTINGS)) {
  if (ONLY.length && !ONLY.includes(name)) continue;
  const was = bad, had = ok;
  const ctx = await browser.newContext(opts);
  await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  const errs = [];
  page.on('pageerror', e => errs.push(String(e)));
  const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${n}.png` }); };
  // is it on the screen, whole, on top?
  const seen = (sel, o = {}) => page.evaluate(([s, o]) => {
    const el = typeof s === 'string' ? [...document.querySelectorAll(s)].find(x => x.offsetParent || getComputedStyle(x).position === 'fixed') : null;
    if (!el) return 'not on the page: ' + s;
    if (o.scroll) el.scrollIntoView({ block: 'center', inline: 'nearest' });
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return 'no size';
    if (r.left < -1 || r.right > innerWidth + 1 || r.top < -1 || r.bottom > innerHeight + 1) return `outside the window: ${[r.left, r.top, r.right, r.bottom].map(Math.round)} in ${innerWidth}x${innerHeight}`;
    for (const [x, y] of o.centre ? [[r.x + r.width / 2, r.y + r.height / 2]] : [[r.x + r.width / 2, r.y + Math.min(16, r.height / 2)], [r.x + r.width / 2, r.bottom - Math.min(12, r.height / 2)]]) {
      const e = document.elementFromPoint(x, y);
      if (!e || !(el.contains(e) || e.contains(el) && e.closest('label') === el.closest('label') && e.closest('label'))) return `covered by ${e ? e.tagName + '.' + String(e.className).slice(0, 40) : 'nothing'}`;
    }
    if (Number(getComputedStyle(el).opacity) < 0.3) return 'transparent';
    return '';
  }, [sel, o]);
  const tag = async (loc, k) => { await loc.evaluate((e, k) => { document.querySelectorAll('[data-t-now]').forEach(x => x.removeAttribute('data-t-now')); e.dataset.tNow = k; }, k); return `[data-t-now="${k}"]`; };

  await page.goto(BASE + '/');
  await appReady(page);
  await page.waitForTimeout(1200);
  const later = page.locator('button:has-text("Later")');
  if (await later.count()) await later.first().click().catch(() => {});
  const pages = await page.evaluate(() => window.app._ROUTE_PAGES);

  const inMenu = !await page.locator('#langSelect').isVisible();          // a phone: both are in the menu
  if (inMenu) await page.click('#navDisclosure');
  for (const id of ['langSelect', 'themeToggle']) { if (inMenu) await page.locator('#' + id).scrollIntoViewIfNeeded(); const why = await seen('#' + id, { centre: true }); check(`${name}: ${id}`, !why, why); }
  if (inMenu) await page.click('#navDisclosure');

  // ── the menus at the top, by the pointer
  const fold = page.locator('#navDisclosure');
  if (await fold.isVisible()) { await fold.click(); check(`${name}: the menu opens`, !(await seen('#mainNav', { centre: true })), await seen('#mainNav', { centre: true })); await shot('nav'); await fold.click(); }
  else for (const id of ['navData', 'navAssets', 'navSys']) {
    await page.click('#' + id);
    const why = await seen(`#${id}Menu`);
    check(`${name}: menu ${id}`, !why, why);
    if (id === 'navSys') await shot('nav');
    await page.keyboard.press('Escape');
  }

  const visit = async (hash, label) => {
    await page.goto(`${BASE}/#/${hash}`);
    await page.waitForTimeout(700);
    await shot(label);
    const side = await page.evaluate(() => { const m = document.getElementById('mainContent'); return Math.max(document.documentElement.scrollWidth - innerWidth, m.scrollWidth - m.clientWidth); });
    check(`${name}: ${label} does not scroll sideways`, side <= 1, side + ' px');
    // the main buttons
    const btns = page.locator('#mainContent .btn-primary:visible, #mainContent .section-header .btn:visible');
    for (let i = 0, n = Math.min(await btns.count(), 14); i < n; i++) {
      const b = btns.nth(i), what = (await b.innerText().catch(() => '')).trim() || await b.getAttribute('aria-label').catch(() => '');
      const why = await seen(await tag(b, 'b' + i), { scroll: true, centre: true });
      check(`${name}: ${label}, button "${what}"`, !why, why);
    }
    // every menu of the page (the first three of a list of the same kind)
    const menus = page.locator('#mainContent [aria-haspopup="menu"]:visible');
    for (let i = 0, n = Math.min(await menus.count(), 4); i < n; i++) {
      const m = menus.nth(i), sel = await tag(m, 'm' + i);
      await m.scrollIntoViewIfNeeded();
      await m.click();
      await page.waitForTimeout(120);
      const id = await page.locator(sel).getAttribute('aria-controls');
      const why = await seen(`#${CSS_escape(id)}`);
      check(`${name}: ${label}, menu ${id}`, !why, why);
      if (!i) await shot(label + '-menu');
      await page.keyboard.press('Escape');
      check(`${name}: ${label}, menu ${id} closes`, await page.locator(`#${CSS_escape(id)}`).isHidden());
    }
  };
  const CSS_escape = s => String(s).replace(/[^\w-]/g, c => '\\' + c);
  const dialogs = async key => {
    for (const call of DIALOGS[key] || []) {
      const label = call.split('(')[0];
      await page.evaluate(c => { Function('return window.app.' + c)(); }, call).catch(() => {});
      const open = await page.waitForSelector('.modal.active .modal-content', { timeout: 6000 }).catch(() => null);
      check(`${name}: ${label} opens`, !!open);
      if (!open) continue;
      await page.waitForTimeout(500);
      const why = await seen('.modal.active .modal-content', { centre: true });
      check(`${name}: ${label} is inside the window`, !why, why);
      for (const part of ['.modal-header .modal-close', '.modal-footer .btn-primary']) {
        if (!(await page.locator(`.modal.active ${part}`).locator('visible=true').count())) continue;
        const w = await seen(`.modal.active ${part}`, { centre: true });
        check(`${name}: ${label}, ${part.split(' ')[1]}`, !w, w);
      }
      const wide = await page.evaluate(() => { const b = document.querySelector('.modal.active .modal-body'); return b ? b.scrollWidth - b.clientWidth : 0; });
      check(`${name}: ${label} does not scroll sideways`, wide <= 1, wide + ' px');
      await shot('dlg-' + label);
      await page.evaluate(() => document.querySelectorAll('.modal.active').forEach(m => { m._userEdited = m._pressed = m._staged = false; window.app.closeModal(m.id); }));
      await page.waitForTimeout(150);
    }
  };

  for (const p of pages) {
    try { await visit(p, p); await dialogs(p); } catch (e) { check(`${name}: ${p}`, false, e.message.split('\n')[0]); }
  }
  for (const tab of await page.$$eval('#configSubtabs [data-cfgtab]', l => l.filter(b => !b.hidden).map(b => b.dataset.cfgtab))) {
    try { await visit('config/' + tab, 'config-' + tab); } catch (e) { check(`${name}: config/${tab}`, false, e.message.split('\n')[0]); }
  }
  const [dev, rule] = await page.evaluate(async () => [window.app._devices?.find(d => !d.component_of)?.id, (await (await fetch('/api/rules')).json()).rules?.[0]?.id]);
  try {
    if (dev) { await visit('devices/' + dev, 'device'); await page.evaluate(id => window.app.openDeviceEdit(id), dev); await page.waitForTimeout(900); await shot('device-edit');
      const w = await seen('.modal.active .modal-content, .dev-shell', { centre: true }); check(`${name}: Edit device`, !w, w);
      await page.evaluate(() => document.querySelectorAll('.modal.active').forEach(m => { m._userEdited = m._pressed = false; window.app.closeModal(m.id); })); }
    if (rule) await visit('rules/' + rule, 'rule');
  } catch (e) { check(`${name}: a device, a rule`, false, e.message.split('\n')[0]); }

  if (opts.forcedColors) {
    const look = (sel, props, pseudo) => page.evaluate(([s, props, pseudo]) => { const e = [...document.querySelectorAll(s)].find(x => x.offsetParent); if (!e) return null; const c = getComputedStyle(e, pseudo || undefined); return props.map(p => c[p]).join('|'); }, [sel, props, pseudo]);
    await page.goto(BASE + '/#/config/mqtt');
    await page.waitForTimeout(600);
    const tabOn = await look('#configSubtabs .config-main-tab.active', ['backgroundColor']), tabOff = await look('#configSubtabs .config-main-tab:not(.active)', ['backgroundColor']);
    check('contrast: the open tab of Settings', tabOn && tabOn !== tabOff, `${tabOn} / ${tabOff}`);
    const nav = await look('#mainNav .nav-tab.active', ['backgroundColor']), navOff = await look('#mainNav > .nav-tab:not(.active)', ['backgroundColor']);
    const open = await page.evaluate(() => { window.location.hash = '#/rules'; return new Promise(r => setTimeout(r, 500)); }).then(() => Promise.all([look('#mainNav > .nav-tab[aria-current="page"]', ['backgroundColor']), look('#mainNav > .nav-tab:not([aria-current="page"])', ['backgroundColor'])]));
    check('contrast: the open page in the menu', open[0] && open[0] !== open[1], open.join(' / ') + ' ' + nav + navOff);
    await page.goto(BASE + '/#/config/mqtt');
    await page.waitForTimeout(600);
    const sw = await page.evaluate(() => { const i = [...document.querySelectorAll('.toggle-switch input')].find(x => x.closest('.toggle-switch').offsetParent), s = i.closest('.toggle-switch').querySelector('.toggle-slider'), get = () => getComputedStyle(s).backgroundColor + '|' + getComputedStyle(s, '::before').backgroundColor;
      s.style.transition = 'none'; const was = i.checked; i.checked = true; const on = get(); i.checked = false; const off = get(); i.checked = was; return { on, off, border: getComputedStyle(s).borderTopWidth, knob: off.split('|')[1] !== off.split('|')[0] }; });
    check('contrast: a switch that is on is told from one that is off', sw.on !== sw.off && parseFloat(sw.border) >= 1 && sw.knob, JSON.stringify(sw));
    await page.keyboard.press('Tab');
    const ring = async () => page.evaluate(() => { const e = document.activeElement, c = getComputedStyle(e); return { what: e.tagName + '.' + e.className, w: parseFloat(c.outlineWidth), s: c.outlineStyle }; });
    const rings = [];
    for (let i = 0; i < 25; i++) { await page.keyboard.press('Tab'); await page.waitForTimeout(350); const r = await ring();   // (the ring fades in)
      if (!(r.w >= 2 && r.s !== 'none') && !/toggle|INPUT/.test(r.what)) rings.push(r.what); }
    check('contrast: where the keyboard is, always drawn', !rings.length, [...new Set(rings)].join(', '));
    const border = await look('.settings-card .btn-primary', ['borderTopWidth', 'borderTopStyle']);
    check('contrast: a button has an edge', border && !/^0px|none/.test(border), border);
  }
  check(`${name}: no script error`, !errs.length, [...new Set(errs)].join(' ; '));
  console.log(`${bad === was ? 'PASS' : 'FAIL'} ${name}: ${ok - had} passed, ${bad - was} failed`);
  await ctx.close();
}
await browser.close();
console.log(`${ok}/${ok + bad} passed`);
process.exit(bad ? 1 : 0);
