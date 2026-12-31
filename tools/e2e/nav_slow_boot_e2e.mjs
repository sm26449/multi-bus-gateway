// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// E2E-FLAKE-3: in a full run three scripts timed out on their first openPage —
// the submenu trigger was clicked after `load` but before the app had wired its
// menus (that happens after the language and login requests). Here the language
// list answers 4 s late, as on a loaded host: the app marks itself wired only
// after that, and openPage still reaches a page inside a submenu.
import { chromium } from 'playwright';
import { openPage } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:8099';
const results = [];
const check = (name, cond, extra = '') => {
  results.push({ name, ok: !!cond });
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra ? ' — ' + extra : ''}`);
};

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 950 } });
page.setDefaultTimeout(15000);
const errs = [];
page.on('pageerror', e => errs.push(String(e)));
try {
  await page.route('**/api/languages', async route => {
    await new Promise(r => setTimeout(r, 4000));
    await route.continue();
  });
  const t0 = Date.now();                     // the list is asked for from the head of the page
  await page.goto(BASE + '/');
  await page.waitForLoadState('load');
  check('right after load the app is not wired yet',
        await page.evaluate(() => document.documentElement.dataset.uiWired !== 'true'));
  await page.click('#navAssets', { timeout: 2000 });
  check('a menu opens all the same (NAV-DEAD-1)', await page.locator('#navAssetsMenu').isVisible() && await page.evaluate(() => document.documentElement.dataset.uiWired !== 'true'));
  await page.keyboard.press('Escape');
  await openPage(page, 'templates');
  check('openPage waits for the app and opens a page inside a submenu',
        (location => location.startsWith('#/templates'))(await page.evaluate(() => location.hash)),
        await page.evaluate(() => location.hash));
  check('it waited for the slow boot (≥ 3.5 s)', Date.now() - t0 >= 3500, `${Date.now() - t0} ms`);
  await openPage(page, 'diagnostics');
  check('a page of a second submenu opens too', (await page.evaluate(() => location.hash)).startsWith('#/diagnostics'));
  await openPage(page, 'rules');
  check('a top-level page opens too', (await page.evaluate(() => location.hash)).startsWith('#/rules'));
  await page.dblclick('#navAssets');
  check('a double click leaves the menu open', await page.locator('#navAssetsMenu').isVisible());
  await page.waitForTimeout(700);
  await page.click('#navAssets');
  check('one more click closes it', !(await page.locator('#navAssetsMenu').isVisible()));
  await page.route('**/api/auth/status', () => {});
  await page.reload();
  await page.waitForLoadState('load');
  await page.click('#navSys', { timeout: 2000 });
  check('and with a request that is never answered', await page.locator('#navSysMenu').isVisible());
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true', null, { timeout: 20000 });
  check('which does not hold the page for ever', true);
  check('no page errors', errs.length === 0, errs.join(' | '));
} catch (e) {
  check('script ran to the end', false, String(e).split('\n')[0]);
} finally {
  await browser.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
