// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A device that did not confirm its safe value (ADR-0062), as a user meets it:
// the refusal names it and changes nothing; the second yes sends force; a save
// outside a dialog asks in one. The gateway's answers are played by the page's
// routes: no device of the fixture can hold a lease.
//
//   MBG_URL=http://127.0.0.1:18087 node tools/e2e/lease_refused_e2e.mjs
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const OUT = process.env.OUT || process.env.SHOTS_DIR || '';
let failed = 0, n = 0;
const check = (name, cond, extra = '') => { n++; if (!cond) failed++; console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const LEASE = { device: 'dev-x', register_type: 'holding', address: 40232, safe_value: 100, command: 'power_limit' };
const refusal = { status: 409, json: { detail: { errors: ['server words'], leases: [LEASE], reverted: [], busy: false } } };

for (const locale of ['en', 'ro']) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: locale === 'ro' ? 'ro-RO' : 'en-GB' });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), locale);
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e)));
  const sent = [];
  await page.route('**/api/devices/dev-x**', r => {
    const req = r.request(), u = new URL(req.url());
    sent.push(req.method() + ' ' + u.search);
    if (u.searchParams.get('dry_run') === 'true') return r.fulfill({ json: { status: 'valid', would: 'delete', dependents: { blocking: [], follows: [] }, leases: [LEASE] } });
    if (u.searchParams.get('force') === 'true') return r.fulfill({ json: { status: 'deleted', leases_dropped: [LEASE] } });
    return r.fulfill(refusal);
  });
  await page.goto(BASE + '/#/devices');
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
  await page.waitForTimeout(1500);
  const body = () => page.evaluate(() => document.getElementById('appDialog').innerText);

  // delete: the dialog says what is returned first, the refusal, then force
  await page.evaluate(() => { window.__r = null; app._ubDelete({ kind: 'device', id: 'dev-x', title: 'Delete dev-x' }).then(v => { window.__r = v; }); });
  await page.waitForSelector('#appDialog.active');
  let t = await body();
  check(`${locale}: the dialog says it is returned to safe first`, /power_limit/.test(t) && /100/.test(t) && !/lease\./.test(t), t);
  await page.click('#appDialogOk');
  await page.waitForTimeout(500);
  t = await body();
  check(`${locale}: refused — the dialog stays, says why and what a second press does`, (locale === 'ro' ? /nu a confirmat/ : /did not confirm/).test(t) && (locale === 'ro' ? /Apasă din nou/ : /again/).test(t), t);
  check(`${locale}: …nothing was forced`, !sent.some(x => x.includes('force')), sent);
  if (OUT) await page.screenshot({ path: `${OUT}/lease-delete-${locale}.png` });
  await page.click('#appDialogOk');
  await page.waitForFunction(() => window.__r !== null);
  check(`${locale}: the second press goes on with force`, await page.evaluate(() => window.__r) === true && sent.at(-1) === 'DELETE ?force=true', sent);

  // a save outside a dialog asks in one; "no" sends nothing more
  sent.length = 0;
  for (const yes of [false, true]) {
    await page.evaluate(() => { window.__s = null; window.DeviceStore.devWrite('dev-x', 'PUT', '/api/devices/dev-x', { enabled: false }).then(r => { window.__s = r.status; }); });
    await page.waitForSelector('#appDialog.active');
    t = await body();
    check(`${locale}: a save asks before it forces`, /power_limit/.test(t) && !/lease\./.test(t), t);
    if (OUT && !yes) await page.screenshot({ path: `${OUT}/lease-save-${locale}.png` });
    await page.click(yes ? '#appDialogOk' : '#appDialogCancel');
    await page.waitForFunction(() => window.__s !== null);
    check(`${locale}: ${yes ? 'yes → sent with force' : 'no → the refusal stands'}`, await page.evaluate(() => window.__s) === (yes ? 200 : 409) && sent.some(x => x.includes('force')) === yes, sent);
  }
  await ctx.close();
}
check('no page errors', errors.length === 0, errors);
await browser.close();
console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
