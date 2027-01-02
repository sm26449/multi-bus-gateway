// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A slow answer does not undo what the user did meanwhile. The answers are held back here:
//
//   A  two devices opened one after the other: the second is shown, also when the first answers last
//   B  "Available" picked while the measurements are still read: the page stays on it
//   C  the plant's details while they are read again: no click falls on what is about to be replaced
//
//   MBG_FX_NAME=over-qa tools/e2e/fixture_up.sh qa 18461
//   CHROMIUM_PATH=… MBG_URL=http://127.0.0.1:18461 node tools/e2e/overtaken_e2e.mjs
//   docker rm -f over-qa
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18461';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${!ok && extra !== '' ? ' — ' + JSON.stringify(extra).slice(0, 300) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
  const page = await ctx.newPage(), errors = [];
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => errors.push(String(e)));
  await page.goto(BASE + '/#/devices');
  await page.waitForFunction(() => window.app?._routeReady && document.documentElement.dataset.uiWired === 'true');
  await page.evaluate(() => { app._firstRunShown = true; app.closeModal?.('firstRunModal'); });
  const ids = (await (await fetch(BASE + '/api/devices')).json()).devices.filter(d => !d.component_of && d.protocol !== 'mqtt').map(d => d.id);
  const [a, b] = ids;
  check('the fixture has two devices', !!a && !!b, ids);
  await page.route(`**/api/devices/${a}`, async r => { await new Promise(x => setTimeout(x, 1500)); await r.continue().catch(() => {}); });
  const got = await page.evaluate(async ([x, y]) => { const one = app.openDeviceDetail(x); await new Promise(r => setTimeout(r, 400)); const two = app.openDeviceDetail(y); return Promise.all([one, two]); }, [a, b]);
  await page.waitForTimeout(300);
  const shown = await page.evaluate(() => [app._devDetail?.id, app._view?.id, window.DeviceStore.id]);
  check('A the device asked for last is shown', shown[0] === b && shown[1] === b && shown[2] === b && got[0] === null && got[1] === true, [shown, got]);
  await page.unroute(`**/api/devices/${a}`);

  let hold = true;
  await page.route(/\/api\/registers/, async r => { if (hold) await new Promise(x => setTimeout(x, 1500)); await r.continue().catch(() => {}); });
  await page.evaluate(id => app.openDeviceDetail(id).then(() => app._switchDeviceTab('measurements')), a);
  await page.locator('#deviceRegTabs [data-regtab="available"]').evaluate(el => el.click());
  await page.waitForTimeout(2500);
  hold = false;
  check('B the tab picked while it loads stays', await page.evaluate(() => document.querySelector('#deviceRegTabs .active')?.dataset.regtab === 'available'
    && document.querySelector('#deviceRegistersView [data-regpane="selected"]').style.display === 'none'));
  await page.evaluate(() => app._switchDeviceTab('overview'));
  await page.evaluate(() => app._switchDeviceTab('measurements'));
  await page.waitForTimeout(600);
  check('B opened again it starts with what is read', await page.evaluate(() => document.querySelector('#deviceRegTabs .active')?.dataset.regtab === 'selected'));

  await page.evaluate(() => { location.hash = '#/config/plant'; });
  await page.waitForSelector('#plantAttrHost .attr-card');
  let slow = true;
  await page.route('**/api/attributes/site', async r => { if (slow) await new Promise(x => setTimeout(x, 1200)); await r.continue().catch(() => {}); });
  const dull = await page.evaluate(() => { app.switchConfigTab('plant'); return document.getElementById('plantAttrHost').inert; });
  await page.waitForTimeout(2000);
  slow = false;
  check('C held while it is read again, then free', dull && !await page.evaluate(() => document.getElementById('plantAttrHost').inert));
  check('no error in the page', !errors.length, errors);
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
