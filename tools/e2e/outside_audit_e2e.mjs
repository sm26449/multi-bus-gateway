// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The interface findings of the outside audit of 2027-01 that only a browser can show:
// the keyboard in a virtual meter's row (UI-11, UI-12), what a narrow screen cuts off
// (UI-13, UI-18), and the contrast of the tabs under "Edit" (UI-19).
//
//   tools/e2e/fixture_up.sh plant 18085 --writes
//   CHROMIUM_PATH=… MBG_URL=http://127.0.0.1:18085 node tools/e2e/outside_audit_e2e.mjs
// It makes a virtual meter that is off, with its template, and deletes both.
import { readFileSync } from 'fs';
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18085';
let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra !== '' ? ' — ' + JSON.stringify(extra).slice(0, 500) : ''));
};
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const open = async (hash, width = 1360, { lang, ...more } = {}) => {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: 'dark', ...more });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  page.errs = []; page.on('pageerror', e => page.errs.push(String(e)));
  if (lang) await page.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  await page.goto(BASE + '/' + hash);
  await appReady(page);
  return page;
};
// what sticks out of the page on the right, with what it is
const cut = (page, sel) => page.$$eval(sel, (els, w) => els.filter(e => e.offsetParent).map(e => [e.id || e.textContent.trim().slice(0, 30), Math.round(e.getBoundingClientRect().right)]).filter(([, r]) => r > w), page.viewportSize().width);

