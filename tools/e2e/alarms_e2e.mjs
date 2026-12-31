// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The Alarms page (ADR-0073): a device that does not answer raises one; the menu's sign says it; it is
 * acknowledged and stays while true; the page keeps its list when a refresh fails.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/alarms_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const api = async (path, body) => (await fetch(BASE + path, body ? { method: 'POST',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {})).json();

for (let i = 0; i < 40 && !(await api('/api/alarms')).counts.active; i++) await new Promise(r => setTimeout(r, 3000));
const before = await api('/api/alarms');
check('a device that does not answer raises an alarm', before.counts.active > 0, JSON.stringify(before.counts));

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, bypassCSP: true });
const errors = [];
page.on('pageerror', e => errors.push(e.message));
page.setDefaultTimeout(20000);
try {
  await page.goto(BASE + '/');
  await page.waitForSelector('#mainNav [data-status-sign] .sign-badge:not([hidden])');
  const said = await page.getAttribute('#mainNav [data-status-sign]', 'aria-label');
  check('the menu says how many wait to be acknowledged', !before.counts.unacknowledged || new RegExp(`\\b${before.counts.unacknowledged} alarms? to acknowledge`).test(said), said);
  await page.evaluate(() => app.navigateTo('alarms'));
  await page.waitForSelector('#alarmsPage.active [data-alarm]');
  check('the address is the page', await page.evaluate(() => location.hash) === '#/alarms');
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT + '-1.png' });

  const id = await page.getAttribute('#alarmsContent [data-alarm]:has(button)', 'data-alarm');
  const row = `#alarmsContent [data-alarm="${id}"]`;
  await page.focus(row + ' button');
  await page.waitForTimeout(6000);
  check('a refresh keeps the focus on the button', await page.evaluate(r => document.activeElement?.closest(r) !== null, row));
  await page.keyboard.press('Enter');
  await page.waitForFunction(r => !document.querySelector(r + ' button'), row);
  const seen = (await api('/api/alarms')).alarms.find(a => a.id === id);
  check('acknowledged, it stays while it is true', !!seen?.ack && !seen.cleared, seen && JSON.stringify(seen.ack));

  await page.route('**/api/alarms*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"busy"}' }));
  await page.waitForSelector('#alarmsContent > .load-old');
  check('a refresh that fails keeps the list, marked as old', await page.isVisible(row));
  await page.unroute('**/api/alarms*');
  await page.waitForFunction(() => !document.querySelector('#alarmsContent > .load-old'));

  const link = `${row} a[href^="#/devices/"]`;
  if (await page.locator(link).count()) {
    const to = await page.getAttribute(link, 'href');
    await page.click(link);
    await page.waitForFunction(h => location.hash.startsWith(h), to);
    check('an alarm leads to the device it is about', true, to);
    await page.goBack();
    await page.waitForSelector('#alarmsPage.active [data-alarm]');
  } else check('an alarm leads to the device it is about', false, 'no link in the row');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(500);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check('nothing overflows on a phone', wide <= 0, wide + ' px');
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT + '-2.png' });
  check('no script error', !errors.length, errors.join(' | '));
} catch (e) { check('the walk ends', false, e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
