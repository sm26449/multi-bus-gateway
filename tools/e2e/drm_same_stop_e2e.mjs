// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The page DRM with what time and the keyboard do to it: an older answer after a newer one, the focus over a new reading,
 * the notice while the page's own panel is scrolled away or cannot be read, and a stop that changed under its question.
 *   MBG_FX_NAME=mbg-fx-drm tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/drm_same_stop_e2e.mjs
 * The order is given by the script: nothing is sent to a device. SHOT=<prefix> also saves pictures.
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || !extra ? '' : ' — ' + (typeof extra === 'string' ? extra : JSON.stringify(extra))}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [], since = Date.now() / 1000 - 600, wait = ms => new Promise(f => setTimeout(f, ms));
const shot = async (page, name) => { if (process.env.SHOT) await page.screenshot({ path: `${process.env.SHOT}-${name}.png` }); };
const input = (n, mode, more = {}) => ({ device: 'io', field: 'input_' + n, label: 'Contact ' + n, active: 1, mode, percent: mode === 'maximum' ? 60 : undefined, level: 0, since, ordered: false, problem: null, ...more });
const order = (more = {}) => ({ export_limit_w: 25000, connection_limit_w: 25000, order_pct: 100, order_active: 0, order_known: 1, stop: 0, disconnect: 0, latched: {}, stop_id: null, blocked: null, export_w: 19180, over: false, meter: 'm',
  positive_is: 'import', missing: null, error: null, gone: false, configured_meter: '', revision: 'r1', points: [{ device: 'm', max_export_kw: 25 }], boards: [{ device: 'io', name: 'Board', inputs: [{ field: 'input_1', label: 'Input 1' }] }],
  inputs: [1, 2, 3, 4, 5, 6].map(n => input(n, n < 5 ? 'maximum' : n === 5 ? 'stop' : 'disconnect')), rules: [{ id: 'pump', label: 'Pool pump at the stop', armed: true, held: false, reads: ['stop'], target: { device: 'pump', command: 'run_at' },
    drives: { name: 'Pool pump', command: 'Run at' }, meter: null, own_sign: null, sign_wrong: false }], carried: { limit: 'none', stop: 'armed', disconnect: 'none' },
  log: Array.from({ length: 30 }, (_, i) => ({ at: since - i * 60, halt: null, pct: 60, by: ['Contact 1'], limit_w: 15000, export_w: 9000, met_s: 12 })), ...more });
const A = { stop: 1, stop_id: 'A', latched: { stop: { at: since, by: 'Stop button' } } }, B = { stop: 1, disconnect: 1, stop_id: 'B', latched: { disconnect: { at: since + 300, by: 'Operator' } } };
const told = d => ({ order_active: d.order_active, order_pct: d.order_pct, order_known: 1, export_limit_w: d.export_limit_w, modes: ['limit', 'stop', 'disconnect'], carried: d.carried,
  stop: d.stop ? { id: d.stop_id, kind: d.disconnect ? 'disconnect' : 'stop', since: Object.values(d.latched)[0].at, by: Object.values(d.latched).map(x => x.by), blocked: d.blocked } : null });

async function open({ w = 1280, h = 800, lang = 'en', drm = order() }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, bypassCSP: true });
  await ctx.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => errors.push(e.message));
  page.drm = drm; page.status = null; page.lost = false; page.late = [];
  await page.route(u => u.pathname === '/api/status', async r => { const x = await r.fetch(); await r.fulfill({ json: { ...await x.json(), drm: page.status || told(page.drm) } }); });
  await page.route(u => u.pathname === '/api/drm', async r => {
    const late = new URL(r.request().url()).search ? null : page.late.shift();
    if (late) { await wait(late.ms); return r.fulfill({ json: late.drm }); }
    return page.lost ? r.fulfill({ status: 503, json: { detail: 'busy' } }) : r.fulfill({ json: page.drm });
  });
  await page.goto(BASE + '/#/drm');
  await page.waitForSelector('#drmNow .drm-sum');
  return page;
}
const allowed = page => page.locator('#drmNow .drm-big').innerText();
const notice = page => page.evaluate(() => { const b = document.getElementById('drmNotice'); return b.hidden ? '' : b.innerText.replace(/\s+/g, ' '); });

