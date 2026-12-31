// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The installation check (ADR-0094): what the page says of each finding, one device at a time, on a desk and on a phone.
 *   tools/e2e/fixture_up.sh plant 18095
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/install_check_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const ANSWER = { ts: Date.now() / 1000, place: [{ code: 'load_negative', level: 'wrong', w: -900, would: ['grid'] }], devices: [
  { id: 'a', name: 'Good meter', kind: 'meter', state: 'read', counters: true, found: [{ code: 'voltages_fit', level: 'ok', phases: 3, lines: 3 }, { code: 'powers_fit', level: 'ok', phases: ['L1', 'L2', 'L3'] }] },
  { id: 'b', name: '<b>Bad</b> meter', kind: 'meter', state: 'read', counters: true, found: [{ code: 'mixed_signs', level: 'look', out: ['L2'], into: ['L1', 'L3'] }] },
  { id: 'c', name: 'Inverter', kind: 'inverter', state: 'asleep', counters: false, found: [] },
  { id: 'd', name: 'Future meter', kind: 'meter', state: 'read', counters: false, found: [{ code: 'something_new', level: 'look' }] }] };
const COUNT = { a: { code: 'counters_fit', level: 'ok', counted: 12.3, power: 12.31, hours: 23.8 }, b: { code: 'counters_scale', level: 'wrong', ratio: 0.001, times: 1000, counted: 0.01, power: 12.3, hours: 23.8 } };

async function open(w, h, lang) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, bypassCSP: true });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  return page;
}
try {
  // the gateway's own answer first
  let page = await open(1440, 900, 'en');
  await page.goto(BASE + '/#/check');
  await page.waitForSelector('#installCheckContent .ic-place');
  check('the page answers with what the gateway has', (await page.textContent('#checkPage h2')).trim() === 'Installation check');
  check('its menu entry is marked', await page.$eval('a[data-page="check"]', e => e.classList.contains('active')));

  let asked = [], open_ = 0, most = 0;
  const stub = async p => {
    await p.route('**/api/install-check', r => r.fulfill({ json: ANSWER }));
    await p.route('**/api/install-check/counters*', async r => { const d = new URL(r.request().url()).searchParams.get('device'); asked.push(d); most = Math.max(most, ++open_);
      await new Promise(x => setTimeout(x, 400)); open_--; await r.fulfill({ json: COUNT[d] }).catch(() => {}); });
  };
  await stub(page);
  await page.click('#checkPage [data-action="loadInstallCheck"]');
  await page.waitForFunction(() => document.querySelectorAll('#installCheckContent details').length === 4);
  check('the counters are said to be on their way', (await page.textContent('#installCheckNow')).includes('1 of 2'));
  await page.locator('details[data-dev="d"] summary').click();
  await page.waitForFunction(() => document.getElementById('installCheckNow').textContent === '');
  check('asked for one device at a time', most === 1 && asked.join() === 'a,b', asked.join());
  const names = () => page.$$eval('#installCheckContent details', d => d.map(x => x.dataset.dev + (x.open ? '+' : '')));
  check('the worst first, and open; one closed by hand stays closed', (await names()).join() === 'b+,d,a,c', (await names()).join());
  const text = await page.textContent('#installCheckContent');
  check('what was seen and what it usually is', /Export on L2, import on L1, L3/.test(text) && /put on the wrong way round/.test(text) && /differ 1,000 times/.test(text));
  check('the place, with what would make sense of it', /below zero: -900 W/.test(text) && /turned round: grid/.test(text));
  check('a name is text, never markup', text.includes('<b>Bad</b> meter') && !(await page.$('#installCheckContent summary b')));
  check('a finding this page does not know is still shown', text.includes('something_new'));
  check('asleep is said, not judged', /It is asleep/.test(await page.textContent('details[data-dev="c"]')));
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT + '-desk.png', fullPage: true });
  asked = [];
  await page.click('#checkPage [data-action="loadInstallCheck"]');
  await page.waitForFunction(() => document.getElementById('installCheckNow').textContent.includes('1 of 2'));
  await page.evaluate(() => { location.hash = '#/points'; });
  await page.waitForTimeout(1200);
  check('leaving the page stops the asking', asked.length === 1, asked.join());
  asked = [];
  await page.unroute('**/api/install-check');
  await page.route('**/api/install-check', async r => { await new Promise(x => setTimeout(x, 700)); await r.fulfill({ json: ANSWER }).catch(() => {}); });
  await page.evaluate(() => { location.hash = '#/check'; });
  await page.waitForTimeout(200);
  await page.evaluate(() => { location.hash = '#/points'; });
  await page.waitForTimeout(1500);
  check('left before the first answer: no history is asked for', !asked.length, asked.join());

  page = await open(390, 844, 'ro');
  await stub(page);
  await page.goto(BASE + '/#/check');
  await page.waitForSelector('#installCheckContent details');
  await page.waitForFunction(() => document.getElementById('installCheckNow').textContent === '');
  const phone = await page.textContent('#checkPage');
  check('in Romanian', /Export pe L2, import pe L1, L3/.test(phone) && /Verificarea instalării/.test(phone) && !/undefined|\{\w+\}/.test(phone));
  check('nothing runs off a phone', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT + '-phone.png', fullPage: true });
  await page.unroute('**/api/install-check');
  await page.route('**/api/install-check', r => r.fulfill({ status: 500, json: { detail: 'boom' } }));
  await page.reload();
  await page.waitForSelector('#installCheckContent [data-action="loadInstallCheck"]');
  check('a failure is said, with a way to try again', /nu a putut fi verificată/.test(await page.textContent('#installCheckContent')));
} catch (e) { check('ran to the end', false, String(e).slice(0, 400)); }
check('no script error', !errors.length, errors.join(' | ').slice(0, 300));
await browser.close();
process.exit(bad ? 1 : 0);
