// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// UI-BOOT-1: a script that does not arrive (the network changed while the page was loading) left a shell whose
// menus did nothing. The page loads itself again, twice at most, then says so.
import { chromium } from 'playwright';
import { appReady, openPage } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:8099';
let bad = 0, good = 0;
const check = (n, ok, e) => { ok ? good++ : bad++; console.log((ok ? 'PASS ' : 'FAIL ') + n + (e !== undefined && !ok ? ' — ' + JSON.stringify(e) : '')); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
async function open(fails, file = 'app-core.js', lang = 'ro') {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  const page = await ctx.newPage(); let left = fails, loads = 0;
  page.on('request', r => { if (r.isNavigationRequest()) loads++; });
  await page.route('**/static/**/' + file + '*', r => (left-- > 0 ? r.abort('internetdisconnected') : r.continue()));
  await page.goto(BASE + '/').catch(() => {});
  return { ctx, page, loads: () => loads };
}
try {
  for (const f of ['app-core.js', 'app-rules.js', 'base.css']) {
    const { ctx, page, loads } = await open(1, f);
    await page.waitForTimeout(1500); await appReady(page, 20000);
    check(f + ' lost once: the page mends itself with one more load', loads() === 2, loads());
    await openPage(page, 'rules');
    check(f + ': its menus work', (await page.evaluate(() => location.hash)).startsWith('#/rules'));
    check(f + ': nothing is said', await page.locator('.boot-lost').count() === 0);
    await ctx.close();
  }
  const { ctx, page, loads } = await open(3);
  await page.waitForSelector('.boot-lost', { timeout: 20000 });
  await page.waitForTimeout(3000);
  check('lost each time: three loads, no more', loads() === 3, loads());
  const box = await page.locator('.boot-lost').boundingBox();
  check('it says so in the chosen language, inside the screen', /nu s-a încărcat/.test(await page.locator('.boot-lost').innerText()) && box.x >= 0 && box.x + box.width <= 390, box);
  await page.click('.boot-lost button');
  await page.waitForTimeout(1500); await appReady(page, 20000);
  check('its button loads the page', loads() === 4 && await page.locator('.boot-lost').count() === 0, loads());
  await ctx.close();
  const ok = await open(0);
  await appReady(ok.page, 20000); await ok.page.waitForTimeout(2500);
  check('a whole page is loaded once', ok.loads() === 1, ok.loads());
} catch (e) { check('ran to its end', false, String(e).slice(0, 300)); }
await browser.close();
console.log('\n' + good + '/' + (good + bad) + ' passed');
process.exit(bad ? 1 : 0);
