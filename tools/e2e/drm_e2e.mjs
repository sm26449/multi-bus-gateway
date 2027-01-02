// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* DRM (ADR-0099): inputs added, saved and kept; what is live is drawn without touching what is being typed.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/drm_e2e.mjs
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
async function open(w, h, lang) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, bypassCSP: true });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + '/#/drm');
  await page.waitForSelector('#drmNow .drm-sum, .drm-need');
  return page;
}
try {
  let page = await open(1440, 900, 'en');
  check('without a board with inputs there is only what to add', (await page.textContent('#drmPage h2')).includes('DRM') && /KinCony/.test(await page.textContent('.drm-need')) && /Waveshare/.test(await page.textContent('.drm-need'))
    && await page.locator('#drmContent > *').count() === 1 && await page.locator('#drmContent :is(button, .drm-sum)').count() === 0);
  check('no nodes service, no button for it', await page.locator('.drm-need .settings-card-footer a').count() === 1);
  await page.route(u => u.pathname === '/api/auth/status', async r => { const x = await r.fetch(); await r.fulfill({ json: { ...await x.json(), nodes_url: '/nodes/' } }); });
  await page.reload();
  await page.waitForSelector('.drm-need a[href="/nodes/"]');
  check('with it, the button leads there', !/not set up/.test(await page.textContent('.drm-need')));
  if (process.env.SHOT) for (const l of ['en', 'ro']) for (const [w, n] of [[1440, 'desk'], [390, 'phone']]) { const p = await open(w, 844, l); await p.screenshot({ path: `${process.env.SHOT}-need-${n}-${l}.png` }); check(`the notice fits: ${n} ${l}`, await p.evaluate(() => { const m = document.getElementById('mainContent'); return m.scrollWidth - m.clientWidth <= 1; })); await p.close(); }
  const device = 'io-board';
  const made = await page.evaluate(async id => { const r = await fetch('/api/devices', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, name: 'Input board', template: 'waveshare_relay_8ch_di', connection: { protocol: 'tcp', host: '127.0.0.1', port: 5999, unit_id: 1 } }) }); return [r.status, (await r.text()).slice(0, 300)]; }, device);
  check('a board is added', made[0] === 200, made.join(' '));
  await page.reload();
  await page.waitForSelector('[data-action="drmAdd"]:not([disabled])');
  check('with a board the page opens, and says what is missing', await page.locator('#drmNow .drm-problem').count() === 1);
  for (let i = 0; i < 2; i++) await page.click('[data-action="drmAdd"]');
  const row = n => page.locator('.drm-row').nth(n);
  await page.click('#drmSave');
  check('an unfinished input is said, not sent', /Input 1/.test(await page.textContent('#drmSay')));
  const fields = [];
  for (const [n, mode, pct] of [[0, 'reduce', '25'], [1, 'stop', null]]) {
    if (!n) check('only the board is offered, no inverter and no meter', (await row(n).locator('[data-k="device"] option').evaluateAll(o => o.map(x => x.value).filter(Boolean))).join() === device);
    await row(n).locator('[data-k="device"]').selectOption(device);
    if (!n) check('only its inputs, no relay', (await row(n).locator('[data-k="field"] option').evaluateAll(o => o.map(x => x.value).filter(Boolean))).join() === [1, 2, 3, 4, 5, 6, 7, 8].map(i => 'input_' + i).join());
    await page.waitForFunction(i => document.querySelectorAll('.drm-row')[i].querySelectorAll('[data-k="field"] option').length > 2, n);
    fields.push(await row(n).locator('[data-k="field"] option').nth(n + 1).getAttribute('value'));
    await row(n).locator('[data-k="field"]').selectOption(fields[n]);
    await row(n).locator('[data-k="mode"]').selectOption(mode);
    if (pct) await row(n).locator('[data-k="percent"]').fill(pct);
  }
  await row(0).locator('[data-k="label"]').fill('Contact <b>1</b>');
  await page.waitForTimeout(4500);
  check('what is typed survives the live readings', await row(0).locator('[data-k="label"]').inputValue() === 'Contact <b>1</b>');
  check('a stop has no percent', !(await row(1).locator('.drm-pct').isVisible()));
  // the button is held while it saves, so its state alone does not say that the save is over
  await Promise.all([page.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith('/api/drm')), page.click('#drmSave')]);
  await page.waitForFunction(() => document.getElementById('drmSave').disabled && document.querySelectorAll('.drm-row').length === 2);
  const kept = await page.evaluate(async () => (await (await fetch('/api/drm')).json()).inputs);
  check('saved as shown', kept.length === 2 && kept[0].mode === 'reduce' && kept[0].percent === 25 && kept[1].mode === 'stop' && kept[1].percent === undefined, JSON.stringify(kept));
  const used = await page.evaluate(async d => await (await fetch('/api/devices/' + d + '/dependents')).text(), device);
  check('its board is in use', used.includes('drm_input'));

  // the live picture, with a plant that answers
  const LIVE = { export_limit_w: 25000, connection_limit_w: 100000, order_pct: 25, order_active: 1, order_known: 1, stop: 1, disconnect: 0, export_w: 90000, over: true, meter: 'm', positive_is: 'import', missing: null, boards: [{ device, name: 'Input board', inputs: [1, 2, 3, 4, 5, 6, 7, 8].map(n => ({ field: 'input_' + n, label: 'Input ' + n })) }],
    latched: { stop: { at: 1, by: 'Stop button' } }, configured_meter: '', points: [{ device: 'm', max_export_kw: 100 }], error: null, rules: [{ id: 'export-limit', label: 'Export limit', armed: false, reads: ['export_limit_w'] }],
    log: [{ at: Date.now() / 1000, pct: 25, limit_w: 25000, by: ['Contact 3'], export_w: 100000, met_s: 128, halt: null }],
    inputs: [1, 2, 3, 4, 5, 6, 7, 8].map(n => ({ device, field: 'input_' + n, label: 'Contact ' + n, active: 1, mode: n === 8 ? 'stop' : n === 1 ? 'reduce' : 'maximum', percent: n === 8 ? undefined : n === 1 ? 25 : 75 - 10 * n + 0, level: Number(n === 3), ordered: n === 3, since: 1, problem: null })) };
  for (const [w, h, lang, name] of [[1440, 900, 'ro', 'desk'], [390, 844, 'ro', 'phone'], [1440, 900, 'en', 'desk-en']]) {
    page = await open(w, h, lang);
    await page.route(u => u.pathname === '/api/drm', r => r.fulfill({ json: LIVE }));
    await page.evaluate(() => window.app ? window.app.loadDrm() : null).catch(() => {});
    await page.reload();
    await page.waitForSelector('.drm-halt');
    check(`${name}: eight inputs, one active, the stop, the log`, await page.locator('.drm-row').count() === 8 && await page.locator('.drm-live.on').count() === 1 && await page.locator('.drm-table tbody tr').count() === 1);
    const wide = await page.evaluate(() => { const m = document.getElementById('mainContent'); return m.scrollWidth - m.clientWidth; });
    check(`${name}: nothing sticks out sideways`, wide <= 1, String(wide));
    if (process.env.SHOT) { await page.addStyleTag({ content: '#mainContent{overflow:visible!important;height:auto!important} body,html,.app,.app-container{height:auto!important;overflow:visible!important}' }); await page.screenshot({ path: `${process.env.SHOT}-${name}.png`, fullPage: true }); }
  }
  check('no error in the page', errors.length === 0, errors.join(' | '));
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
