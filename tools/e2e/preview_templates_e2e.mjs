/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
 */
// "Preview, untested" (ADR-0092): on the card, in the filter, in the view, in the table, in Add device. Reads only.
//   tools/e2e/fixture_up.sh plant 18085 && MBG_URL=http://127.0.0.1:18085 node tools/e2e/preview_templates_e2e.mjs
import { chromium } from 'playwright';
import { dialogsLanded } from './lib/device-page.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18085', SHOTS = process.env.SHOTS_DIR || '';
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const results = [];
const check = (name, ok, got) => { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`); };
try {
  for (const [k, lang, width, height, word] of [['desktop', 'en', 1366, 850, /preview, untested/], ['phone', 'ro', 390, 844, /previzualizare, netestat/]]) {
    const page = await browser.newPage({ viewport: { width, height } }), errs = [];
    page.setDefaultTimeout(15000); page.on('pageerror', e => errs.push(String(e)));
    await page.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
    await page.goto(BASE + '/#/templates?maturity=preview'); await page.waitForSelector('.tm-cards [data-f]:not([hidden])');
    const cards = () => page.evaluate(() => [...document.querySelectorAll('.tm-cards [data-f]')].filter(e => !e.hidden).map(e => ({ id: e.dataset.f, badge: e.querySelector('.is-preview')?.textContent || '' })));
    let c = await cards();
    check(`${k}: the filter leaves the untested, each marked`, c.length > 40 && c.every(x => word.test(x.badge)), c.slice(0, 3));
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/list-${k}.png` });
    await page.goto(BASE + '/#/templates?maturity=tried'); await page.waitForFunction(() => ![...document.querySelectorAll('.tm-cards [data-f]')].some(e => !e.hidden && e.querySelector('.is-preview')));
    c = await cards();
    check(`${k}: the tried ones carry no mark`, c.length > 20 && c.every(x => !x.badge) && c.some(x => x.id === 'abb_b21'), c.length);
    await page.goto(BASE + '/#/templates'); await page.fill('#tplFindQ', 'sungrow'); await page.waitForTimeout(400);
    await page.click('[data-tm-view="sungrow_sh_hybrid"]'); await page.waitForSelector('#tmViewBody .is-preview');
    const v = await page.evaluate(() => { const b = document.getElementById('tmViewBody'); return { link: b.querySelector('a[href*="device_template_report"]')?.rel, wide: b.scrollWidth - b.clientWidth }; });
    check(`${k}: the view says it, and where to say how it went`, v.link === 'noopener' && v.wide <= 1, v);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/view-${k}.png` });
    await page.keyboard.press('Escape'); await page.waitForSelector('#tmViewModal.active', { state: 'detached' }); await dialogsLanded(page);
    if (k === 'desktop') {
      await page.goto(BASE + '/#/templates?view=list&maturity=preview'); await page.waitForSelector('.find-table tbody tr:not([hidden])');
      check('desktop: the table marks them too', await page.evaluate(() => { const r = [...document.querySelectorAll('.find-table tbody tr')].filter(x => !x.hidden); return r.length > 40 && r.every(x => x.querySelector('.is-preview')); }));
    }
    await page.goto(BASE + '/#/devices'); await page.waitForLoadState('networkidle');
    await page.evaluate(() => window.app?.openAddDevice?.() ?? document.querySelector('[data-action="openAddDevice"], #addDeviceBtn')?.click());
    await page.waitForSelector('#addDeviceModal.active, #addDeviceModal[open]');
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/add-${k}.png` });
    check(`${k}: Add device marks them`, await page.waitForFunction(() => document.querySelector('#addDeviceModal .ad-badge.is-preview'), null, { timeout: 8000 }).then(() => true, () => false));
    check(`${k}: no page error`, !errs.length, errs);
    await page.close();
  }
} catch (e) { check('ran to the end', false, String(e)); }
await browser.close();
console.log(`${results.filter(Boolean).length}/${results.length}`);
process.exit(results.every(Boolean) ? 0 : 1);
