/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
 */
// The energy overview on the dashboard (ADR-0067): offered, set up through the dialog on the real
// API, then its faces with values given to the page (the fixture reads nothing).
//   tools/e2e/fixture_up.sh plant 18085 && MBG_URL=http://127.0.0.1:18085 node tools/e2e/energy_overview_e2e.mjs
import { chromium } from 'playwright';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18085', SHOTS = process.env.SHOTS_DIR || '';
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const results = [];
const check = (name, ok, got) => { results.push({ ok: !!ok }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`); };
const role = (w, more = {}) => ({ state: 'ok', w, names: ['Some meter'], refs: [], age_s: 1, ...more });
const NOW = { configured: true, unsaid: [], roles: { solar: role(12400), grid: role(-3100), battery: role(2000, { soc: 63 }), load: { state: 'ok', w: 7300, calculated: true } },
  balance: { from: { solar: 12400, battery: 0, grid: 0 }, to: { load: 7300, battery: 2000, grid: 3100 }, difference: 0 } };
const TODAY = { roles: { solar: { energy: { kwh: 41.2 } }, grid: { energy_in: { kwh: 2.1 }, energy_out: { kwh: 18 } },
  battery: { energy_in: { kwh: 9 }, energy_out: { kwh: 4 } }, load: { energy: { kwh: 20.3, calculated: true } } } };
let page;
const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/eo-${n}.png` }); };
const open = async (opts = {}, now = null, today = TODAY) => {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...opts });
  page = await ctx.newPage(); page.setDefaultTimeout(15000);
  page.errors = [];
  page.on('pageerror', e => page.errors.push(String(e)));
  if (now) {
    await page.route('**/api/overview', r => r.fulfill({ json: page.now || now }));
    await page.route('**/api/overview/today', r => r.fulfill({ json: today }));
  }
  if (opts.lang) await page.addInitScript(l => localStorage.setItem('mbg-lang', l), opts.lang);
  if (opts.theme) await page.addInitScript(t => localStorage.setItem('mbg-theme', t), opts.theme);
  await page.goto(BASE + '/'); await page.waitForLoadState('networkidle');
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});
  return ctx;
};
try {
  // 1. not set up: offered, then done through the dialog, on the real API
  let ctx = await open();
  await page.request.put(BASE + '/api/overview/config', { data: {} });
  await page.evaluate(() => app.refreshOverview());
  check('not set up: one line offers it', await page.locator('#energyOverview [data-ov-setup]').isVisible());
  await page.click('#energyOverview [data-ov-setup]');
  await page.waitForSelector('#overviewModal #ovs-grid-0-src');
  await shot('setup');
  const opts = await page.$$eval('#ovs-grid-0-src option', o => o.map(x => x.value).filter(v => v));
  check('the dialog offers sources', opts.length > 0, opts);
  await page.selectOption('#ovs-grid-0-src', opts.find(o => o.startsWith('d:')) || opts[0]);
  const powers = await page.$$eval('#ovs-grid-0-power option', o => o.map(x => x.value).filter(v => v));
  await page.selectOption('#ovs-grid-0-power', '');
  await page.click('#overviewSave');
  await page.waitForFunction(() => document.getElementById('overviewFeedback').textContent);
  check('a source without its power is refused, in the dialog', await page.locator('#overviewModal').isVisible());
  await page.selectOption('#ovs-grid-0-power', powers[0]);
  await page.selectOption('#ovs-grid-0-sign', 'export');
  await page.selectOption('#ovs-solar-0-src', '');
  await page.selectOption('#ovs-battery-0-src', '-');
  await page.click('#overviewSave');
  await page.waitForFunction(() => !document.getElementById('overviewModal').classList.contains('active') );
  const saved = (await (await page.request.get(BASE + '/api/overview/config')).json()).config;
  check('stored as chosen', saved.grid?.power === powers[0] && saved.grid.positive_is === 'export' && saved.absent?.[0] === 'battery' && !saved.solar, saved);
  await page.waitForSelector('#energyOverview .eo-grid');
  check('a source that reads nothing shows no number', (await page.textContent('#energyOverview .eo-grid .eo-power')).trim() === '--');
  check('what is still unsaid is named', (await page.textContent('#energyOverview')).includes('Solar'));
  await page.request.put(BASE + '/api/overview/config', { data: {} });
  check('no script error', !page.errors.length, page.errors);
  await ctx.close();

  // 2. with values
  ctx = await open({ theme: 'dark' }, NOW);
  await page.waitForSelector('#energyOverview .eo-bars');
  const text = await page.textContent('#energyOverview');
  check('direction in words, energy of today', ['exporting', 'charging', 'calculated', '63 %', '41.2', '18 kWh'].every(x => text.includes(x)), text);
  const widths = await page.$$eval('.eo-row', rows => rows.map(r => [...r.querySelectorAll('.eo-seg')].reduce((n, s) => n + s.getBoundingClientRect().width, 0)));
  check('the two bars are equally long when it adds up', Math.abs(widths[0] - widths[1]) < 8, widths);
  check('it stands above the installations and the devices', await page.evaluate(() =>
    document.getElementById('energyOverview').getBoundingClientRect().bottom <= document.getElementById('fleetView').getBoundingClientRect().top));
  await shot('dark');
  // UI-OV-1: opened again it stands there at once; it waited for the next 5 s step and the page jumped
  await page.evaluate(() => { location.hash = '#/points'; }); await page.waitForTimeout(6000);
  await page.evaluate(() => { location.hash = '#/dashboard'; }); await page.waitForTimeout(400);
  check('the dashboard opened again shows it at once', await page.locator('#energyOverview .eo-bars').isVisible());
  // a disagreement of one cycle is not said, a lasting one is
  page.now = { ...NOW, balance: null, roles: { ...NOW.roles, load: { state: 'disagree', w: null, calculated: true } } };
  await page.evaluate(() => app.refreshOverview());
  check('one odd reading changes nothing', (await page.textContent('.eo-tile.eo-load')).includes('7.3'));
  await page.evaluate(async () => { await app.refreshOverview(); await app.refreshOverview(); });
  check('a lasting one is said, without a number', (await page.textContent('.eo-tile.eo-load')).includes('do not agree') && await page.locator('.eo-bars').count() === 0);
  await shot('disagree');
  await page.click('#navData'); await page.click('#navDataMenu [data-page="history"]');
  check('History opens from the menu', await page.locator('#historyPage').isVisible() && await page.locator('#histViewDevice').isVisible());
  await page.click('#navData'); await page.click('#navDataMenu [data-page="energy"]');
  check('Energy opens from the menu', await page.locator('#energyPage').isVisible() && await page.locator('#energyViewDevice').isVisible());
  check('no script error with values', !page.errors.length, page.errors);
  await ctx.close();

  // 3. night, a measured consumption, light theme, Romanian, a phone
  const night = { ...NOW, roles: { solar: role(0, { state: 'asleep' }), grid: role(450), battery: role(-1800, { soc: 41 }), load: role(2100) },
    balance: { from: { solar: 0, battery: 1800, grid: 450 }, to: { load: 2100, battery: 0, grid: 0 }, difference: 150 } };
  ctx = await open({ theme: 'light' }, night);
  await page.waitForSelector('.eo-seg.eo-difference');
  check('what does not add up is a segment of its own', (await page.textContent('.eo-seg.eo-difference')).includes('150'));
  await shot('light');
  await ctx.close();
  ctx = await open({ viewport: { width: 390, height: 800 }, lang: 'ro' }, night);
  await page.waitForSelector('.eo-tiles');
  check('phone: nothing wider than the screen', await page.evaluate(() => {
    const m = document.getElementById('energyOverview'); return m.scrollWidth <= m.clientWidth + 1; }));
  check('Romanian', (await page.textContent('#energyOverview')).includes('se descarcă'));
  await shot('phone');
  await ctx.close();
} catch (e) { check('ran to the end', false, String(e).slice(0, 400)); await shot('failed').catch(() => {}); }
finally {
  await browser.close();
  const f = results.filter(r => !r.ok).length; console.log(`\n${results.length - f}/${results.length} passed`); process.exit(f ? 1 : 0);
}