// the lowest contrast of the texts asked for
const contrast = l => Math.min(...l.map(e => {
  const rgb = s => (s.match(/[\d.]+/g) || [0, 0, 0, 0]).map(Number), lum = c => { const [r, g, b] = c.map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  let bg = [255, 255, 255]; const over = [];
  for (let x = e; x; x = x.parentElement) { const c = rgb(getComputedStyle(x).backgroundColor); if ((c[3] ?? 1) > 0) over.push(c); if ((c[3] ?? 1) === 1) break; }
  for (const c of over.reverse()) { const a = c[3] ?? 1; bg = bg.map((v, i) => v * (1 - a) + c[i] * a); }
  const a = lum(rgb(getComputedStyle(e).color).slice(0, 3)), b = lum(bg);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}));

const api = (await browser.newContext({ baseURL: BASE })).request;
const tpl = 'outside_audit';
const yaml = readFileSync(new URL('../../config/templates/em24_av53.yaml', import.meta.url), 'utf8').replace(/^(\s*)id:.*$/m, `$1id: ${tpl}`)
  .replace(/^(\s*)name:.*$/m, '$1name: Smart Meter (SunSpec 213 float), three phases, as the data manager reads it');
const got = await api.post('/api/virtual-meters/templates/import', { data: { yaml, overwrite: true } });
check('a template to look at', got.ok(), await got.text());
const made = await api.post('/api/virtual-meters', { data: { template: tpl, port: 1509, device: 'sunfield-meter-240', enabled: false } });
check('a virtual meter to look at', made.ok(), await made.text());
const switched = [];
try {
  const p = await open('#/vmeters');
  await p.route('**/api/virtual-meters/*/toggle*', r => { switched.push(r.request().url()); r.fulfill({ json: { ok: true } }); });
  const now = Date.now() / 1000;
  await p.route('**/api/virtual-meters/*/stats*', r => r.fulfill({ json: { total: 2, errors: 0, port: 1509, unit_id: 1, queries: [{ ts: now, fc: 3, addr: 40000, count: 2, resp: [1, 2] }, { ts: now + 1, fc: 3, addr: 40002, count: 2, resp: [3, 4] }] } }));
  const lead = p.locator('.vm-head-l').first();
  await lead.waitFor();

  // ── UI-11: a key on the switch is the switch's ──
  check('UI-11 the part that opens the row is a button and says closed', await lead.getAttribute('role') === 'button' && await lead.getAttribute('aria-expanded') === 'false');
  await lead.focus(); await p.keyboard.press('Enter');
  check('UI-11 Enter opens it', await lead.getAttribute('aria-expanded') === 'true');
  await p.keyboard.press('Space');
  check('UI-11 Space closes it', await lead.getAttribute('aria-expanded') === 'false');
  const sw = p.locator('.vm-acc-head input[type=checkbox]').first();
  await sw.focus(); await p.keyboard.press('Space');
  await p.waitForTimeout(300);
  check('UI-11 Space on the switch does not open the row', await lead.getAttribute('aria-expanded') === 'false');
  check('UI-11 and it reaches the switch', switched.length === 1 || await p.locator('.modal.active, dialog[open]').count() === 1, switched);
  await p.close();

  // ── UI-12: Decode can be seen when it has the focus ──
  const q = await open('#/vmeters');
  await q.route('**/api/virtual-meters/*/stats*', r => r.fulfill({ json: { total: 2, errors: 0, port: 1509, unit_id: 1, queries: [{ ts: now, fc: 3, addr: 40000, count: 2, resp: [1, 2] }, { ts: now + 1, fc: 3, addr: 40002, count: 2, resp: [3, 4] }] } }));
  await q.locator('.vm-head-l').first().click();
  await q.locator('.settings-card button', { hasText: /^\s*Logs\s*$/ }).first().click();
  const dec = q.locator('.vm-view').last();
  await dec.waitFor({ state: 'attached' });
  await q.mouse.move(0, 0);
  await dec.focus();
  await q.waitForTimeout(250);
  check('UI-12 the focused Decode is visible', await dec.evaluate(e => +getComputedStyle(e).opacity) === 1, await dec.evaluate(e => getComputedStyle(e).opacity));
  const named = await q.$$eval('.vm-view', l => l.map(e => e.getAttribute('aria-label')));
  check('UI-12 each has a name of its own', named.length === 2 && new Set(named).size === 2, named);
  await q.close();

  // ── UI-13 and UI-18: nothing is cut off at 390 and 320 ──
  for (const w of [390, 320]) {
    const v = await open('#/vmeters', w, { lang: 'ro', hasTouch: true });
    await v.locator('[data-vmtab="templates"]').click();
    await v.waitForTimeout(400);
    check(`UI-13 ${w}: every button of a template is on the screen`, (await cut(v, '#vmetersPage button')).length === 0, await cut(v, '#vmetersPage button'));
    await v.close();
    for (const [hash, sel] of [['#/history', '#historyPage'], ['#/monitor', '#monitorPage'], ['#/energy', '#energyPage']]) {
      const m = await open(hash, w, { lang: 'ro', hasTouch: true });
      await m.waitForTimeout(600);
      const own = `${sel} :is(button, select, input):not(.sr-only)`;
      check(`UI-18 ${w}: every control of ${hash} is on the screen`, (await cut(m, own)).length === 0 && await m.$$eval(own, l => l.filter(e => e.offsetParent).length) > 2, await cut(m, own));
      check(`UI-18 ${w}: and ${hash} does not scroll sideways`, await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), await m.evaluate(() => document.documentElement.scrollWidth));
      await m.close();
    }
  }

  // ── UI-19: the tabs under "Edit" can be read ──
  for (const colorScheme of ['dark', 'light']) {
    const d = await open('#/devices/sunfield-u1', 1360, { colorScheme });
    await d.locator('#deviceWsTabs').waitFor();
    await d.waitForTimeout(800);
    await d.evaluate(() => window.app.jumpToDeviceRegisters('sunfield-u1'));
    await d.evaluate(c => document.documentElement.setAttribute('data-theme', c), colorScheme);
    await d.locator('.ddv-editparts .seg-btn[aria-pressed="true"]').waitFor();
    await d.waitForTimeout(400);
    const worst = await d.$$eval('.ddv-editparts .seg-btn', contrast);
    check(`UI-19 ${colorScheme}: the tabs under Edit have a contrast of 4.5 or more`, worst >= 4.5, worst);
    await d.close();
  }

  // ── UI-QA-SHUT-1: an action nobody can press, without a login or an API key ──
  const act = (id, o) => ({ id, label: 'Limit ' + id, icon: 'sun', color: 'teal', group: '', dashboard: true, confirm: true, duration_s: 0, kind: 'device', type: 'button', problem: null, writes: [{ name: 'value', label: 'Limit', unit: '%', value: 60 }],
    target: { device: 'sunfield-u1', command: 'power_limit', params: { value: 60 } }, devices: ['Sunfield 1'], state: 'idle', sending: false, active: null, last: null, lease_s: 0, command: 'power_limit', command_label: 'Power limit', safe: null, version: '1', order: 0, ...o });
  for (const colorScheme of ['dark', 'light']) for (const w of [1360, 390]) {
    const d = await open('#/actions', w, { colorScheme, hasTouch: w < 600 });
    await d.evaluate(c => document.documentElement.setAttribute('data-theme', c), colorScheme);
    await d.route('**/api/quick-actions', r => r.fulfill({ json: { quick_actions: [act('a'), act('b', { type: 'switch', state: 'on', on: true })] } }));
    for (const [hash, host] of [['#/actions', '#quickActions'], ['#/dashboard', '#quickDash']]) {
      await d.evaluate(h => { location.hash = h; }, hash);
      await d.locator(host + ' .qa-tile').first().waitFor();
      await d.waitForTimeout(700);
      const at = `UI-QA-SHUT-1 ${colorScheme} ${w} ${hash}`;
      check(`${at}: nothing can be pressed, and the tiles do not look live`, await d.$$eval(host + ' .qa-tile', l => l.every(e => !e.querySelector('button:not(:disabled)') && getComputedStyle(e).borderTopStyle === 'dashed')));
      check(`${at}: why is read before them`, await d.$eval(host, e => !!(e.querySelector('[data-key="shut"]')?.compareDocumentPosition(e.querySelector('.qa-tile')) & 4)));
      const low = await d.$$eval(`${host} :is(.qa-name, .qa-line, .eo-note)`, contrast);
      check(`${at}: every text is 4.5:1`, low >= 4.5, low);
    }
    if (w < 600) {
      await d.evaluate(() => { location.hash = '#/actions'; });
      await d.evaluate(() => window.app.openQuickActions(true));
      await d.locator('.qe-icon').first().waitFor();
      const small = await d.$$eval('.qe-icon, .qe-color', l => l.map(e => e.getBoundingClientRect()).filter(r => r.width < 44 || r.height < 44).length);
      check(`UI-QE-TOUCH-1 ${colorScheme}: every icon and colour of the editor is 44 px for a finger`, small === 0, small);
    }
    await d.close();
  }
  // ── UI-VM-TABS-1: the tabs of the virtual meters page ──
  const vt = await open('#/vmeters', 390, { hasTouch: true });
  await vt.locator('.vm-head-l').first().click();
  await vt.locator('.vm-subtabs .config-tab').first().waitFor();
  check('UI-VM-TABS-1 44 px for a finger', await vt.$$eval('#vmetersPage .config-tab', l => l.length > 1 && l.every(e => e.getBoundingClientRect().height >= 44)));
  await vt.setViewportSize({ width: 320, height: 800 });
  const sw320 = await vt.$eval('.vm-acc-head .toggle-switch', e => [e.getBoundingClientRect().width, e.closest('.vm-acc').getBoundingClientRect().right - e.getBoundingClientRect().right]);
  check('UI-VM-TABS-1 320: the switch is whole and on its card', sw320[0] >= 44 && sw320[1] >= 8, sw320);
  await vt.close();
  const en = await open('#/energy', 390, { hasTouch: true });
  await en.locator('#energyMonth').waitFor();
  check('UI-ENERGY-MONTH-1 390: the month is read whole', await en.$eval('.energy-controls input[type="month"]', e => e.getBoundingClientRect().width) >= 200);
  await en.close();
} finally {
  const mine = ((await (await api.get('/api/virtual-meters')).json()).instances || []).filter(i => i.template === tpl);
  for (const i of mine) await api.delete('/api/virtual-meters/' + encodeURIComponent(i.id || tpl));
  await api.delete('/api/virtual-meters/template/' + tpl);
  await browser.close();
}
console.log(failed ? `${failed} of ${n} failed` : `all ${n} passed`);
process.exit(failed ? 1 : 0);