try {
  // D03: the first reading is late, those after it are not
  let page = await open({});
  page.late = [{ ms: 2950, drm: order() }];
  page.drm = order({ export_limit_w: 15000, order_pct: 60, order_active: 1, over: true });
  const seen = [];
  for (let i = 0; i < 35; i++) { const s = await allowed(page); if (seen.at(-1) !== s) seen.push(s); await wait(200); }
  check('a late answer does not raise the limit again', seen.join(' > ') === '25 kW > 15 kW', seen.join(' > '));
  await page.context().close();

  // D08: the focus over a reading that changed
  page = await open({ drm: order(A) });
  const end = page.locator('#drmNow [data-action="drmReset"]');
  await end.focus();
  page.drm = order({ ...A, export_w: 20200 });
  await page.waitForFunction(() => /20\.2 kW/.test(document.getElementById('drmNow').textContent));
  check('the button keeps the focus over a new reading', await page.evaluate(() => document.activeElement?.dataset?.action === 'drmReset'), await page.evaluate(() => document.activeElement.tagName));
  page.drm = order({ ...A, blocked: { why: 'asked', inputs: ['Stop button'] } });
  await page.waitForFunction(() => document.querySelector('#drmNow [data-action="drmReset"]')?.disabled);
  check('off by now: the reason has it', await page.evaluate(() => document.activeElement?.id === 'drmWhyNot'), await page.evaluate(() => document.activeElement.outerHTML.slice(0, 80)));
  await page.context().close();

  // D04: the notice of every page, on the page DRM
  for (const o of [{}, { w: 390, h: 844, lang: 'ro' }, { w: 320, h: 568 }]) {
    page = await open({ ...o, drm: order(A) });
    const n = `${o.w || 1280} ${o.lang || 'en'}`, calm = () => page.waitForFunction(() => document.getElementById('drmNotice').hidden, null, { timeout: 9000 }).then(() => true, () => false);
    check(`${n}: the page says it itself`, await calm(), await notice(page));
    await page.evaluate(() => document.getElementById('drmLog').scrollIntoView());
    await page.waitForFunction(() => !document.getElementById('drmNotice').hidden);
    await shot(page, 'away-' + n.replace(' ', '-'));
    await wait(700);
    check(`${n}: scrolled away, the notice says it`, /Stop button/.test(await notice(page)));
    await page.evaluate(() => { document.getElementById('mainContent').scrollTop = 0; });
    check(`${n}: back in view, once`, await calm(), await notice(page));
    const flips = await page.evaluate(async () => { let k = 0, was = true; const b = document.getElementById('drmNotice'), m = new MutationObserver(() => { if (b.hidden !== was) k++; was = b.hidden; }); m.observe(b, { attributes: true, attributeFilter: ['hidden'] }); await new Promise(f => setTimeout(f, 2500)); return k; });
    check(`${n}: it does not come and go`, flips === 0, String(flips));
    await page.context().close();
  }
  page = await open({ drm: order(A) });
  page.lost = true;
  page.status = told(order(B));
  await page.evaluate(() => app.loadStatus());
  await page.waitForFunction(() => /leave the grid/.test(document.getElementById('drmNotice').innerText), null, { timeout: 9000 });
  check('another stop, and the page cannot read it: the notice says it', /Operator/.test(await notice(page)), await notice(page));
  await shot(page, 'other');

  // D01: ended elsewhere and another one came, under the open question
  page.lost = false; page.status = null;
  await page.evaluate(() => Promise.all([app._drmLive(), app.loadStatus()]));
  const sent = [];
  await page.route(u => u.pathname === '/api/drm/reset', async r => { const s = r.request().postDataJSON().seen; sent.push(s);
    if (s !== page.drm.stop_id) return r.fulfill({ status: 409, json: { detail: { errors: ['the stop changed meanwhile'], stop: told(page.drm).stop } } });
    page.drm = order(); return r.fulfill({ json: page.drm }); });
  await page.click('#drmNow [data-action="drmReset"]');
  const q = page.locator('#appDialog');
  check('the question names who asked', /Asked by: Stop button, since/.test(await q.innerText()), await q.innerText());
  page.drm = order(B);
  await wait(2500);
  await page.click('#appDialogOk');
  await page.waitForFunction(() => /was not ended/.test(document.getElementById('appDialog').innerText));
  check('another stop by now: not ended, and asked about by its own name', sent.join() === 'A' && /leave the grid\. Asked by: Operator/.test(await q.innerText()), await q.innerText());
  await shot(page, 'again');
  await page.click('#appDialogOk');
  await page.waitForFunction(() => !document.querySelector('#drmNow .drm-halt') && document.getElementById('drmNotice').hidden);
  check('the second yes ends that one', sent.join() === 'A,B', sent.join());
  const rules = await page.locator('#drmRules').innerText();
  check('what reads the order, and what it writes to', /rules that read the order/i.test(rules) && /Writes to Pool pump: Run at/.test(rules) && /Only a test shows/.test(rules), rules);
  await page.locator('#drmRules').scrollIntoViewIfNeeded();
  await shot(page, 'rules');
  check('no error in the page', !errors.length, errors.join(' | '));
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
