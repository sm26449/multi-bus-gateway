// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* A page that could not load its list says so, and is never "none yet" (CX-UI-04/05/06); the
 * sign-in form keeps the focus (CX-A11Y-01); text on the accent is readable (CX-A11Y-03); a
 * Settings tab and its panel name each other (CX-A11Y-04).
 *   tools/e2e/fixture_up.sh safety 18087 --login pw
 *   MBG_URL=http://127.0.0.1:18087 MBG_PASS=pw node tools/e2e/load_failures_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
const USER = process.env.MBG_USER || 'admin';
const PASS = process.env.MBG_PASS || '';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, bypassCSP: true });
page.setDefaultTimeout(20000);
const lum = `(c => { const [r, g, b] = c.match(/[\\d.]+/g).map(Number).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; })`;
const contrast = sel => page.$eval(sel, (e, l) => {
  const L = eval(l), s = getComputedStyle(e), a = L(s.color), b = L(s.backgroundColor);
  return Math.round((Math.max(a, b) + .05) / (Math.min(a, b) + .05) * 100) / 100;
}, lum);
const refuse = url => page.route(url, r => r.request().method() === 'GET'
  ? r.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"busy"}' }) : r.continue());

try {
  await page.goto(BASE + '/');
  await page.waitForSelector('#loginUser', { state: 'visible' });
  await page.waitForTimeout(300);
  const inside = () => page.evaluate(() => { const a = document.activeElement; return a === document.body || !!a.closest('#loginOverlay'); });
  let kept = true;
  await page.focus('#loginUser');
  for (const key of ['Shift+Tab', 'Shift+Tab', 'Shift+Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab']) { await page.keyboard.press(key); kept = kept && await inside(); }
  check('CX-A11Y-01: Tab never leaves the sign-in form for the page behind it', kept);
  await page.fill('#loginUser', USER);
  await page.fill('#loginPass', PASS);
  await Promise.all([page.waitForNavigation(), page.click('#loginBtn')]);
  await page.waitForFunction(() => window.app && window.app.currentPage);
  check('…and after it the page takes input again', !(await page.evaluate(() => [...document.body.children].some(x => x.inert))));

  const go = async (hash, sel) => { await page.evaluate(h => { location.hash = h; }, hash); await page.waitForSelector(sel, { state: 'visible' }); await page.waitForTimeout(600); };
  for (const [what, url, hash, box, none] of [
    ['CX-UI-04: rules', '**/api/rules', '#/rules', '#rulesContent', /No rules yet/],
    ['CX-UI-04: sequences', '**/api/sequences', '#/sequences', '#sequencesContent', /No sequences yet/],
  ]) {
    await go('#/devices', '#devicesListView');
    await page.evaluate(() => { window.app._rules = window.app._sequences = null; });
    await refuse(url);
    await go(hash, box);
    let text = await page.innerText(box);
    check(what + ' that did not load are not "none yet"', /could not be loaded/.test(text) && !none.test(text), text.slice(0, 90));
    await page.unroute(url);
    await page.click(box + ' button:has-text("Try again")');
    await page.waitForTimeout(500);
    text = await page.innerText(box);
    check('…and Try again reads them', !/could not be loaded/.test(text), text.slice(0, 50));
    await refuse(url);
    await page.waitForSelector(box + ' .load-old', { timeout: 12000 });
    check('…a list already read stays, marked as old', (await page.innerText(box)).length > 60);
    await page.unroute(url);
    await page.waitForSelector(box + ' .load-old', { state: 'detached', timeout: 12000 });
  }

  await refuse('**/api/device-templates');
  await go('#/templates', '#tmTabs');
  const tpl = await page.innerText('[data-tmpanel="devmaps"]');
  check('CX-UI-05: a catalog that did not load is not an empty one', /could not be loaded/.test(tpl) && !/No device maps yet/.test(tpl), tpl.slice(0, 90));
  await page.unroute('**/api/device-templates');
  await page.click('[data-tmpanel="devmaps"] button:has-text("Try again")');
  await page.waitForSelector('[data-tmpanel="devmaps"] [data-tm-view]');
  check('…and Try again brings the maps', true);

  await refuse('**/api/devices/restorable');
  await go('#/devices', '#devicesListView');
  await page.evaluate(() => window.app._renderRestorableDevices());
  check('CX-UI-06: deleted devices that did not load say so', /Could not load/.test(await page.innerText('#restorableDevices')));
  await page.unroute('**/api/devices/restorable');

  for (const theme of ['dark', 'light']) {
    await page.evaluate(x => document.documentElement.setAttribute('data-theme', x), theme);
    await go('#/config', '#configSubtabs');
    await page.waitForTimeout(400);
    const tab = await contrast('#configSubtabs .config-main-tab.active');
    await go('#/templates', '#tmNewBtn');
    await page.mouse.move(2, 2);
    await page.waitForTimeout(400);
    const btn = await contrast('#tmNewBtn');
    await page.hover('#tmNewBtn');
    await page.waitForTimeout(400);
    const hov = await contrast('#tmNewBtn');
    check(`CX-A11Y-03: ${theme}: text on the accent reaches 4.5:1`, Math.min(tab, btn, hov) >= 4.5, `tab ${tab}, button ${btn}, hover ${hov}`);
  }

  await go('#/config', '#configSubtabs');
  const off = await page.evaluate(() => [...document.querySelectorAll('#configSubtabs [role=tab]')].filter(t => {
    const p = document.getElementById(t.getAttribute('aria-controls') || '');
    return !(p && p.getAttribute('role') === 'tabpanel' && p.getAttribute('aria-labelledby') === t.id && t.id);
  }).map(t => t.dataset.cfgtab));
  check('CX-A11Y-04: every Settings tab and its panel name each other', !off.length, off.join(', '));
} catch (e) {
  check('the run ends', false, String(e.message).split('\n')[0]);
}
await browser.close();
console.log(bad ? `${bad} FAILED` : 'ALL PASS');
process.exit(bad ? 1 : 0);
