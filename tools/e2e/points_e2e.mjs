// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The point list and its acceptance report (ADR-0074).
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/points_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, bypassCSP: true });
const errors = [];
page.on('pageerror', e => errors.push(e.message));
page.setDefaultTimeout(20000);
// one value of each quality, whatever the fixture reads
await page.route('**/api/points', async r => {
  const d = await (await r.fetch()).json();
  ['good', 'old', 'off'].forEach((q, i) => Object.assign(d.points[i], { quality: q, value: q === 'off' ? null : 12.5, read_at: q === 'off' ? null : d.ts - i * 900 }));
  await r.fulfill({ json: d });
});
try {
  await page.goto(BASE + '/#/points');
  await page.waitForSelector('#pointsContent table');
  const rows = () => page.$$eval('#pointsContent tbody tr', t => t.length);
  const all = await rows(), api = (await (await fetch(BASE + '/api/points')).json()).points;
  check('every point is listed', all === api.length, `${all} of ${api.length}`);
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT + '-1.png' });
  await page.selectOption('#pointsQuality', 'good');
  check('the quality filter', await rows() === 1);
  await page.selectOption('#pointsQuality', '');
  const dev = api[0].device;
  await page.selectOption('#pointsDevice', dev);
  check('the device filter, also in the CSV link', await rows() === api.filter(p => p.device === dev).length
    && (await page.getAttribute('#pointsCsv', 'href')).endsWith('device=' + dev));
  await page.evaluate(() => { window.__printed = 0; window.print = () => { window.__printed++; }; });
  await page.click('#pointsReportBtn');
  const dlg = page.locator('dialog[open], .modal.active, .modal.show').last();
  await dlg.locator('input').first().fill('Test <b>site</b>');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => window.__printed === 1);
  const text = await page.$eval('#printReport', e => e.textContent);
  check('the report counts and names the site as typed', text.includes('Test <b>site</b>') && /1 OK/.test(text), text.slice(0, 160).replace(/\s+/g, ' '));
  await page.emulateMedia({ media: 'print' });
  check('only the report is printed', await page.evaluate(() => getComputedStyle(document.getElementById('printReport')).display === 'block'
    && [...document.body.children].every(c => c.id === 'printReport' || getComputedStyle(c).display === 'none')));
  const pdf = await page.pdf({ path: process.env.SHOT ? process.env.SHOT + '.pdf' : undefined, format: 'A4', printBackground: true });
  const pages = (pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
  check('a long list runs over several pages', pages > 1, pages + ' pages');
  await page.emulateMedia({ media: null });
  await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
  check('nothing of it stays', await page.$eval('#printReport', e => !e.innerHTML));
  await page.setViewportSize({ width: 390, height: 844 });
  check('nothing overflows on a phone', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  check('no script error', !errors.length, errors.join(' | '));
} catch (e) { check('the walk ends', false, e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
