// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* NAV-DEAD-2: with the animations of the system switched off (Windows: "Show animations"), what floats over
 * the page is where it is with them on: the menus at the top, the ⋯ of a device, a search list.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/reduced_motion_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const where = {};
try {
  for (const reducedMotion of ['no-preference', 'reduce']) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 800 }, reducedMotion });
    await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
    const page = await ctx.newPage();
    page.setDefaultTimeout(15000);
    const at = sel => page.evaluate(s => { const m = document.querySelector(s), r = m.getBoundingClientRect(), e = document.elementFromPoint(r.x + r.width / 2, r.y + 20);
      return { seen: !!e && m.contains(e), box: [r.x, r.y, r.width, r.height].map(Math.round).join() }; }, sel);
    const got = where[reducedMotion] = {};
    await page.goto(BASE + '/#/devices');
    await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
    await page.waitForSelector('[data-dev-menu]');
    for (const id of ['navData', 'navAssets', 'navSys']) {
      await page.click('#' + id);
      got[id] = await at(`#${id}Menu`);
      await page.keyboard.press('Escape');
    }
    await page.locator('[data-dev-menu]').first().click();
    got.device = await at('.dev-row-menu .mbg-menu:not([hidden]), .mbg-menu:not([hidden])');
    await page.keyboard.press('Escape');
    for (const [k, v] of Object.entries(got)) check(`${reducedMotion}: ${k} is on the screen`, v.seen, v.box);
    await ctx.close();
  }
  for (const k of Object.keys(where.reduce)) check(`${k}: the same place either way`, where.reduce[k].box === where['no-preference'][k].box);
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
